"""Mostra as telas sem música tocando: python testes/tela/simula.py [banco] e abra http://127.0.0.1:8771
O caminho é o de verdade (Canal e página). O banco é uma cópia na memória. Muda-se de cena por /cena?..., por exemplo:
  /cena?musica=12&em=30      música do banco, no segundo 30        &trad=1 ou metade   inventa tradução   &curios=3   &capa=0
  /cena?musica=12&letra=rascunho|sem_tempo|nenhuma                  /cena?estado=espera|ouvindo|procurando|desconhecida   &mic=0
  /cena?mover=1&em=80        só muda o ponto da música"""
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from aiohttp import web

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
from servidor.banco import Banco  # noqa: E402
from servidor.busca import Busca  # noqa: E402
from servidor.canal import Canal  # noqa: E402
from servidor.painel import Painel  # noqa: E402
from servidor.web import criar  # noqa: E402


class SemServicos:
    def saude(self):
        return []

    async def fechar(self):
        pass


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

    async def cena(pedido):
        q = pedido.query
        em = float(q.get("em", 0))
        if "estado" in q:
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
            if canal.musica and canal.musica["id"] == m["id"] and "corrige" in q:
                canal.atualizar_musica(m)
            else:
                canal.tocar(m, em, time.time())
        return web.Response(text="ok")

    app = criar(banco, canal, SemServicos(), Path(pasta.name) / "capas",
                painel=Painel(banco, canal, pasta.name, busca=Busca(banco, canal, Path(pasta.name) / "capas")))
    app.router.add_get("/cena", cena)
    web.run_app(app, host="127.0.0.1", port=8771, print=None)


if __name__ == "__main__":
    main()
