"""Aprende o som das músicas que tocaram, em segundo plano, uma de cada vez. Só o pedaço que ainda falta."""
import asyncio
import logging
from dataclasses import dataclass, field

from .ouvido import TAXA

log = logging.getLogger(__name__)
MINIMO = 15      # pedaço menor que isso não vale uma impressão
EMENDA = 12      # sobra de cada lado, para uma consulta que caia bem na emenda


@dataclass
class Trecho:
    """Um pedaço contínuo de uma música, já ouvido."""
    musica_id: int
    amostras: object       # inteiros de 16 bits
    posicao: float         # ponto da música na primeira amostra
    velocidade: float      # segundos da música por segundo de som
    refazer: bool = False  # o que já se sabia dela não serviu para reconhecer: este som entra no lugar
    vale: bool = True      # falso: o dono disse que não era esta música
    feitas: list = field(default_factory=list)     # as impressões que saíram deste trecho


class Aprendiz:
    def __init__(self, biblioteca, banco):
        self.biblioteca, self.banco = biblioteca, banco
        self.fila = asyncio.Queue()
        if n := banco.descartar_inacabadas():
            log.info("%d impressões pela metade descartadas", n)

    def aprender(self, trecho):
        self.fila.put_nowait(trecho)

    async def rodar(self):
        while True:
            trecho = await self.fila.get()
            try:
                await self._aprender(trecho)
            except Exception as erro:
                log.warning("não aprendi a música %s: %r", trecho.musica_id, erro)
            finally:
                trecho.amostras = None      # são até 19 MB, e a escuta ainda guarda o trecho
                self.fila.task_done()

    async def _aprender(self, t):
        if not t.vale or self.banco.musica(t.musica_id) is None:
            return
        fim = t.posicao + len(t.amostras) / TAXA * t.velocidade
        for a, b in [(t.posicao, fim)] if t.refazer else self.banco.falta_aprender(t.musica_id, t.posicao, fim):
            if b - a < MINIMO:
                continue
            a, b = max(t.posicao, a - EMENDA), min(fim, b + EMENDA)
            n, m = (round((p - t.posicao) / t.velocidade * TAXA) for p in (a, b))
            som = t.amostras[n:m]
            id_ = self.banco.criar_impressao(len(som) / TAXA, t.musica_id, t.posicao + n / TAXA * t.velocidade, t.velocidade, pronta=False)
            t.feitas.append(id_)               # já: se for recusada durante a gravação, a linha sai com a música
            try:
                await self.biblioteca.guardar(id_, som)
            except BaseException:
                self.banco.descartar_impressao(id_)
                raise
            if not t.vale or self.banco.musica(t.musica_id) is None:      # recusada ou apagada enquanto o som era gravado
                self.banco.descartar_impressao(id_)
                return
            self.banco.impressao_pronta(id_)
            if t.refazer and (n := self.banco.trocar_impressoes(t.musica_id, id_, a, b)):
                log.info("%d impressões antigas de %s não serviam e saíram", n, self.banco.musica(t.musica_id)["titulo"])
            log.info("aprendi: %s, de %.0f a %.0f s", self.banco.musica(t.musica_id)["titulo"], a, b)
