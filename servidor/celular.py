"""O som que chega pela rede, de quem estiver ouvindo no lugar deste computador: hoje o celular, um dia o ESP32.

Um POST /som que não termina: som cru, 16 bits, 1 canal, 16 kHz.
  sessao: muda cada vez que o app abre.
  inicio: número da primeira amostra deste envio, contado desde que o app abriu.
Quem reconecta manda de novo os últimos segundos. Pela contagem, o que já tinha chegado é ignorado e nada se perde."""
import asyncio
import logging
import time

import numpy as np
from aiohttp import web

from .ouvido import BLOCO

log = logging.getLogger(__name__)
CABECALHO = "X-Meddle-Groove"   # um site aberto no navegador não consegue mandar este cabeçalho para cá
VOLTA = 20     # segundos sem som para dizer que ele sumiu. Antes disso é a rede engasgada: a música continua na tela
MORTO = 40     # segundos sem som para desistir da ligação. O app desiste antes e abre outra


class Celular:
    def __init__(self, ouvido, no_fone=lambda ip: False):
        """no_fone: se o aparelho com esse endereço está com a tela em modo fone. Aí o som dele é jogado fora: o dono está no fone, e a sala é só conversa."""
        self.ouvido, self.no_fone, self.pausado = ouvido, no_fone, False
        self._ultimo = float("-inf")
        self._sessao, self._esperada = None, 0    # número da próxima amostra
        self._ligacao = None

    @property
    def manda(self):
        """Enquanto for verdade, o microfone do computador fica de fora."""
        return not self.pausado and time.monotonic() - self._ultimo < VOLTA

    def _comecar(self, sessao, inicio):
        """Devolve quantas amostras pular, por já terem chegado."""
        if sessao == self._sessao and inicio <= self._esperada:
            return self._esperada - inicio
        if self.ouvido.fonte == "celular":
            self.ouvido.zerar()                   # app reaberto ou pedaço perdido: não juntar sons que não são vizinhos
        self._sessao, self._esperada = sessao, inicio
        return 0

    def _chegou(self, dados, ip=None):
        self._ultimo = time.monotonic()
        antes, self.pausado = self.pausado, self.no_fone(ip)
        if antes != self.pausado:
            log.info("microfone do celular em pausa: ele está no modo fone" if self.pausado else "microfone do celular de volta")
        if self.pausado:                          # o que já foi ouvido fica na memória, para a escuta terminar de aprender
            self._esperada += len(dados) // 2
            return
        if antes:
            self.ouvido.zerar()                   # não juntar o som de antes da pausa com o de agora
        x, hora = np.frombuffer(dados, "<i2").astype(np.float32) / 32768, time.time()
        self._esperada += len(x)
        for i in range(0, len(x), BLOCO):
            self.ouvido.receber(x[i:i + BLOCO], hora, "celular", contado=True)

    async def receber(self, pedido):
        if CABECALHO not in pedido.headers:
            raise web.HTTPForbidden()
        try:
            sessao, inicio = pedido.query["sessao"], int(pedido.query["inicio"])
        except (KeyError, ValueError):
            raise web.HTTPBadRequest() from None
        if inicio < 0:
            raise web.HTTPBadRequest()
        if pedido.transport is None:              # desistiu antes de ser atendido: não derruba quem está mandando
            raise web.HTTPBadRequest()
        await self.fechar()                       # vale a ligação mais nova: a velha pode ter ficado presa
        self._ligacao = minha = pedido.transport
        pular, resto = self._comecar(sessao, inicio) * 2, b""
        log.info("celular ligado")
        try:
            while self._ligacao is minha:
                dados = await asyncio.wait_for(pedido.content.readany(), MORTO)
                if not dados or self._ligacao is not minha:
                    break
                fora = min(pular, len(dados))
                pular -= fora
                resto += dados[fora:]
                inteiro = len(resto) // 2 * 2     # o pedaço pode chegar cortado no meio de uma amostra
                if inteiro:
                    self._chegou(resto[:inteiro], pedido.remote)
                    resto = resto[inteiro:]
        except (asyncio.TimeoutError, ConnectionError, web.HTTPException, OSError):
            pass
        finally:
            if self._ligacao is minha:
                self._ligacao = None
                log.info("celular desligado")
        return web.Response(headers={"Connection": "close"})

    async def fechar(self):
        ligacao, self._ligacao = self._ligacao, None
        if ligacao:
            ligacao.close()
