"""Liga o servidor: python -m servidor [configuracao.toml]"""
import logging
import sys

from aiohttp import web

from . import config
from .banco import Banco
from .canal import Canal
from .servicos import Servicos
from .web import criar


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    c = config.ler(sys.argv[1] if len(sys.argv) > 1 else None)
    dados = c["servidor"]["dados"]
    banco = Banco(dados / "meddle.db")
    servicos = Servicos([], c["reconhecimento"]["ordem"])  # os reconhecedores entram na próxima etapa
    try:
        web.run_app(criar(banco, Canal(), servicos, dados / "capas"), host=c["servidor"]["endereco"], port=c["servidor"]["porta"],
                    shutdown_timeout=3, access_log=None)
    finally:
        banco.fechar()


if __name__ == "__main__":
    main()
