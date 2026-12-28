"""O que o painel lê e pede. Ler é livre na rede de casa; todo o resto passa por porteiro(), que exige a senha.

Cada alteração devolve um número em "desfazer", que vale por um minuto. O arquivo do que foi apagado (capa, trecho) só some depois disso."""
import asyncio
import base64
import hashlib
import itertools
import json
import logging
import math
import re
import sqlite3
import time
from pathlib import Path

from aiohttp import web

from . import tradutor
from .busca import tipo_da_imagem
from .chaves import PODEM, Chaves, Desligado
from .conferir import posicao_inicial
from .letras import calcular_fins, ler_colado, sem_remaster
from .senha import MINIMO, Senha

log = logging.getLogger(__name__)
API = "/painel/api"
SEM_SENHA = {f"{API}/entrar", f"{API}/sair"}
DESFAZER = 60
VERSOS_MAXIMO, TEXTO_MAXIMO = 1000, 500


class Recusa(Exception):
    """O pedido não pode ser feito. A mensagem aparece para o dono."""

    def __init__(self, texto, codigo=400):
        super().__init__(texto)
        self.codigo = codigo


def versao(banco, musica_id):
    """Muda se a letra ou o tempo mudar. A tradução fica de fora: ela pode chegar enquanto o dono corrige a letra."""
    conteudo = [banco.musica(musica_id)["letra"]] + [(v["original"], v["inicio"], v["fim"]) for v in banco.versos(musica_id)]
    return hashlib.sha1(json.dumps(conteudo).encode()).hexdigest()[:12]


def _texto(d, campo, obrigatorio=False, maximo=200):
    t = d.get(campo)
    t = " ".join(t.split()) if isinstance(t, str) else ""
    if obrigatorio and not t:
        raise Recusa("Escreva a música e a banda.")
    if len(t) > maximo:
        raise Recusa("Texto comprido demais.")
    return t or None


def _ano(d):
    a = str(d.get("ano") or "").strip()
    if a and not re.fullmatch(r"(1[89]|20)\d\d", a):
        raise Recusa("Escreva o ano com quatro números, como 1974.")
    return int(a) if a else None


def _tempo(v):
    if v is not None and not (isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v < 36000):
        raise Recusa("O tempo de um verso não faz sentido.")
    return v if v is None else round(float(v), 2)


class Painel:
    def __init__(self, banco, canal, pasta_dados, escuta=None, busca=None, desfazer=DESFAZER, copias=None, reiniciar=None, chaves=None, testar=None):
        """reiniciar: função que para o servidor e liga de novo, para trocar os arquivos na hora de restaurar um backup.
        testar: função que pergunta a um serviço se ele está funcionando (servidor/chaves.py)."""
        self.chaves, self.testar = chaves or Chaves(), testar
        self.copias, self.reiniciar = copias, reiniciar
        self.banco, self.canal, self.escuta, self.busca = banco, canal, escuta, busca
        self.dados, self.prazo = Path(pasta_dados), desfazer
        self.senha = Senha(self.dados / "senha-do-painel.json")
        self._desfazer, self._numero, self._lote, self._tarefas = {}, itertools.count(1), itertools.count(1), set()
        self._entrando = asyncio.Lock()
        self._varrer()

    def _varrer(self):
        """O servidor desligou antes de apagar um arquivo cujo dono já não existe."""
        for a in (self.dados / "capas").glob("*"):
            if re.fullmatch(r"\d+(-\d+)?\.(jpg|png)", a.name) and not self.banco._um("SELECT 1 FROM musica WHERE capa = ?1 UNION SELECT 1 FROM disco WHERE capa = ?1", a.name):
                a.unlink()
        for a in (self.dados / "sem_nome").glob("*"):
            if (n := re.fullmatch(r"(\d+)-trecho\.wav", a.name)) and not self.banco._um("SELECT 1 FROM sem_nome WHERE id = ?", int(n[1])):
                a.unlink()

    # --- quem pode ---
    @web.middleware
    async def porteiro(self, pedido, handler):
        if not pedido.path.startswith("/painel"):
            return await handler(pedido)
        if pedido.method not in ("GET", "HEAD"):
            if "X-Meddle-Groove" not in pedido.headers:        # um site aberto no mesmo navegador não consegue mandar este cabeçalho
                return web.json_response({"erro": "Pedido de fora do painel."}, status=403)
            if pedido.path not in SEM_SENHA and not self.senha.vale(pedido.cookies.get("painel")):
                return web.json_response({"erro": "Entre com a senha para alterar."}, status=401)
        try:
            return await handler(pedido)
        except web.HTTPRequestEntityTooLarge:
            return web.json_response({"erro": "O arquivo é grande demais."}, status=413)
        except Recusa as r:
            return web.json_response({"erro": str(r)}, status=r.codigo)
        except sqlite3.IntegrityError as erro:            # desfazer uma ação que dependia de algo já apagado
            log.warning("não deu para desfazer em %s: %r", pedido.path, erro)
            return web.json_response({"erro": "Algo mudou depois disso, e não dá mais para fazer."}, status=409)
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError, KeyError, TypeError, ValueError) as erro:
            log.warning("pedido estranho em %s: %r", pedido.path, erro)
            return web.json_response({"erro": "Não entendi o pedido."}, status=400)

    async def entrar(self, pedido):
        senha = (await pedido.json())["senha"]
        async with self._entrando:         # uma de cada vez: senão, muitas juntas passariam antes de os erros contarem
            await self._conferir_senha(senha, pedido.remote)
        r = web.json_response({"ok": True})
        r.set_cookie("painel", self.senha.abrir(), max_age=7 * 24 * 3600, httponly=True, samesite="Strict", path="/painel")
        return r

    async def _conferir_senha(self, senha, de_onde):
        if falta := self.senha.falta_esperar():
            raise Recusa(f"Muitas tentativas. Espere {falta} segundos.", 429)
        if not self.senha.existe:
            if de_onde not in ("127.0.0.1", "::1"):      # senão, o primeiro da rede a chegar escolheria a senha
                raise Recusa("Crie a senha no aparelho em que o servidor está ligado.", 403)
            if len(senha) < MINIMO:
                raise Recusa(f"Use pelo menos {MINIMO} letras ou números.")
            await asyncio.to_thread(self.senha.criar, senha)
        elif not await asyncio.to_thread(self.senha.confere, senha):
            raise Recusa("Senha errada.", 403)

    async def sair(self, pedido):
        self.senha.sair(pedido.cookies.get("painel"))
        r = web.json_response({"ok": True})
        r.del_cookie("painel", path="/painel")
        return r

    # --- desfazer ---
    def _pode_desfazer(self, volta, depois=None):
        """volta: função que desfaz. depois: o que só acontece quando não dá mais para desfazer."""
        n = str(next(self._numero))
        self._desfazer[n] = volta, depois, asyncio.get_running_loop().call_later(self.prazo, self._vencer, n)
        return n

    def _vencer(self, n):
        _, depois, relogio = self._desfazer.pop(n)
        relogio.cancel()
        if depois:
            depois()

    async def desfazer(self, pedido):
        guardado = self._desfazer.pop(pedido.match_info["n"], None)
        if not guardado:
            raise Recusa("Não dá mais para desfazer.", 410)
        volta, _, relogio = guardado
        relogio.cancel()
        volta()
        return web.json_response({"ok": True})

    async def fechar(self):
        for n in list(self._desfazer):
            self._vencer(n)
        for t in self._tarefas:
            t.cancel()
        await asyncio.gather(*self._tarefas, return_exceptions=True)

    # --- ler ---
    def _musica(self, pedido):
        m = self.banco.musica(int(pedido.match_info["id"]))
        if m is None:
            raise Recusa("Esta música não existe mais.", 404)
        return m

    def _sem_nome(self, pedido):
        s = self.banco.sem_nome(int(pedido.match_info["id"]))
        if s is None:
            raise Recusa("Esta música já ganhou nome ou foi apagada.", 404)
        return s

    def _traducao(self, m, faltam):
        if m["letra"] in ("sem_letra", "instrumental") or m["portugues"]:
            return "nao_precisa"
        return "espera_letra" if m["letra"] == "rascunho" else "fila" if faltam else "ok"

    def _resumo(self, m, faltam):
        ouvido = None
        if m["duracao"]:
            ouvido = round(100 - 100 * sum(b - a for a, b in self.banco.falta_aprender(m["id"], 0, m["duracao"])) / m["duracao"])
        return {k: m[k] for k in ("id", "titulo", "artista", "disco", "ano", "duracao", "letra")} | {
            "titulo": sem_remaster(m["titulo"]), "disco": sem_remaster(m["disco"]), "capa": m["capa"] and f"/capas/{m['capa']}", "traducao": self._traducao(m, faltam), "faltam": faltam, "ouvido": ouvido}

    async def tudo(self, pedido):
        faltam = dict(self.banco.c.execute("SELECT musica_id, count(*) FROM verso WHERE traducao IS NULL GROUP BY musica_id").fetchall())
        musicas = self.banco.c.execute("SELECT * FROM musica ORDER BY artista COLLATE NOCASE, disco COLLATE NOCASE, id").fetchall()
        sem_nome = self.banco.c.execute("SELECT s.*, m.titulo AS antes, m.artista AS antes_de FROM sem_nome s LEFT JOIN musica m ON m.id = s.anterior_id "
                                        "ORDER BY s.ouvida_em DESC").fetchall()
        historico = self.banco.c.execute("SELECT * FROM historico ORDER BY inicio DESC LIMIT 300").fetchall()
        return web.json_response({
            "liberado": self.senha.vale(pedido.cookies.get("painel")), "tem_senha": self.senha.existe,
            "musicas": [self._resumo(m, faltam.get(m["id"], 0)) for m in musicas],
            "sem_nome": [self._pistas(s) for s in sem_nome if s["situacao"] == "do_dono"],
            "procurando": sum(s["situacao"] == "procurando" for s in sem_nome),
            "historico": [{k: h[k] for k in ("musica_id", "sem_nome_id", "inicio", "tocou", "quem")} for h in historico]}, headers={"Cache-Control": "no-store"})

    def _pistas(self, s):
        partes = json.loads(s["transcricao"] or "[]")
        return {"id": s["id"], "ouvida_em": s["ouvida_em"], "tocou": s["tocou"], "trecho": bool(s["trecho"]),
                "antes": s["antes"] and {"titulo": sem_remaster(s["antes"]), "artista": s["antes_de"]},
                "ouvi": " / ".join(filter(None, (" ".join(t for *_, t in p) for p in partes))), "palpite": json.loads(s["palpite"] or "null")}

    async def musica(self, pedido):
        m = self._musica(pedido)
        versos = self.banco.versos(m["id"])
        return web.json_response(self._resumo(m, sum(not v["traducao"] for v in versos)) | {"versao": versao(self.banco, m["id"]),
            "curiosidades": self.banco.curiosidades(m["id"]), "curiosidades_em": m["curiosidades_em"], "versos": [
            {k: v[k] for k in ("numero", "original", "inicio", "fim", "duvida", "traducao")} for v in versos]}, headers={"Cache-Control": "no-store"})

    async def trecho(self, pedido):
        s = self._sem_nome(pedido)
        caminho = self.dados / "sem_nome" / (s["trecho"] or "-")
        if not caminho.is_file():
            raise Recusa("O trecho não existe mais.", 404)
        return web.FileResponse(caminho, headers={"Cache-Control": "no-store"})

    # --- nomes e apagar ---
    def _avisar(self, musica_id):
        if self.banco.musica(musica_id):
            self.canal.atualizar_musica(self.banco.mensagem_musica(musica_id))

    def _procurar_o_que_falta(self, musica_id):
        from .servicos import Resultado
        return self.busca.pedir(musica_id, Resultado("dono", 0.0)) if self.busca else None

    async def corrigir_nome(self, pedido):
        d = await pedido.json()
        m = self._musica(pedido)
        novo = _texto(d, "titulo", True), _texto(d, "artista", True), _texto(d, "disco"), _ano(d)
        foto = self.banco.fotografar_letra(m["id"])
        if self.busca:
            self.busca.desistir(m["id"])           # a que está a caminho é a do nome antigo
        self.banco.corrigir_nome(m["id"], *novo)
        self._avisar(m["id"])
        self._procurar_o_que_falta(m["id"])

        def volta():
            if self.busca:
                self.busca.desistir(m["id"])
            agora = self.banco.musica(m["id"])
            if agora and m["letra"] == "sem_letra" and agora["letra_origem"] == "auto":
                self.banco.devolver_letra(m["id"], foto)         # a que chegou nesse meio tempo é a do nome desfeito
            with self.banco.c:
                self.banco.c.execute("UPDATE musica SET titulo = ?, artista = ?, disco = ?, ano = ?, nome_origem = ?, curiosidades = ?, curiosidades_em = ?, "
                                     "letra_buscada_em = ? WHERE id = ?",
                                     (m["titulo"], m["artista"], m["disco"], m["ano"], m["nome_origem"], m["curiosidades"], m["curiosidades_em"], m["letra_buscada_em"], m["id"]))
            self._avisar(m["id"])
        return web.json_response({"desfazer": self._pode_desfazer(volta)})

    async def apagar_musica(self, pedido):
        m = self._musica(pedido)
        if self.canal.estado["musica_id"] == str(m["id"]):
            raise Recusa("Ela está tocando agora e voltaria em seguida. Apague depois que a música parar.", 409)
        foto = self.banco.apagar_musica(m["id"])
        if self.busca:
            self.busca.desistir(m["id"])
        if self.escuta:
            self.escuta.esquecer_musica(m["id"])
        log.info("o dono apagou a música %d: %s, %s", m["id"], m["titulo"], m["artista"])
        return web.json_response({"desfazer": self._pode_desfazer(lambda: self.banco.devolver(foto), lambda: self._sumir("capas", m["capa"]))})

    async def procurar_capa(self, pedido):
        termo = _texto(await pedido.json(), "termo", maximo=100)
        if not termo or not self.busca:
            return web.json_response({"achadas": []})
        try:
            return web.json_response({"achadas": await self.busca.capas(termo)})
        except Desligado:
            raise Recusa("O iTunes está desligado em Saúde. Ligue de novo ou envie uma foto.", 409) from None
        except Exception as erro:
            log.warning("procura de capa: %r", erro)
            raise Recusa("A busca na internet falhou. Tente de novo ou envie uma foto.", 502)

    async def trocar_capa(self, pedido):
        """musicas: ids. E capa_url (do iTunes) ou foto (base64). Um arquivo por música, com nome novo: apagar uma não tira a capa das outras,
        e as telas percebem a troca."""
        d = await pedido.json()
        ids = {int(i) for i in d["musicas"]}
        if not any(map(self.banco.musica, ids)):
            raise Recusa("Esta música não existe mais.", 404)
        if d.get("foto"):
            dados = base64.b64decode(d["foto"], validate=True)
            if not (tipo := tipo_da_imagem(dados)):
                raise Recusa("Este arquivo não é uma foto que eu conheça. Use JPG ou PNG.")
        else:
            try:
                dados, tipo = await self.busca.baixar_capa(d["capa_url"])
            except Exception as erro:
                log.warning("capa escolhida pelo dono: %r", erro)
                raise Recusa("Não consegui baixar esta capa. Tente de novo ou escolha outra.", 502)
        agora = time.time_ns() // 1_000_000
        novas = {i: (f"{i}-{agora}.{tipo}", m["capa"]) for i in ids if (m := self.banco.musica(i))}      # só agora: baixar demora
        for nova, _ in novas.values():
            self.busca.guardar_capa(nova, dados)
        mudaram = self.banco.trocar_capas(novas)
        for id_ in novas:
            self._avisar(id_) if id_ in mudaram else self._sumir("capas", novas[id_][0])
        if not mudaram:
            raise Recusa("Esta música não existe mais.", 404)

        def volta():
            voltaram = self.banco.trocar_capas({i: (novas[i][1], novas[i][0]) for i in mudaram})
            if not voltaram:
                raise Recusa("A capa mudou de novo depois disso.", 409)
            for i in voltaram:
                self._sumir("capas", novas[i][0])
                self._avisar(i)
        return web.json_response({"musicas": len(mudaram), "desfazer": self._pode_desfazer(volta, lambda: [self._sumir("capas", novas[i][1]) for i in mudaram])})

    async def comecou(self, pedido):
        """O dono apertou o botão junto com o play: o relógio anda mesmo que ninguém reconheça a música."""
        m = self._musica(pedido)
        if not self.escuta or not self.escuta.comecou(m["id"]):
            raise Recusa("Ninguém está ouvindo. Abra o app no celular.", 409)
        return web.json_response({})

    async def apagar_curiosidade(self, pedido):
        """Pelo texto, e não pela posição: a lista pode ter mudado em outro aparelho."""
        d = await pedido.json()
        m = self._musica(pedido)
        lista = self.banco.curiosidades(m["id"]) or []
        onde = next((i for i, c in enumerate(lista) if c["texto"] == d["texto"]), None)
        if onde is None:
            raise Recusa("Esta curiosidade já não está mais aqui.", 404)
        tirada = lista.pop(onde)
        self.banco.mudar_curiosidades(m["id"], lista)
        self._avisar(m["id"])

        def volta():
            agora = self.banco.curiosidades(m["id"])
            if agora is None:                     # o dono corrigiu o nome da música: a curiosidade era do nome antigo
                raise Recusa("A música mudou de nome depois disso.", 409)
            if tirada not in agora:
                agora.insert(onde, tirada)
                self.banco.mudar_curiosidades(m["id"], agora)
                self._avisar(m["id"])
        return web.json_response({"desfazer": self._pode_desfazer(volta)})

    # --- serviços ---
    def _servico(self, pedido, tambem=()):
        if (nome := pedido.match_info["nome"]) not in (*PODEM, *tambem):
            raise Recusa("Este serviço não existe.", 404)
        return nome

    async def ligar_servico(self, pedido):
        nome, d = self._servico(pedido), await pedido.json()
        self.chaves.mudar(nome, d["ligado"] is True)
        return web.json_response({})

    async def testar_servico(self, pedido):
        nome = self._servico(pedido, ("biblioteca",))
        if not self.chaves.ligado(nome):
            raise Recusa("Este serviço está desligado.", 409)
        respondeu, diz = await self.testar(nome)
        return web.json_response({"ok": respondeu, "diz": diz})

    # --- backup ---
    async def fazer_backup(self, _):
        try:
            return web.json_response({"nome": await self.copias.fazer()})
        except OSError as erro:
            raise Recusa(f"Não consegui fazer o backup: {erro.strerror or erro}.", 500) from None

    def _copia(self, pedido):
        if not self.copias or not (arquivo := self.copias.arquivo(pedido.match_info["nome"])):
            raise Recusa("Este backup não existe mais.", 404)
        return arquivo

    async def baixar_backup(self, pedido):
        """Só com a senha, embora seja leitura: dentro vão os documentos do projeto e a chave que assina o app."""
        if not self.senha.vale(pedido.cookies.get("painel")):
            raise Recusa("Entre com a senha para baixar.", 401)
        a = self._copia(pedido)
        return web.FileResponse(a, headers={"Content-Disposition": f'attachment; filename="{a.name}"', "Cache-Control": "no-store"})

    async def restaurar_backup(self, pedido):
        nome = self._copia(pedido).name
        if nome.endswith("-sons.zip"):
            raise Recusa("Os sons voltam sozinhos quando faltam.")
        try:
            await asyncio.to_thread(self.copias.conferir, nome)
        except Exception as erro:
            log.warning("backup %s não serve: %r", nome, erro)
            raise Recusa("Este backup está estragado ou é de uma versão mais nova. Nada foi mudado.") from None
        self.copias.pedido = nome
        asyncio.get_running_loop().call_later(0.5, self.reiniciar)      # dá tempo de a resposta sair
        return web.json_response({"nome": nome})

    def _sumir(self, pasta, nome):
        if nome:
            (self.dados / pasta / nome).unlink(missing_ok=True)

    def _do_dono(self, pedido):
        s = self._sem_nome(pedido)
        if s["situacao"] != "do_dono":
            raise Recusa("O servidor ainda está procurando o nome desta. Espere ele terminar.", 409)
        return s

    async def apagar_sem_nome(self, pedido):
        s = self._do_dono(pedido)
        foto = self.banco.apagar_sem_nome(s["id"])
        return web.json_response({"desfazer": self._pode_desfazer(lambda: self.banco.devolver(foto), lambda: self._sumir("sem_nome", s["trecho"]))})

    async def dar_nome(self, pedido):
        """Uma música da biblioteca (musica_id) ou um nome novo (titulo, artista e, se souber, disco, ano e capa_url)."""
        d = await pedido.json()
        s, nova = self._do_dono(pedido), None
        if d.get("musica_id") is not None:
            if self.banco.musica(id_ := int(d["musica_id"])) is None:
                raise Recusa("Esta música não existe mais.", 404)
        else:
            titulo, artista, resto = _texto(d, "titulo", True), _texto(d, "artista", True), dict(
                disco=_texto(d, "disco"), ano=_ano(d), capa_url=_texto(d, "capa_url", maximo=500))
            ja = self.banco._um("SELECT id FROM musica WHERE titulo = ? COLLATE NOCASE AND artista = ? COLLATE NOCASE", titulo, artista)
            id_ = ja["id"] if ja else (nova := self.banco.criar_musica(titulo, artista, "dono", **resto))
        if nova and isinstance(d.get("duracao"), (int, float)) and 10 < d["duracao"] < 7200:
            self.banco.completar(nova, duracao=float(d["duracao"]))
        foto = self.banco.fotografar_sem_nome(s["id"])
        inicio, ponto = self._ponto(id_, s), "certo"
        if inicio is None and (vizinho := self.banco.pedaco_vizinho(id_, s)):
            outro, distancia = vizinho
            inicio = outro["inicio"] - distancia
            if inicio < 0:          # este veio antes: ele é o começo, e o outro vai para o lugar certo
                foto[0][1].append(dict(outro))
                self.banco.mover_impressao(outro["id"], distancia)
                inicio = 0.0
        elif inicio is None:
            usada = self.banco._um("SELECT 1 FROM impressao WHERE musica_id = ?", id_)
            inicio, ponto = (None, "descartado") if usada else (0.0, "incerto")
        self.banco.dar_nome(s["id"], id_, inicio, "dono")
        buscando = self._procurar_o_que_falta(id_)
        t = asyncio.create_task(self._acertar_o_ponto(id_, s, buscando if ponto == "incerto" else None))
        self._tarefas.add(t)
        t.add_done_callback(self._tarefas.discard)

        def volta():
            t.cancel()
            if nova and self.busca:
                self.busca.desistir(nova)
            self.banco.tirar_nome(foto, nova)
        return web.json_response({"musica_id": id_, "ponto": ponto, "desfazer": self._pode_desfazer(volta, lambda: self._sumir("sem_nome", s["trecho"]))})

    async def _acertar_o_ponto(self, musica_id, s, buscando):
        """A letra pode chegar só depois do nome."""
        if buscando:
            await asyncio.wait([buscando])
            if (inicio := self._ponto(musica_id, s)) is not None:
                self.banco.mover_impressao(s["impressao_id"], inicio)

    def _ponto(self, musica_id, s):
        """O som guardado pode ter começado no meio da música. Com a letra dela, o que o Whisper entendeu diz em que ponto. None se não der."""
        m = self.banco.musica(musica_id)
        partes = [x for p in json.loads(s["transcricao"] or "[]") for x in p]
        if not m or m["letra"] != "ok" or not partes or s["impressao_id"] is None:
            return None
        return posicao_inicial(partes, [dict(v) for v in self.banco.versos(musica_id)])

    async def procurar(self, pedido):
        """Procura na internet (iTunes) pelo que o dono digitou."""
        termo = _texto(await pedido.json(), "termo", maximo=100)
        if not termo or not self.busca:
            return web.json_response({"achadas": []})
        try:
            return web.json_response({"achadas": await self.busca.sugestoes(termo)})
        except Desligado:
            raise Recusa("O iTunes está desligado em Saúde. Ligue de novo ou escreva o nome.", 409) from None
        except Exception as erro:
            log.warning("procura do dono: %r", erro)
            raise Recusa("A busca na internet falhou. Tente de novo ou escreva o nome.", 502)

    # --- letra ---
    def _confere_versao(self, m, d):
        if d.get("versao") != versao(self.banco, m["id"]):
            raise Recusa("Esta letra mudou enquanto você editava, talvez em outro aparelho. Copie o que escreveu e abra de novo.", 409)

    async def ler_letra(self, pedido):
        """Como fica a letra colada, sem salvar."""
        m, texto = self._musica(pedido), (await pedido.json())["texto"]
        versos, como = ler_colado(texto, self.banco.versos(m["id"]), m["duracao"])
        return web.json_response({"versos": versos, "como": como})

    async def salvar_letra(self, pedido):
        d = await pedido.json()
        m = self._musica(pedido)
        self._confere_versao(m, d)
        situacao, versos = d["situacao"], []
        for v in d["versos"]:
            if texto := _texto(v, "original", maximo=TEXTO_MAXIMO):
                versos.append({"original": texto, "inicio": _tempo(v.get("inicio")), "fim": _tempo(v.get("fim")),
                               "duvida": situacao == "rascunho" and bool(v.get("duvida"))})
        if len(versos) > VERSOS_MAXIMO:
            raise Recusa("Letra comprida demais.")
        if situacao == "instrumental":
            versos = []
        elif not versos:
            raise Recusa("A letra está vazia.")
        if situacao in ("ok", "rascunho"):
            versos = self._com_fim(versos, m["duracao"])
        foto = self.banco.fotografar_letra(m["id"])
        self.banco.salvar_letra(m["id"], situacao, versos, "dono")
        return self._letra_salva(m["id"], foto)

    def _com_fim(self, versos, duracao):
        inicios = [v["inicio"] for v in versos]
        if None in inicios:
            raise Recusa("Falta marcar o tempo de alguns versos.")
        if any(b < a for a, b in zip(inicios, inicios[1:])):
            raise Recusa("Há versos fora de ordem.")
        calculados = calcular_fins([(v["inicio"], v["original"]) for v in versos], duracao)
        for n, (v, c) in enumerate(zip(versos, calculados)):
            seguinte = next((i for i in inicios[n + 1:] if i > v["inicio"]), math.inf)
            v["fim"] = min(v["fim"], seguinte) if v["fim"] is not None and v["fim"] > v["inicio"] else c["fim"]
        return versos

    def _letra_salva(self, id_, foto):
        self._avisar(id_)
        feita = versao(self.banco, id_)

        def volta():
            if not self.banco.musica(id_) or versao(self.banco, id_) != feita:
                raise Recusa("A letra mudou de novo depois disso.", 409)
            self.banco.devolver_letra(id_, foto)
            self._avisar(id_)
        return web.json_response({"desfazer": self._pode_desfazer(volta)})

    # --- tradução ---
    async def traduzir_a_mao(self, pedido):
        d = await pedido.json()
        m = self._musica(pedido)
        self._confere_versao(m, d)
        antes = {v["numero"]: v for v in self.banco.versos(m["id"])}
        self.banco.traduzir_a_mao(m["id"], {int(n): _texto({"t": t}, "t", maximo=TEXTO_MAXIMO) or "" for n, t in d["traducoes"].items()})
        mudaram = [(m["id"], v["numero"], v["original"], a["traducao"], a["traducao_origem"], v["traducao"])
                   for v in self.banco.versos(m["id"]) for a in [antes[v["numero"]]] if v["traducao"] != a["traducao"]]
        self._avisar(m["id"])
        return web.json_response({"desfazer": self._pode_desfazer(lambda: self._destraduzir(mudaram))})

    def _destraduzir(self, mudaram):
        """mudaram: (música, verso, original, tradução de antes, origem de antes, a que foi posta). Só mexe no que ainda está como foi posto."""
        with self.banco.c:
            self.banco.c.executemany("UPDATE verso SET traducao = ?4, traducao_origem = ?5 WHERE musica_id = ?1 AND numero = ?2 AND original = ?3 AND traducao IS ?6", mudaram)
        for i in {x[0] for x in mudaram}:
            self._avisar(i)

    async def pedido_md(self, _):
        lote = f"{time.strftime('%Y-%m-%d')}-{next(self._lote):02d}"
        return web.Response(text=tradutor.pedido(self.banco, lote), content_type="text/markdown", charset="utf-8",
                            headers={"Content-Disposition": f'attachment; filename="pedido-{lote}.md"', "Cache-Control": "no-store"})

    async def receber_traducao(self, pedido):
        """Com "salvar" falso, só conta o que viria."""
        d = await pedido.json()
        tem, conta = tradutor.ler_resposta(self.banco, d["texto"])
        conta |= {"prontos": len(tem), "musicas": len({c.split("V")[0] for c in tem}), "desfazer": None}
        if tem and d.get("salvar"):
            ids = {int(c[1:].split("V")[0]) for c in tem}
            antes = {(i, v["numero"]): v for i in ids for v in self.banco.versos(i)}
            self.banco.salvar_traducoes(tem, "auto")
            for i in ids:
                self._avisar(i)
            mudaram = [(i, v["numero"], v["original"], a["traducao"], a["traducao_origem"], v["traducao"])
                       for i in ids for v in self.banco.versos(i) for a in [antes[i, v["numero"]]] if v["traducao"] != a["traducao"]]
            conta["desfazer"] = self._pode_desfazer(lambda: self._destraduzir(mudaram))
        return web.json_response(conta)

    def rotas(self):
        return [web.get(f"{API}/tudo", self.tudo), web.get(API + r"/musica/{id:\d+}", self.musica), web.get(API + r"/trecho/{id:\d+}", self.trecho),
                web.get(f"{API}/pedido", self.pedido_md), web.post(f"{API}/entrar", self.entrar), web.post(f"{API}/backup", self.fazer_backup),
                web.get(API + "/backup/{nome}", self.baixar_backup), web.post(API + "/backup/{nome}/restaurar", self.restaurar_backup), web.post(f"{API}/sair", self.sair),
                web.post(API + r"/desfazer/{n:\d+}", self.desfazer), web.post(API + r"/musica/{id:\d+}/nome", self.corrigir_nome),
                web.delete(API + r"/musica/{id:\d+}", self.apagar_musica), web.post(API + r"/musica/{id:\d+}/comecou", self.comecou),
                web.delete(API + r"/musica/{id:\d+}/curiosidade", self.apagar_curiosidade), web.post(API + r"/musica/{id:\d+}/ler", self.ler_letra),
                web.post(API + r"/musica/{id:\d+}/letra", self.salvar_letra), web.post(API + r"/musica/{id:\d+}/traducao", self.traduzir_a_mao),
                web.post(API + r"/sem_nome/{id:\d+}/nome", self.dar_nome), web.delete(API + r"/sem_nome/{id:\d+}", self.apagar_sem_nome),
                web.post(f"{API}/procurar", self.procurar), web.post(f"{API}/procurar_capa", self.procurar_capa), web.post(f"{API}/capa", self.trocar_capa),
                web.post(API + "/servico/{nome}", self.ligar_servico), web.post(API + "/servico/{nome}/testar", self.testar_servico), web.post(f"{API}/traducoes", self.receber_traducao)]
