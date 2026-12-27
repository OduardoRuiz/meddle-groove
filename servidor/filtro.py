"""Separa música de conversa e de barulho parado, só para decidir o que GUARDAR. Na dúvida, é música: o dono liga o
aparelho para ouvir música, e um engano ele apaga no painel."""
import numpy as np

from .ouvido import TAXA, variacao

JANELA = 30
PAUSAS = 0.30        # conversa para o tempo todo: parte do som bem mais baixa que a voz
NOTAS = 0.15         # e não segura notas. Os dois juntos separaram 16 falas simuladas de 60 músicas, sem erro
PARADO = 1.8         # o mesmo corte da escuta: ventilador


def medir(x):
    """(pausas, notas). pausas: parte do som 9 dB abaixo do forte. notas: quanto o espectro se mantém por 0,25 s."""
    passo, n = TAXA // 20, 2048
    v = 10 * np.log10((x[:len(x) // passo * passo].reshape(-1, passo) ** 2).mean(1) + 1e-12)
    forte = v > np.percentile(v, 90) - 9
    e = np.stack([x[i:i + n] for i in range(0, len(x) - n, passo)]) * np.hanning(n)
    e = np.log(np.abs(np.fft.rfft(e, axis=1))[:, 13:384] + 1e-4)
    e -= np.apply_along_axis(lambda y: np.convolve(y, np.ones(15) / 15, "same"), 1, e)   # tira o contorno, ficam as notas
    e -= e.mean(1, keepdims=True)
    e /= e.std(1, keepdims=True) + 1e-9
    igual = (e[:-5] * e[5:]).mean(1)
    vale = forte[:len(igual)] & forte[5:5 + len(igual)]
    return float(1 - forte.mean()), float(igual[vale].mean()) if vale.any() else 0.0


def parece_musica(amostras):
    """amostras: inteiros de 16 bits. Só diz não quando a maior parte é claramente outra coisa."""
    x = amostras.astype(np.float32) / 32768
    n, fora = JANELA * TAXA, []
    for i in range(0, max(1, len(x) - n + 1), n):
        parte = x[i:i + n]
        pausas, notas = medir(parte)
        fora.append((pausas >= PAUSAS and notas <= NOTAS) or variacao(parte) < PARADO)
    return sum(fora) <= len(fora) / 2
