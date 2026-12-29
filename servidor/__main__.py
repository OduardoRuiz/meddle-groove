"""Liga o servidor: python -m servidor [configuracao.toml]"""
import logging
import sys

from aiohttp import web

from . import config
from .aparelho import medir
from .aprendiz import Aprendiz
from .banco import Banco
from .busca import Busca
from .canal import Canal
from .celular import Celular
from .chaves import Chaves, testar
from .copias import Copias
from .descobridor import Descobridor, Pesquisa, Transcritor
from .escuta import Escuta
from . import no_pc, ordem
from .fila import TRADUCAO, Fila
from .fone import Fone
from .madrugada import Madrugada
from .ouvido import Microfone, Ouvido
from .painel import Painel
from .servicos import Servicos
from .servicos.biblioteca import Biblioteca, achar_programa
from .servicos.shazam import Shazam
from .tv import Tv
from .web import criar


def _parar():
    raise web.GracefulExit()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("shazamio_core").setLevel(logging.WARNING)
    c = config.ler(sys.argv[1] if len(sys.argv) > 1 else None)
    copias = Copias(c["servidor"]["dados"], config.RAIZ, c["backup"]["outra_pasta"])
    ligar(c, copias)
    while copias.pedido:          # o dono mandou restaurar um backup: troca os arquivos com tudo fechado e liga de novo
        copias.aplicar()
        ligar(c, copias)


def ligar(c, copias):
    """Fica aqui até o servidor parar."""
    dados = c["servidor"]["dados"]
    banco = Banco(dados / "meddle.db")
    programa = achar_programa(config.RAIZ / "ferramentas")
    biblioteca = programa and Biblioteca(programa, dados / "impressoes", banco, c["biblioteca"]["combinacoes"])
    copias.biblioteca = biblioteca
    aprendiz = biblioteca and Aprendiz(biblioteca, banco)
    if not biblioteca:
        logging.warning("sem a biblioteca: falta compilar o meddle_olaf (servidor/olaf/compilar.sh)")
    chaves = Chaves(dados / "servicos-desligados.json")
    shazam = Shazam()
    servicos = Servicos([s for s in (biblioteca, shazam) if s], c["reconhecimento"]["ordem"], chaves=chaves)
    canal, ouvido = Canal(), Ouvido()
    busca = Busca(banco, canal, dados / "capas", chaves=chaves)
    n = c["madrugada"]
    madrugada = Madrugada(dados / "madrugada.json", n["hora"], n["ate"], {TRADUCAO: n["traducoes"]}, n["cota_minima"]) if n["ligada"] else None
    fila = Fila(banco, canal, dados, chaves=chaves, madrugada=madrugada, busca=busca)
    if "letra" not in c["reconhecimento"]["ordem"]:
        quem = None, None
    elif c["letra"]["no_pc"]:
        quem = no_pc.Transcritor(fila), no_pc.Pesquisa(fila)
    else:
        quem = Transcritor.achar(c["letra"]), Pesquisa.achar(c["letra"])
    descobridor = biblioteca and Descobridor(banco, biblioteca, servicos, busca, dados / "sem_nome", *quem, chaves=chaves, ordem=ordem.ler(dados / "playlist.json"))
    fone = Fone(banco, canal, busca, fila, procurar=shazam.procurar, pode=lambda: any(s["nome"] == "shazam" and s["estado"] == "ok" for s in servicos.saude()))
    celular = Celular(ouvido, no_fone=fone.tem)
    microfone = Microfone(ouvido, c["microfone"]["nome"], calado=lambda: celular.manda or celular.pausado)
    escuta = Escuta(ouvido, servicos, banco, canal, c["microfone"]["volume_minimo"], lambda: celular.manda or microfone.ligado, busca, aprendiz, descobridor, c["celular"]["volume_minimo"])
    tarefas = [escuta.rodar, copias.rodar, *([microfone.rodar] if c["microfone"]["ligado"] else []), *([aprendiz.rodar, descobridor.rodar] if biblioteca else [])]
    try:
        web.run_app(criar(banco, canal, servicos, dados / "capas", escuta=escuta, tarefas=tarefas, descobridor=descobridor, celular=celular,
                          painel=Painel(banco, canal, dados, escuta, busca, copias=copias, reiniciar=_parar, chaves=chaves,
                                                                 testar=lambda nome: testar(nome, servicos, busca, descobridor, fila)), copias=copias, fila=fila, fone=fone, busca=busca, aparelho=lambda: medir(dados), tv=Tv(dados / "tv.json", c["servidor"]["porta"]),
                          ao_fechar=[escuta.fechar, *([descobridor.fechar] if descobridor else []), busca.fechar]), host=c["servidor"]["endereco"], port=c["servidor"]["porta"],
                    shutdown_timeout=3, access_log=None)
    finally:
        banco.fechar()


if __name__ == "__main__":
    main()
