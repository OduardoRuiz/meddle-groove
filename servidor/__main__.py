"""Liga o servidor: python -m servidor [configuracao.toml]"""
import logging
import sys

from aiohttp import web

from . import config
from .aprendiz import Aprendiz
from .banco import Banco
from .busca import Busca
from .canal import Canal
from .escuta import Escuta
from .ouvido import Microfone, Ouvido
from .servicos import Servicos
from .servicos.biblioteca import Biblioteca, achar_programa
from .servicos.shazam import Shazam
from .web import criar


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("shazamio_core").setLevel(logging.WARNING)
    c = config.ler(sys.argv[1] if len(sys.argv) > 1 else None)
    dados = c["servidor"]["dados"]
    banco = Banco(dados / "meddle.db")
    programa = achar_programa(config.RAIZ / "ferramentas")
    biblioteca = programa and Biblioteca(programa, dados / "impressoes", banco, c["biblioteca"]["combinacoes"])
    aprendiz = biblioteca and Aprendiz(biblioteca, banco)
    if not biblioteca:
        logging.warning("sem a biblioteca: falta compilar o meddle_olaf (servidor/olaf/compilar.sh)")
    servicos = Servicos([s for s in (biblioteca, Shazam()) if s], c["reconhecimento"]["ordem"])  # a letra entra na próxima etapa
    canal, ouvido = Canal(), Ouvido()
    busca = Busca(banco, canal, dados / "capas")
    microfone = Microfone(ouvido, c["microfone"]["nome"])
    escuta = Escuta(ouvido, servicos, banco, canal, c["microfone"]["volume_minimo"], lambda: microfone.ligado, busca, aprendiz)
    tarefas = [microfone.rodar, escuta.rodar, *([aprendiz.rodar] if aprendiz else [])] if c["microfone"]["ligado"] else []
    try:
        web.run_app(criar(banco, canal, servicos, dados / "capas", escuta=escuta, tarefas=tarefas, ao_fechar=[busca.fechar]), host=c["servidor"]["endereco"], port=c["servidor"]["porta"],
                    shutdown_timeout=3, access_log=None)
    finally:
        banco.fechar()


if __name__ == "__main__":
    main()
