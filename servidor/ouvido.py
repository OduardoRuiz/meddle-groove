"""O som que chega, de qualquer microfone. Fica só na memória, e só os últimos minutos (15 minutos são 29 MB)."""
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

    def __init__(self, segundos=900):
        self.maximo = int(segundos * TAXA)
        self.fonte = None      # de que microfone veio o som guardado
        self.zerar()

    def zerar(self):
        self._blocos, self._guardadas = deque(), 0
        self._zero = None      # hora em que a contagem começou
        self._total = 0
        self._atrasado_desde = None

    def _perdeu_som(self, atraso, chegou, contado):
        if not contado:
            return abs(atraso) > 1
        # as amostras vêm numeradas: atraso é a rede engasgada, e o som chega todo de uma vez. Só se nunca recuperar é que faltou som
        if atraso <= 1:
            self._atrasado_desde = None
            return False
        self._atrasado_desde = chegou if self._atrasado_desde is None else self._atrasado_desde
        return chegou - self._atrasado_desde > 5

    def receber(self, bloco, chegou, fonte="computador", contado=False):
        """contado: quem manda garante que este pedaço vem logo depois do anterior, mesmo que chegue atrasado."""
        if fonte != self.fonte:
            self.zerar()
            self.fonte = fonte
        bloco = (np.clip(bloco, -1, 1) * 32767).astype(np.int16)
        duracao = len(bloco) / TAXA
        if self._zero is not None and self._perdeu_som(chegou - self.agora - duracao, chegou, contado):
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
        x = np.concatenate(pedacos[::-1])[max(0, tenho - quero):] if pedacos else np.zeros(0, np.int16)
        return Som(x.astype(np.float32) / 32768, TAXA, (self.agora or 0) - len(x) / TAXA)

    def trecho(self, de, ate):
        """O som entre duas horas, em inteiros de 16 bits, e a hora em que ele começa de fato. (None, 0) se já não está na memória."""
        if self._zero is None:
            return None, 0.0
        n = self._total - self._guardadas     # número da primeira amostra guardada
        a, b = max(n, round((de - self._zero) * TAXA)), min(self._total, round((ate - self._zero) * TAXA))
        if a >= b:
            return None, 0.0
        pedacos = []
        for bloco in self._blocos:
            if n + len(bloco) > a and n < b:
                pedacos.append(bloco[max(0, a - n):b - n])
            n += len(bloco)
        return (np.concatenate(pedacos), self._zero + a / TAXA) if pedacos else (None, 0.0)


class Microfone:
    """Microfone deste computador. Se cair, tenta de novo sozinho."""

    def __init__(self, ouvido, nome="", calado=lambda: False):
        """calado: diz se outro microfone está valendo no lugar deste."""
        self.ouvido, self.nome, self.calado, self.ligado = ouvido, nome, calado, False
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
        try:
            fluxo.start()
        except Exception:
            fluxo.close()
            raise
        return fluxo

    def _recebe(self, bloco, hora):
        self._ultimo = time.monotonic()
        self.ligado = True
        if not self.calado():
            self.ouvido.receber(bloco, hora)

    async def rodar(self):
        avisado = False
        while True:
            fluxo = None
            try:
                self._ultimo = time.monotonic()        # o relógio de parede pode ser acertado pela internet no meio
                fluxo = self._abrir()
                while time.monotonic() - self._ultimo < 5:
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
                for soltar in (fluxo.abort, fluxo.close) if fluxo else ():
                    try:
                        soltar()
                    except Exception as erro:          # microfone arrancado: não pode impedir a próxima tentativa
                        log.debug("ao soltar o microfone: %r", erro)
            await asyncio.sleep(10)
