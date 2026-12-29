"""Nomes, letras, traduções e histórico, em SQLite. As impressões do som ficam no banco do Olaf.

Duas regras que o resto do servidor pode supor:
- O automático nunca troca o que o dono escreveu. Quem grava diz a origem: 'auto' ou 'dono'.
- A impressão do som é separada da música. O Olaf guarda só o id da impressão; dar nome, corrigir ou tirar o nome muda
  uma linha aqui, sem ouvir de novo. Os backups dos dois bancos têm datas diferentes, então um id que o Olaf conhece
  pode não existir aqui: musica_da_impressao() devolve None. Ids nunca são reaproveitados (AUTOINCREMENT).

Horas em segundos desde 1970 (UTC). Usar uma conexão por linha de execução."""
import json
import os
import re
import sqlite3
import time
from pathlib import Path

from .letras import sem_remaster
from .lingua import e_portugues
from .ordem import chave_solta, mesma
from .versos import codigo, marca

MIGRACOES = ["""
CREATE TABLE disco (
    id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, artista TEXT NOT NULL, ano INTEGER, capa TEXT, mbid TEXT UNIQUE,
    origem TEXT NOT NULL CHECK (origem IN ('auto', 'dono')));
CREATE TABLE musica (
    id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT NOT NULL, artista TEXT NOT NULL, nome_origem TEXT NOT NULL CHECK (nome_origem IN ('auto', 'dono')),
    ano INTEGER, duracao REAL, capa TEXT, isrc TEXT,
    letra TEXT NOT NULL DEFAULT 'sem_letra' CHECK (letra IN ('ok', 'rascunho', 'sem_tempo', 'sem_letra', 'instrumental')),
    letra_origem TEXT NOT NULL DEFAULT 'auto' CHECK (letra_origem IN ('auto', 'dono')),
    ajuste REAL NOT NULL DEFAULT 0, criada_em REAL NOT NULL);
CREATE INDEX musica_isrc ON musica (isrc);
CREATE TABLE faixa (  -- a mesma música pode estar em mais de um disco
    disco_id INTEGER NOT NULL REFERENCES disco ON DELETE CASCADE, lado TEXT NOT NULL DEFAULT '', numero INTEGER NOT NULL,
    musica_id INTEGER NOT NULL REFERENCES musica ON DELETE CASCADE, PRIMARY KEY (disco_id, lado, numero));
CREATE INDEX faixa_musica ON faixa (musica_id);
CREATE TABLE verso (
    musica_id INTEGER NOT NULL REFERENCES musica ON DELETE CASCADE, numero INTEGER NOT NULL, inicio REAL, fim REAL,
    original TEXT NOT NULL, duvida INTEGER NOT NULL DEFAULT 0, traducao TEXT,
    traducao_origem TEXT CHECK (traducao_origem IN ('auto', 'dono')), PRIMARY KEY (musica_id, numero));
CREATE TABLE impressao (
    id INTEGER PRIMARY KEY AUTOINCREMENT, musica_id INTEGER REFERENCES musica ON DELETE SET NULL,
    inicio REAL NOT NULL DEFAULT 0,        -- ponto da música em que esta impressão começa
    velocidade REAL NOT NULL DEFAULT 1, duracao REAL NOT NULL, criada_em REAL NOT NULL);
CREATE INDEX impressao_musica ON impressao (musica_id);
CREATE TABLE sem_nome (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ouvida_em REAL NOT NULL, tocou REAL NOT NULL, impressao_id INTEGER REFERENCES impressao ON DELETE SET NULL,
    anterior_id INTEGER REFERENCES musica ON DELETE SET NULL, transcricao TEXT, trecho TEXT);
CREATE TABLE historico (
    id INTEGER PRIMARY KEY AUTOINCREMENT, musica_id INTEGER REFERENCES musica ON DELETE CASCADE, sem_nome_id INTEGER REFERENCES sem_nome ON DELETE CASCADE,
    inicio REAL NOT NULL, tocou REAL NOT NULL DEFAULT 0, quem TEXT, CHECK ((musica_id IS NULL) <> (sem_nome_id IS NULL)));
CREATE INDEX historico_inicio ON historico (inicio);
""", """
ALTER TABLE musica ADD COLUMN disco TEXT;  -- nome dito pelo reconhecedor, enquanto o disco não está cadastrado
""", """
ALTER TABLE musica ADD COLUMN letra_buscada_em REAL;
""", """
ALTER TABLE musica ADD COLUMN capa_url TEXT;  -- para tentar de novo sem perguntar outra vez que música é
ALTER TABLE impressao ADD COLUMN pronta INTEGER NOT NULL DEFAULT 1;  -- 0 enquanto o Olaf ainda está gravando
""", """
ALTER TABLE sem_nome ADD COLUMN situacao TEXT NOT NULL DEFAULT 'procurando' CHECK (situacao IN ('procurando', 'do_dono'));
ALTER TABLE sem_nome ADD COLUMN som TEXT;                                  -- o som inteiro, só enquanto procura
ALTER TABLE sem_nome ADD COLUMN falta_shazam INTEGER NOT NULL DEFAULT 0;   -- o Shazam estava fora do ar quando ela tocou
ALTER TABLE sem_nome ADD COLUMN palpite TEXT;                              -- em JSON: artista, titulo e motivo
ALTER TABLE sem_nome ADD COLUMN falhas INTEGER NOT NULL DEFAULT 0;
ALTER TABLE sem_nome ADD COLUMN proxima REAL NOT NULL DEFAULT 0;           -- hora da próxima tentativa
CREATE INDEX sem_nome_impressao ON sem_nome (impressao_id);
""", """
ALTER TABLE musica ADD COLUMN portugues INTEGER;  -- 1: a letra não precisa de tradução
""", """
CREATE INDEX verso_sem_traducao ON verso (musica_id) WHERE traducao IS NULL;  -- a fila da tradução olha isto o tempo todo
""", """
ALTER TABLE musica ADD COLUMN curiosidades TEXT;     -- em JSON: lista de texto, fonte, link e prova. Já conferidas (servidor/curioso.py)
ALTER TABLE musica ADD COLUMN curiosidades_em REAL;  -- quando foram procuradas, mesmo sem achar nada
""", """
ALTER TABLE sem_nome ADD COLUMN recusadas TEXT;  -- em JSON: as músicas que o dono disse que não são esta (id, isrc, titulo e artista)
"""]
SITUACAO_NA_TELA = {"ok": "sincronizada", "sem_tempo": "sem_tempo", "rascunho": "rascunho"}
CODIGO = re.compile(r"^M(\d+)V(\d+)-([0-9A-F]{4})$", re.I)


def _origem(origem):
    if origem not in ("auto", "dono"):
        raise ValueError(f"origem desconhecida: {origem}")


class Banco:
    def __init__(self, arquivo):
        self.arquivo = Path(arquivo)
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        self.c = sqlite3.connect(self.arquivo, timeout=10)
        self.c.row_factory = sqlite3.Row
        self.c.executescript("PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL; PRAGMA synchronous = NORMAL;")
        versao = self.c.execute("PRAGMA user_version").fetchone()[0]
        if versao > len(MIGRACOES):
            self.c.close()
            raise RuntimeError(f"{self.arquivo.name} foi feito por uma versão mais nova do servidor")
        for n in range(versao, len(MIGRACOES)):
            self.c.executescript(f"BEGIN; {MIGRACOES[n]} PRAGMA user_version = {n + 1}; COMMIT;")
        with self.c:
            for m in self.c.execute("SELECT id FROM musica WHERE portugues IS NULL AND letra IN ('ok', 'rascunho', 'sem_tempo')").fetchall():
                self.c.execute("UPDATE musica SET portugues = ? WHERE id = ?", (int(e_portugues([v["original"] for v in self.versos(m["id"])])), m["id"]))

    def fechar(self):
        self.c.close()

    def _um(self, sql, *valores):
        return self.c.execute(sql, valores).fetchone()

    # --- músicas ---
    def criar_musica(self, titulo, artista, origem="auto", **resto):
        """resto: ano, duracao, capa, isrc, disco, capa_url."""
        _origem(origem)
        if not titulo.strip() or not artista.strip():
            raise ValueError("música precisa de título e artista")
        r = {k: resto.pop(k, None) for k in ("ano", "duracao", "capa", "isrc", "disco", "capa_url")}
        if resto:
            raise TypeError(f"campos desconhecidos: {sorted(resto)}")
        with self.c:
            return self.c.execute(
                "INSERT INTO musica (titulo, artista, nome_origem, ano, duracao, capa, isrc, disco, capa_url, criada_em) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (titulo.strip(), artista.strip(), origem, r["ano"], r["duracao"], r["capa"], r["isrc"], r["disco"], r["capa_url"], time.time())).lastrowid

    def musica(self, musica_id):
        return self._um("SELECT * FROM musica WHERE id = ?", musica_id)

    def achar(self, r):
        """A música de um Resultado, ou None: pelo ISRC, que não muda se o dono corrigir o nome, ou pelo título e artista.
        O nome escrito de outro jeito só vale para música sem som aprendido: é a que entrou pelo modo fone e ainda não tocou na sala."""
        return (r.isrc and self._um("SELECT id FROM musica WHERE isrc = ? ORDER BY id", r.isrc)) or self._um(
            "SELECT id FROM musica WHERE titulo = ? COLLATE NOCASE AND artista = ? COLLATE NOCASE ORDER BY id", r.titulo.strip(), r.artista.strip()) or self.achar_solta(r.titulo, r.artista, sem_som=True)

    def achar_solta(self, titulo, artista, sem_som=False):
        """A música com esse nome, mesmo que mudem o jeito de escrever, o convidado no título ou a segunda banda no artista. A igual ganha da parecida."""
        c = chave_solta(titulo, artista)
        parecidas = [(chave_solta(m["titulo"], m["artista"]) != c, m["id"], m) for m in self.c.execute(
            "SELECT id, titulo, artista FROM musica" + (" WHERE NOT EXISTS (SELECT 1 FROM impressao WHERE musica_id = musica.id AND pronta = 1)" if sem_som else ""))
            if mesma(chave_solta(m["titulo"], m["artista"]), c)]
        return min(parecidas, key=lambda p: p[:2])[2] if parecidas else None

    def sem_capa(self):
        """As que o iTunes não tem. As que têm endereço de capa ainda vão ser baixadas dele."""
        return self.c.execute("SELECT id, titulo, artista, disco, ano FROM musica WHERE capa IS NULL AND capa_url IS NULL ORDER BY id DESC").fetchall()

    def sem_codigo(self):
        """As que entraram pelo modo fone, nunca tocaram na sala e não têm o código da gravação (ISRC)."""
        return self.c.execute("SELECT id, titulo, artista FROM musica WHERE isrc IS NULL AND NOT EXISTS (SELECT 1 FROM impressao WHERE musica_id = musica.id) "
                              "AND NOT EXISTS (SELECT 1 FROM historico WHERE musica_id = musica.id AND quem IS NOT 'fone') ORDER BY id DESC").fetchall()

    def guardar_codigo(self, musica_id, isrc):
        """Só se faltar, e se nenhuma outra música já o tiver. Devolve se guardou."""
        with self.c:
            return bool(isrc) and self.c.execute("UPDATE musica SET isrc = ?1 WHERE id = ?2 AND isrc IS NULL AND NOT EXISTS (SELECT 1 FROM musica WHERE isrc = ?1)",
                                                 (isrc, musica_id)).rowcount == 1

    def achar_ou_criar(self, r):
        m = self.achar(r)
        if m is None:
            return self.criar_musica(r.titulo, r.artista, ano=r.ano, isrc=r.isrc, disco=r.disco, capa_url=r.capa_url)
        self.completar(m["id"], capa_url=r.capa_url)
        self.guardar_codigo(m["id"], r.isrc)
        return m["id"]

    def completar(self, musica_id, capa=None, duracao=None, capa_url=None):
        """Preenche só o que estiver vazio. Devolve se mudou algo."""
        with self.c:
            return sum(self.c.execute(f"UPDATE musica SET {campo} = ? WHERE id = ? AND {campo} IS NULL", (valor, musica_id)).rowcount
                       for campo, valor in (("capa", capa), ("duracao", duracao), ("capa_url", capa_url)) if valor is not None) > 0

    def trocar_capas(self, capas):
        """O dono escolheu. capas: {id da música: (arquivo novo, o que está lá agora)}. Só troca se ainda for o que se espera. Devolve os ids que mudaram."""
        with self.c:
            return [id_ for id_, (nova, agora) in capas.items() if self.c.execute("UPDATE musica SET capa = ? WHERE id = ? AND capa IS ?", (nova, id_, agora)).rowcount]

    def letra_buscada(self, musica_id, quando):
        with self.c:
            self.c.execute("UPDATE musica SET letra_buscada_em = ? WHERE id = ?", (quando, musica_id))

    def renomear(self, musica_id, titulo, artista, origem):
        """Devolve False se o nome é do dono e quem pede é o automático."""
        _origem(origem)
        with self.c:
            return self.c.execute(
                "UPDATE musica SET titulo = ?, artista = ?, nome_origem = ? WHERE id = ? AND (nome_origem = 'auto' OR ? = 'dono')",
                (titulo, artista, origem, musica_id, origem)).rowcount == 1

    def corrigir_nome(self, musica_id, titulo, artista, disco, ano):
        """O dono corrige tudo de uma vez. A letra e a capa que faltavam voltam a ser procuradas, agora pelo nome certo.
        As curiosidades eram do nome antigo: saem, e são procuradas de novo."""
        if not titulo.strip() or not artista.strip():
            raise ValueError("música precisa de título e artista")
        with self.c:
            self.c.execute("UPDATE musica SET titulo = ?, artista = ?, disco = ?, ano = ?, nome_origem = 'dono', letra_buscada_em = NULL, "
                           "curiosidades = NULL, curiosidades_em = NULL WHERE id = ?", (titulo.strip(), artista.strip(), disco, ano, musica_id))

    # --- curiosidades ---
    def salvar_curiosidades(self, musica_id, lista):
        with self.c:
            self.c.execute("UPDATE musica SET curiosidades = ?, curiosidades_em = ? WHERE id = ?",
                           (json.dumps(lista, ensure_ascii=False) if lista else None, time.time(), musica_id))

    def curiosidades(self, musica_id):
        """A lista, ou None se não há nenhuma guardada. Vazia: o dono apagou todas, e elas não são procuradas de novo."""
        m = self.musica(musica_id)
        return json.loads(m["curiosidades"]) if m and m["curiosidades"] else None

    def mudar_curiosidades(self, musica_id, lista):
        """O dono apagou ou trouxe de volta. A data da busca não muda."""
        with self.c:
            self.c.execute("UPDATE musica SET curiosidades = ? WHERE id = ?", (json.dumps(lista, ensure_ascii=False), musica_id))

    def sem_curiosidades(self, procuradas_antes_de):
        """As que nunca foram procuradas, e as que não deram nada há muito tempo."""
        return self.c.execute("SELECT * FROM musica WHERE curiosidades IS NULL AND coalesce(curiosidades_em, 0) < ? ORDER BY id", (procuradas_antes_de,)).fetchall()

    # --- "não é essa" ---
    def recusar(self, musica_id):
        """Como lembrar da música recusada, mesmo que ela saia daqui."""
        m = self.musica(musica_id)
        return {k: m[k] for k in ("id", "isrc", "titulo", "artista")}

    def recusada(self, r, recusadas):
        """O Resultado diz uma das músicas que o dono já disse que não são?"""
        if not recusadas:
            return False
        m = None if r.musica_id else self.achar(r)
        id_, nome = r.musica_id or (m and m["id"]), r.titulo and (r.titulo.strip().casefold(), r.artista.strip().casefold())
        return any(id_ == x["id"] or (r.isrc and r.isrc == x["isrc"]) or nome == (x["titulo"].casefold(), x["artista"].casefold()) for x in recusadas)

    def tirar_vez(self, musica_id, historico, impressoes, nova):
        """O dono disse que não era ela: sai do histórico, e o som que respondeu agora ou foi aprendido nesta vez deixa de ser dela.
        nova: ela só entrou aqui por causa deste engano. Se nada mais a usa, sai também. Devolve se saiu."""
        with self.c:
            self.c.executemany("DELETE FROM historico WHERE musica_id = ? AND id = ?", [(musica_id, h) for h in historico])
            self.c.executemany("DELETE FROM impressao WHERE musica_id = ? AND id = ?", [(musica_id, i) for i in impressoes])
            return bool(nova) and self.c.execute(
                "DELETE FROM musica WHERE id = ?1 AND nome_origem = 'auto' AND letra_origem = 'auto' AND NOT EXISTS (SELECT 1 FROM historico WHERE musica_id = ?1) "
                "AND NOT EXISTS (SELECT 1 FROM impressao WHERE musica_id = ?1) AND NOT EXISTS (SELECT 1 FROM faixa WHERE musica_id = ?1)", (musica_id,)).rowcount == 1

    # --- apagar e desfazer ---
    # Uma foto são as linhas como estavam: [(tabela, linhas)], na ordem em que podem voltar. Os ids voltam os mesmos.
    def _fotografar(self, tabela, onde, valor):
        return tabela, [dict(r) for r in self.c.execute(f"SELECT * FROM {tabela} WHERE {onde}", (valor,))]

    def apagar_musica(self, musica_id):
        """Tira a música, a letra, o histórico e as impressões. Devolve a foto, para devolver() desfazer.
        O Olaf continua com o som, mas sem a linha daqui ele não vale nada: a música volta a ser desconhecida."""
        foto = [self._fotografar("musica", "id = ?", musica_id)] + [
            self._fotografar(t, "musica_id = ?", musica_id) for t in ("faixa", "verso", "impressao", "historico")]
        anterior_de = [r["id"] for r in self.c.execute("SELECT id FROM sem_nome WHERE anterior_id = ?", (musica_id,))]
        with self.c:
            self.c.execute("DELETE FROM impressao WHERE musica_id = ?", (musica_id,))     # antes: solta, ela viraria um som sem nome
            self.c.execute("DELETE FROM musica WHERE id = ?", (musica_id,))
        return foto + [("anterior", [dict(id=i, anterior_id=musica_id) for i in anterior_de])]

    def apagar_sem_nome(self, id_):
        impressao, foto = self.sem_nome(id_)["impressao_id"], self.fotografar_sem_nome(id_)
        with self.c:
            self.c.execute("DELETE FROM sem_nome WHERE id = ?", (id_,))
            self.c.execute("DELETE FROM impressao WHERE id = ?", (impressao,))
        return foto

    def _sem_apagadas(self, s):
        """A música que tocou antes desta pode ter sido apagada depois da foto."""
        return {**s, "anterior_id": s["anterior_id"] if self.musica(s["anterior_id"]) else None}

    def devolver(self, foto):
        with self.c:
            for tabela, linhas in foto:
                for r in linhas:
                    if tabela == "sem_nome":
                        r = self._sem_apagadas(r)
                    if tabela == "anterior":
                        self.c.execute("UPDATE sem_nome SET anterior_id = ? WHERE id = ?", (r["anterior_id"], r["id"]))
                    else:
                        self.c.execute(f"INSERT INTO {tabela} ({', '.join(r)}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))

    def tirar_nome(self, foto, musica_id):
        """Desfaz dar_nome(): a foto é de fotografar_sem_nome(). A música criada só para isso some, se ninguém mais a usa."""
        impressoes, (_, [s]), (_, vezes) = foto
        s = self._sem_apagadas(s)
        with self.c:
            for r in impressoes[1]:
                self.c.execute(f"INSERT INTO impressao ({', '.join(r)}) VALUES ({', '.join('?' * len(r))}) "
                               "ON CONFLICT (id) DO UPDATE SET musica_id = excluded.musica_id, inicio = excluded.inicio", tuple(r.values()))
            self.c.execute(f"INSERT INTO sem_nome ({', '.join(s)}) VALUES ({', '.join('?' * len(s))})", tuple(s.values()))
            for r in vezes:
                self.c.execute("UPDATE historico SET musica_id = NULL, sem_nome_id = ?, quem = ? WHERE id = ?", (s["id"], r["quem"], r["id"]))
            if musica_id is not None:
                self.c.execute("DELETE FROM musica WHERE id = ? AND NOT EXISTS (SELECT 1 FROM historico WHERE musica_id = musica.id) "
                               "AND NOT EXISTS (SELECT 1 FROM impressao WHERE musica_id = musica.id)", (musica_id,))

    def pedaco_vizinho(self, musica_id, s, folga=5):
        """Uma parada no meio da música pode ter dividido o som em dois. Devolve (impressão do outro pedaço, segundos entre os dois começos):
        negativo se o outro veio antes. Só vale para pedaço que também não tinha nome, porque aí a impressão tem o tamanho exato do que tocou."""
        for h in self.c.execute("SELECT * FROM historico WHERE musica_id = ? AND quem = 'dono'", (musica_id,)).fetchall():
            antes, depois = s["ouvida_em"] - (h["inicio"] + h["tocou"]), h["inicio"] - (s["ouvida_em"] + s["tocou"])
            if min(abs(antes), abs(depois)) <= folga:
                i = self._um("SELECT * FROM impressao WHERE musica_id = ? AND abs(duracao - ?) < 0.5", musica_id, h["tocou"])
                if i:
                    return i, h["inicio"] - s["ouvida_em"]
        return None

    def mover_impressao(self, impressao_id, inicio):
        with self.c:
            self.c.execute("UPDATE impressao SET inicio = ? WHERE id = ?", (inicio, impressao_id))

    def fotografar_sem_nome(self, id_):
        return [self._fotografar("impressao", "id = ?", self.sem_nome(id_)["impressao_id"]), self._fotografar("sem_nome", "id = ?", id_),
                self._fotografar("historico", "sem_nome_id = ?", id_)]

    def fotografar_letra(self, musica_id):
        m = self.musica(musica_id)
        return {k: m[k] for k in ("letra", "letra_origem", "portugues")}, self._fotografar("verso", "musica_id = ?", musica_id)[1]

    def devolver_letra(self, musica_id, foto):
        campos, versos = foto
        with self.c:
            self.c.execute("DELETE FROM verso WHERE musica_id = ?", (musica_id,))
            for v in versos:
                self.c.execute(f"INSERT INTO verso ({', '.join(v)}) VALUES ({', '.join('?' * len(v))})", tuple(v.values()))
            self.c.execute("UPDATE musica SET letra = ?, letra_origem = ?, portugues = ? WHERE id = ?", (*campos.values(), musica_id))

    # --- letra e tradução ---
    def salvar_letra(self, musica_id, situacao, versos, origem):
        """versos: lista de dicionários com original e, se houver, inicio, fim e duvida. Troca a letra inteira.
        A tradução dos versos que não mudaram é mantida. Devolve False se a letra é do dono e quem pede é o automático."""
        _origem(origem)
        if situacao in ("sem_letra", "instrumental") and versos:
            raise ValueError(f"situação {situacao} não leva versos")
        if situacao in ("ok", "rascunho") and (not versos or any(v.get("inicio") is None or v.get("fim") is None for v in versos)):
            raise ValueError(f"situação {situacao} exige início e fim em cada verso")
        with self.c:
            m = self.musica(musica_id)
            if m is None:
                raise KeyError(musica_id)
            if origem == "auto" and m["letra_origem"] == "dono":
                return False
            antes = {}
            for v in self.c.execute("SELECT * FROM verso WHERE musica_id = ? AND traducao IS NOT NULL ORDER BY traducao_origem", (musica_id,)):
                antes[v["original"]] = (v["traducao"], v["traducao_origem"])  # a do dono vem por último e vence
            self.c.execute("DELETE FROM verso WHERE musica_id = ?", (musica_id,))
            for n, v in enumerate(versos, 1):
                traducao, de_quem = antes.get(v["original"], (None, None))
                self.c.execute("INSERT INTO verso VALUES (?,?,?,?,?,?,?,?)", (
                    musica_id, n, v.get("inicio"), v.get("fim"), v["original"], int(bool(v.get("duvida"))), traducao, de_quem))
            portugues = int(e_portugues([v["original"] for v in versos])) if versos else None
            self.c.execute("UPDATE musica SET letra = ?, letra_origem = ?, portugues = ? WHERE id = ?", (situacao, origem, portugues, musica_id))
        return True

    def versos(self, musica_id):
        return self.c.execute("SELECT * FROM verso WHERE musica_id = ? ORDER BY numero", (musica_id,)).fetchall()

    def salvar_traducoes(self, traducoes, origem):
        """traducoes: {código do verso: texto}. Devolve quantos códigos caíram em cada caso."""
        _origem(origem)
        conta = dict(salvos=0, recusados=0, desconhecidos=0, do_dono=0)
        with self.c:
            for cod, texto in traducoes.items():
                achou = CODIGO.match(cod)
                v = achou and self._um("SELECT * FROM verso WHERE musica_id = ? AND numero = ?", int(achou[1]), int(achou[2]))
                if not v or not texto.strip():
                    conta["desconhecidos"] += 1
                elif marca(v["original"]) != achou[3].upper():
                    conta["recusados"] += 1  # a letra mudou depois do pedido
                elif origem == "auto" and v["traducao_origem"] == "dono":
                    conta["do_dono"] += 1
                else:
                    self.c.execute("UPDATE verso SET traducao = ?, traducao_origem = ? WHERE musica_id = ? AND numero = ?",
                                   (texto.strip(), origem, v["musica_id"], v["numero"]))
                    conta["salvos"] += 1
        return conta

    def codigos(self, musica_id):
        return {codigo(musica_id, v["numero"], v["original"]): v["original"] for v in self.versos(musica_id)}

    def traduzir_a_mao(self, musica_id, textos):
        """textos: {número do verso: tradução}. Vazio tira a tradução. Só o que mudou passa a ser do dono."""
        with self.c:
            for numero, texto in textos.items():
                novo = texto.strip() or None
                self.c.execute("UPDATE verso SET traducao = ?, traducao_origem = ? WHERE musica_id = ? AND numero = ? AND traducao IS NOT ?",
                               (novo, novo and "dono", musica_id, numero, novo))

    # --- impressões do som ---
    def criar_impressao(self, duracao, musica_id=None, inicio=0.0, velocidade=1.0, pronta=True):
        """velocidade: quantos segundos da música passam em cada segundo do som aprendido."""
        with self.c:
            return self.c.execute("INSERT INTO impressao (musica_id, inicio, velocidade, duracao, criada_em, pronta) VALUES (?,?,?,?,?,?)",
                                  (musica_id, inicio, velocidade, duracao, time.time(), int(pronta))).lastrowid

    def ligar_impressao(self, impressao_id, musica_id):
        """Dá nome a uma impressão. Com None, tira o nome ("não é essa")."""
        with self.c:
            if not self.c.execute("UPDATE impressao SET musica_id = ? WHERE id = ?", (musica_id, impressao_id)).rowcount:
                raise KeyError(impressao_id)

    def impressao_pronta(self, impressao_id):
        with self.c:
            self.c.execute("UPDATE impressao SET pronta = 1 WHERE id = ?", (impressao_id,))

    def descartar_inacabadas(self):
        """Ao ligar: o que estava sendo aprendido quando o servidor caiu não conta como aprendido."""
        with self.c:
            return self.c.execute("DELETE FROM impressao WHERE pronta = 0").rowcount

    def descartar_impressao(self, impressao_id):
        with self.c:
            self.c.execute("DELETE FROM impressao WHERE id = ?", (impressao_id,))

    def trocar_impressoes(self, musica_id, nova, de, ate, folga=5):
        """Tira as impressões que a nova cobre inteiras. Devolve quantas."""
        with self.c:
            return self.c.execute("DELETE FROM impressao WHERE musica_id = ? AND id != ? AND inicio >= ? AND inicio + duracao * velocidade <= ?",
                                  (musica_id, nova, de - folga, ate + folga)).rowcount

    def impressao(self, impressao_id):
        return self._um("SELECT * FROM impressao WHERE id = ? AND pronta = 1", impressao_id)

    def falta_aprender(self, musica_id, de, ate):
        """Os pedaços da música, entre dois pontos em segundos, que nenhuma impressão cobre."""
        faltam = [(de, ate)]
        for i in self.c.execute("SELECT inicio, inicio + duracao * velocidade AS fim FROM impressao WHERE musica_id = ? AND pronta = 1", (musica_id,)):
            faltam = [p for a, b in faltam for p in ((a, min(b, i["inicio"])), (max(a, i["fim"]), b)) if p[1] > p[0]]
        return sorted(set(faltam))

    def musica_da_impressao(self, impressao_id):
        """None se a impressão não tem nome ou não existe neste banco."""
        i = self._um("SELECT musica_id FROM impressao WHERE id = ?", impressao_id)
        return i and i["musica_id"]

    # --- músicas sem nome ---
    def criar_sem_nome(self, ouvida_em, tocou, som, anterior_id=None, falta_shazam=False, recusadas=()):
        with self.c:
            id_ = self.c.execute("INSERT INTO sem_nome (ouvida_em, tocou, som, anterior_id, falta_shazam, recusadas) VALUES (?,?,?,?,?,?)",
                                 (ouvida_em, tocou, som, anterior_id, int(falta_shazam), json.dumps(list(recusadas), ensure_ascii=False) if recusadas else None)).lastrowid
            self.c.execute("INSERT INTO historico (sem_nome_id, inicio, tocou) VALUES (?,?,?)", (id_, ouvida_em, tocou))
        return id_

    def sem_nome(self, id_):
        return self._um("SELECT * FROM sem_nome WHERE id = ?", id_)

    def sem_nome_da_impressao(self, impressao_id):
        return self._um("SELECT * FROM sem_nome WHERE impressao_id = ?", impressao_id)

    def recusadas(self, sem_nome_id):
        s = self.sem_nome(sem_nome_id)
        return json.loads(s["recusadas"] or "[]") if s else []

    def toques_perto_de_sem_nome(self, antes=3 * 3600):
        """([o histórico desde pouco antes da mais antiga sem nome], {id: a sem nome, e se o som dela já foi aprendido}).
        O que tocou no fone fica de fora: não faz parte da sequência da sala."""
        sons = {s["id"]: s for s in self.c.execute("SELECT s.*, coalesce(i.pronta, 0) AS pronta, (SELECT min(inicio) FROM historico WHERE sem_nome_id = s.id) AS desde "
                                                   "FROM sem_nome s LEFT JOIN impressao i ON i.id = s.impressao_id")}
        if not sons:
            return [], sons
        toques = self.c.execute("SELECT h.inicio, h.tocou, h.sem_nome_id, m.titulo, m.artista, s.situacao, s.impressao_id FROM historico h LEFT JOIN musica m ON m.id = h.musica_id "
                                "LEFT JOIN sem_nome s ON s.id = h.sem_nome_id WHERE h.inicio >= ? AND h.quem IS NOT 'fone' ORDER BY h.inicio, h.id", (min(s["desde"] or s["ouvida_em"] for s in sons.values()) - antes,))
        return [dict(t) for t in toques], sons

    def achar_parecida(self, chave, fazer_chave):
        """O id da música cujo nome só muda no jeito de escrever, ou None."""
        return next((m["id"] for m in self.c.execute("SELECT id, titulo, artista FROM musica") if fazer_chave(m["titulo"], m["artista"]) == chave), None)

    def grafia_da_banda(self, artista):
        """Como a banda já está escrita aqui, se só mudarem as maiúsculas."""
        a = self._um("SELECT artista FROM musica WHERE artista = ? COLLATE NOCASE ORDER BY id", artista)
        return a["artista"] if a else artista

    def vezes_sem_nome(self, sem_nome_id):
        return [h["id"] for h in self.c.execute("SELECT id FROM historico WHERE sem_nome_id = ?", (sem_nome_id,))]

    def proxima_sem_nome(self, agora):
        return self._um("SELECT * FROM sem_nome WHERE situacao = 'procurando' AND proxima <= ? ORDER BY proxima, id LIMIT 1", agora)

    def mudar_sem_nome(self, id_, **campos):
        if sobra := set(campos) - {"impressao_id", "transcricao", "trecho", "situacao", "som", "falta_shazam", "palpite", "falhas", "proxima"}:
            raise TypeError(f"campos desconhecidos: {sorted(sobra)}")
        with self.c:
            self.c.execute(f"UPDATE sem_nome SET {', '.join(f'{k} = ?' for k in campos)} WHERE id = ?", (*campos.values(), id_))

    def juntar_sem_nome(self, repetida, outra):
        """É a mesma música sem nome, que tocou de novo: fica uma só, com as duas vezes no histórico."""
        todas = {x["id"]: x for x in self.recusadas(repetida) + self.recusadas(outra)}
        with self.c:
            self.c.execute("UPDATE sem_nome SET recusadas = ? WHERE id = ?", (json.dumps(list(todas.values()), ensure_ascii=False) if todas else None, outra))
            self.c.execute("UPDATE historico SET sem_nome_id = ? WHERE sem_nome_id = ?", (outra, repetida))
            self.c.execute("DELETE FROM sem_nome WHERE id = ?", (repetida,))

    def dar_nome(self, sem_nome_id, musica_id, inicio=0.0, quem=None):
        """inicio: ponto da música em que o som guardado começa; None se não se sabe, e aí a impressão é descartada, para não ensinar errado.
        O histórico passa para a música antes de a linha sair daqui."""
        with self.c:
            if inicio is None:
                self.c.execute("DELETE FROM impressao WHERE id = (SELECT impressao_id FROM sem_nome WHERE id = ?)", (sem_nome_id,))
            self.c.execute("UPDATE impressao SET musica_id = ?, inicio = ? WHERE id = (SELECT impressao_id FROM sem_nome WHERE id = ?)",
                           (musica_id, inicio, sem_nome_id))
            self.c.execute("UPDATE historico SET musica_id = ?, sem_nome_id = NULL, quem = ? WHERE sem_nome_id = ?", (musica_id, quem, sem_nome_id))
            self.c.execute("DELETE FROM sem_nome WHERE id = ?", (sem_nome_id,))

    def letras(self):
        """{id da música: letra inteira}, das que têm letra confirmada."""
        saida = {}
        for v in self.c.execute("SELECT v.musica_id, v.original FROM verso v JOIN musica m ON m.id = v.musica_id "
                                "WHERE m.letra IN ('ok', 'sem_tempo') ORDER BY v.musica_id, v.numero"):
            saida.setdefault(v["musica_id"], []).append(v["original"])
        return {id_: "\n".join(versos) for id_, versos in saida.items()}

    # --- histórico ---
    def tocou(self, musica_id, inicio, tocou, quem):
        with self.c:
            return self.c.execute("INSERT INTO historico (musica_id, inicio, tocou, quem) VALUES (?,?,?,?)", (musica_id, inicio, tocou, quem)).lastrowid

    def tocou_ate(self, historico_id, hora):
        """Atualiza quanto tocou. Grava de 10 em 10 segundos, para poupar o cartão."""
        with self.c:
            self.c.execute("UPDATE historico SET tocou = ? - inicio WHERE id = ? AND ? - inicio - tocou >= 10", (hora, historico_id, hora))

    def mudar_inicio(self, historico_id, hora):
        with self.c:
            self.c.execute("UPDATE historico SET inicio = ?, tocou = 0 WHERE id = ?", (hora, historico_id))

    # --- o que vai para as telas (STYLE.md, seção 12) ---
    def mensagem_musica(self, musica_id):
        m = self.musica(musica_id)
        if m is None:
            raise KeyError(musica_id)
        f = self._um("SELECT d.nome, d.ano, d.capa, f.numero FROM faixa f JOIN disco d ON d.id = f.disco_id WHERE f.musica_id = ? ORDER BY d.id LIMIT 1", musica_id)
        capa, letra = m["capa"] or (f and f["capa"]), None
        if m["letra"] in SITUACAO_NA_TELA:
            com_tempo, rascunho = m["letra"] != "sem_tempo", m["letra"] == "rascunho"
            letra = {"situacao": SITUACAO_NA_TELA[m["letra"]], "versos": [{
                "id": f"V{v['numero']:02d}", "inicio": v["inicio"] if com_tempo else None, "fim": v["fim"] if com_tempo else None,
                "original": v["original"], "traducao": None if rascunho else v["traducao"]} for v in self.versos(musica_id)]}
        return {"tipo": "musica", "id": str(m["id"]), "titulo": sem_remaster(m["titulo"]), "artista": m["artista"], "disco": f["nome"] if f else sem_remaster(m["disco"]),
                "ano": m["ano"] or (f and f["ano"]), "faixa": f and f["numero"], "duracao": m["duracao"],
                "capa": capa and f"/capas/{capa}", "letra": letra,
                "curiosidades": [{k: c[k] for k in ("texto", "fonte", "link")} for c in json.loads(m["curiosidades"] or "[]")]}

    # --- backup ---
    def backup(self, destino):
        """Cópia segura com o servidor ligado. Só aparece no destino depois de conferida."""
        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        parcial = destino.with_name(destino.name + ".parcial")
        parcial.unlink(missing_ok=True)
        copia = sqlite3.connect(parcial)
        try:
            self.c.backup(copia)
            copia.execute("PRAGMA journal_mode = DELETE")
            _conferir(copia, parcial)
        finally:
            copia.close()
        os.replace(parcial, destino)
        return destino

    def restaurar(self, origem, antes):
        """Volta para o backup 'origem'. O que havia é guardado em 'antes'."""
        if not Path(origem).is_file():
            raise FileNotFoundError(origem)
        velho = sqlite3.connect(origem)
        try:
            _conferir(velho, origem)
            versao = velho.execute("PRAGMA user_version").fetchone()[0]
            if versao != len(MIGRACOES):
                raise RuntimeError(f"backup da versão {versao}; este servidor usa a {len(MIGRACOES)}")
            self.backup(antes)
            velho.backup(self.c)
        finally:
            velho.close()


def _conferir(conexao, nome):
    try:
        ok = conexao.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.DatabaseError:
        ok = False
    if not ok:
        raise RuntimeError(f"{nome}: arquivo com defeito")
