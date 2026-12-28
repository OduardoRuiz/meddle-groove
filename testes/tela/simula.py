"""Mostra as telas sem música tocando: python testes/tela/simula.py [banco] e abra http://127.0.0.1:8771
O caminho é o de verdade (Canal e página). O banco é uma cópia na memória. Muda-se de cena por /cena?..., por exemplo:
  /cena?musica=12&em=30      música do banco, no segundo 30        &trad=1 ou metade   inventa tradução   &curios=3   &capa=0   &duracao=0
  /cena?musica=12&letra=rascunho|sem_tempo|nenhuma                  /cena?estado=espera|ouvindo|procurando|desconhecida   &mic=0
  /cena?mover=1&em=80        só muda o ponto da música          &onde=fone         a cena vai para o modo fone"""
import asyncio
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from aiohttp import web

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from servidor.aparelho import medir  # noqa: E402
from servidor.banco import Banco  # noqa: E402
from servidor.busca import Busca  # noqa: E402
from servidor.canal import Canal  # noqa: E402
from servidor.chaves import Chaves  # noqa: E402
from servidor.fila import TRADUCAO, Fila  # noqa: E402
from servidor.fone import Fone  # noqa: E402
from servidor.madrugada import Madrugada  # noqa: E402
from servidor.painel import Painel  # noqa: E402
from servidor.web import criar  # noqa: E402


class SemServicos:
    """/cena?saude=mal estraga um pouco de tudo; saude=bem conserta."""
    mal = False

    def saude(self):
        def s(nome, ordem, estado="ok"):
            return {"nome": nome, "ordem": ordem, "estado": estado, "desde": time.time() - 4000, "motivo": ""}
        return [s("biblioteca", 1), s("shazam", 2, "pausa" if self.mal else "ok"), s("letra", 3, "nao_instalado" if self.mal else "ok")]

    async def fechar(self):
        pass


class EscutaFalsa:
    """Só para os botões da tela do celular: quem toca some, como no servidor de verdade."""
    volume_minimo, ouvido = -45, type("O", (), {"fonte": "celular"})

    def __init__(self, canal):
        self.canal = canal

    def volume(self):
        return -30

    def ouvir_de_novo(self):
        self.canal.mudar_estado("procurando", True)
        return True

    def nao_e(self, id_):
        return bool(self.canal.musica) and self.canal.musica["id"] == str(id_) and self.ouvir_de_novo()


class TvFalsa:
    """/cena?tv=pergunta|sem_tv|recusou|falhou|aberta escolhe o que a TV responde. Nada chega à TV de verdade."""
    vai, perguntou = "aberta", False

    async def abrir(self):
        await asyncio.sleep(1 if not self.perguntou else 4)
        self.perguntou = self.vai == "pergunta" and not self.perguntou
        return "pergunta" if self.perguntou else "aberta" if self.vai == "pergunta" else self.vai

    async def fechar(self):
        pass


async def teste_falso(nome):
    """Nada sai para a internet."""
    await asyncio.sleep(0.6)
    return (False, "Não respondeu") if SemServicos.mal and nome == "lrclib" else (True, "Respondeu")


def main():
    origem = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / "dados" / "meddle.db"
    pasta = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    copia = Path(pasta.name) / "meddle.db"
    de, para = sqlite3.connect(f"{origem.as_uri()}?mode=ro", uri=True), sqlite3.connect(copia)
    de.backup(para)
    de.close()
    para.close()
    for sub in ("capas", "sem_nome"):        # cópia: no painel dá para apagar de verdade
        if (origem.parent / sub).is_dir():
            shutil.copytree(origem.parent / sub, Path(pasta.name) / sub)
    banco, canal = Banco(copia), Canal()
    canal.mudar_estado("ouvindo", True)
    sala = canal

    async def cena(pedido):
        q = pedido.query
        canal = fone.canal if q.get("onde") == "fone" else sala
        em = float(q.get("em", 0))
        if "tv" in q:
            TvFalsa.vai = q["tv"]
        elif "saude" in q:
            SemServicos.mal = q["saude"] == "mal"
            fila._visto = fila._cota_em = time.time() + (-9999 if servicos.mal else 3600)
            busca._estado["lrclib"].update(estado="falha" if servicos.mal else "ok", desde=time.time() - 90000)
        elif "estado" in q:
            canal.mudar_estado(q["estado"], q.get("mic") != "0")
        elif "mover" in q:
            canal.mover(em, time.time())
        else:
            m = banco.mensagem_musica(int(q["musica"]))
            versos = m["letra"]["versos"] if m["letra"] else []
            if q.get("letra") == "nenhuma":
                m["letra"] = None
            elif "letra" in q and versos:
                m["letra"]["situacao"] = q["letra"]
                if q["letra"] == "sem_tempo":
                    for v in versos:
                        v["inicio"] = v["fim"] = None
            for i, v in enumerate(versos):
                if q.get("trad") == "1" or q.get("trad") == "metade" and i % 2:
                    v["traducao"] = "Tradução inventada: " + v["original"].lower()
            if "curios" in q:            # sem isto, as do banco
                m["curiosidades"] = [{"texto": f"Curiosidade inventada número {i + 1}. " + "Um texto comprido para ver como a tela quebra as linhas. " * (i + 2),
                                      "fonte": f"Fonte {i + 1}", "link": None} for i in range(int(q["curios"]))]
            if q.get("capa") == "0":
                m["capa"] = None
            if q.get("duracao") == "0":
                m["duracao"] = None
            if canal.musica and canal.musica["id"] == m["id"] and "corrige" in q:
                canal.atualizar_musica(m)
            else:
                canal.tocar(m, em, time.time())
        return web.Response(text="ok")

    chaves = Chaves(Path(pasta.name) / "servicos-desligados.json")
    servicos, busca, fila = SemServicos(), Busca(banco, canal, Path(pasta.name) / "capas", chaves=chaves), Fila(banco, canal, pasta.name, chaves=chaves, madrugada=Madrugada(Path(pasta.name) / "madrugada.json", 2, 6, {TRADUCAO: 200}, 30))
    fila.madrugada._feito = {"dia": "2026-12-27", "saiu": {TRADUCAO: 142}}
    fila._cota = {"semana": {"resta": .83, "volta": time.time() + 6 * 86400}, "cinco_horas": {"resta": .18, "volta": time.time() + 4000}}
    fone = Fone(banco, canal, busca, fila)
    fone.olhar = lambda: None                # aqui quem manda é a /cena
    app = criar(banco, canal, servicos, Path(pasta.name) / "capas", escuta=EscutaFalsa(canal), painel=Painel(banco, canal, pasta.name, busca=busca, chaves=chaves, testar=teste_falso), fila=fila, fone=fone, busca=busca, tv=TvFalsa(),
                aparelho=lambda: medir(pasta.name) | ({"temperatura": 86} if servicos.mal else {}))
    app.router.add_get("/cena", cena)
    web.run_app(app, host="127.0.0.1", port=8771, print=None)


if __name__ == "__main__":
    main()
