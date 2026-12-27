"""Liga o servidor: python -m servidor [configuracao.toml]"""
import logging
import sys

from aiohttp import web

from . import config
from .banco import Banco
from .busca import Busca
from .canal import Canal
from .escuta import Escuta
from .ouvido import Microfone, Ouvido
from .servicos import Servicos
from .servicos.shazam import Shazam
from .web import criar


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("shazamio_core").setLevel(logging.WARNING)
    c = config.ler(sys.argv[1] if len(sys.argv) > 1 else None)
    dados = c["servidor"]["dados"]
    banco = Banco(dados / "meddle.db")
    servicos = Servicos([Shazam()], c["reconhecimento"]["ordem"])  # a biblioteca e a letra entram nas próximas etapas
    canal, ouvido = Canal(), Ouvido()
    busca = Busca(banco, canal, dados / "capas")
    microfone = Microfone(ouvido, c["microfone"]["nome"])
    escuta = Escuta(ouvido, servicos, banco, canal, c["microfone"]["volume_minimo"], lambda: microfone.ligado, busca)
    tarefas = [microfone.rodar, escuta.rodar] if c["microfone"]["ligado"] else []
    try:
        web.run_app(criar(banco, canal, servicos, dados / "capas", escuta=escuta, tarefas=tarefas, ao_fechar=[busca.fechar]), host=c["servidor"]["endereco"], port=c["servidor"]["porta"],
                    shutdown_timeout=3, access_log=None)
    finally:
        banco.fechar()


if __name__ == "__main__":
    main()
