"""O som que chega, de qualquer microfone. Fica só na memória, e só os últimos segundos."""
import asyncio
import logging
import time
from collections import deque

import numpy as np

from .servicos import Som

log = logging.getLogger(__name__)
TAXA = 16000
BLOCO = TAXA // 10
MUDO = -120.0


def volume(x):
    """Em dB: 0 é o máximo, e quanto mais negativo, mais baixo."""
    return 10 * float(np.log10(np.mean(np.square(x, dtype=np.float64)) + 1e-12)) if len(x) else MUDO


def presenca(x, minimo):
    """Que parte do som, de 0 a 1, está acima do volume mínimo. Música fica perto de 1; porta e teclado, perto de 0."""
    blocos = x[:len(x) // BLOCO * BLOCO].reshape(-1, BLOCO)
    return float(np.mean(10 * np.log10(np.mean(np.square(blocos, dtype=np.float64), axis=1) + 1e-12) >= minimo))


def variacao(x):
    """Quanto o som muda de um instante para o outro, em dB. Ruído parado fica perto de 1,4; música, de 2,6 para cima."""
    quadros = x[:len(x) // BLOCO * BLOCO].reshape(-1, BLOCO) * np.hanning(BLOCO)
    energia, f = np.abs(np.fft.rfft(quadros, axis=1)) ** 2, np.fft.rfftfreq(BLOCO, 1 / TAXA)
    bordas = np.geomspace(150, 4000, 13)
    faixas = np.stack([energia[:, (f >= a) & (f < b)].mean(1) for a, b in zip(bordas, bordas[1:])], 1)
    return float(np.median((10 * np.log10(faixas + 1e-12)).std(0)))


class Ouvido:
    """Guarda os últimos segundos e sabe a que horas cada pedaço foi ouvido.

    A hora vem da contagem de amostras, porque os blocos chegam em soluços. Se a hora de chegada e a contagem se afastarem
    mais de 1 s (som perdido, computador suspenso), recomeça do zero em vez de juntar pedaços que não são vizinhos."""

    def __init__(self, segundos=40):
        self.maximo = int(segundos * TAXA)
        self.zerar()

    def zerar(self):
        self._blocos, self._guardadas = deque(), 0
        self._zero = None      # hora em que a contagem começou
        self._total = 0

    def receber(self, bloco, chegou):
        bloco = np.asarray(bloco, np.float32)
        duracao = len(bloco) / TAXA
        if self._zero is not None and abs(chegou - self.agora - duracao) > 1:
            log.info("falha no som: recomeçando")
            self.zerar()
        if self._zero is None:
            self._zero = chegou - duracao
        self._total += len(bloco)
        erro = chegou - self.agora
        self._zero += erro if erro < 0 else erro * 0.001  # quem chega mais cedo está mais perto da hora certa
        self._blocos.append(bloco)
        self._guardadas += len(bloco)
        while self._guardadas - len(self._blocos[0]) >= self.maximo:
            self._guardadas -= len(self._blocos.popleft())

    @property
    def agora(self):
        """Hora em que o último pedaço foi ouvido, ou None."""
        return None if self._zero is None else self._zero + self._total / TAXA

    def ultimos(self, segundos):
        quero, tenho, pedacos = min(round(segundos * TAXA), self.maximo), 0, []
        for bloco in reversed(self._blocos):
            if tenho >= quero:
                break
            pedacos.append(bloco)
            tenho += len(bloco)
        x = np.concatenate(pedacos[::-1])[max(0, tenho - quero):] if pedacos else np.zeros(0, np.float32)
        return Som(x, TAXA, (self.agora or 0) - len(x) / TAXA)


class Microfone:
    """Microfone deste computador. Se cair, tenta de novo sozinho."""

    def __init__(self, ouvido, nome=""):
        self.ouvido, self.nome, self.ligado = ouvido, nome, False
        self._ultimo = 0.0

    def _abrir(self):
        import sounddevice
        ciclo = asyncio.get_running_loop()

        def chegou(dados, _quantos, _tempo, _aviso):  # roda em outra linha de execução
            bloco, hora = dados[:, 0].copy(), time.time()
            try:
                ciclo.call_soon_threadsafe(self._recebe, bloco, hora)
            except RuntimeError:
                pass  # o servidor está desligando

        fluxo = sounddevice.InputStream(samplerate=TAXA, blocksize=BLOCO, channels=1, dtype="float32", device=self.nome or None, callback=chegou)
        fluxo.start()
        return fluxo

    def _recebe(self, bloco, hora):
        self._ultimo = time.time()
        self.ligado = True
        self.ouvido.receber(bloco, hora)

    async def rodar(self):
        avisado = False
        while True:
            fluxo = None
            try:
                self._ultimo = time.time()
                fluxo = self._abrir()
                while time.time() - self._ultimo < 5:
                    await asyncio.sleep(1)
                    avisado = avisado and not self.ligado
                raise OSError("o microfone parou de mandar som")
            except asyncio.CancelledError:
                raise
            except Exception as erro:
                if not avisado:
                    log.warning("microfone: %s. Tentando de novo a cada 10 s", erro)
                    avisado = True
            finally:
                self.ligado = False
                if fluxo:
                    fluxo.abort()
                    fluxo.close()
            await asyncio.sleep(10)
