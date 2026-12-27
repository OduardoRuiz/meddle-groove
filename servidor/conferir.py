"""Compara o que o Whisper entendeu com uma letra: é a mesma música? Em que ponto dela o som começou?"""
import difflib
import statistics

from .letras import simples

FIEL, COINCIDEM = 40, 8      # calibrado em 26/12/2026: 14 de 24 trechos certos passam, e nenhum de 480 pares errados
PERTO = 1.5                  # segundos entre pistas que concordam sobre a posição


def sem_repetir(partes):
    """Em trecho difícil, o Whisper repete a mesma frase muitas vezes. Fica só a primeira de cada sequência."""
    return [p for n, p in enumerate(partes) if n == 0 or simples(p[2]) != simples(partes[n - 1][2])]


def fidelidade(texto, letra):
    """(palavras que coincidem em sequência, % do texto que elas são)."""
    a, b = simples(texto).split(), simples(letra).split()
    ok = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks() if m.size >= 2)
    return ok, round(100 * ok / len(a)) if a else 0


def confere(pedacos, letra):
    """pedacos: um texto para cada pedaço transcrito. Basta um deles bater."""
    return any(ok >= COINCIDEM and por_cento >= FIEL for ok, por_cento in (fidelidade(p, letra) for p in pedacos))


def _palavras(partes):
    """(palavra, hora, número da parte), espalhando as palavras de cada parte pelo tempo dela."""
    saida = []
    for n, (inicio, fim, texto) in enumerate(partes):
        ditas = simples(texto).split()
        saida += [(p, inicio + (fim - inicio) * k / len(ditas), n) for k, p in enumerate(ditas)]
    return saida


def posicao_inicial(partes, versos):
    """Ponto da música em que o som começou, ou None se não der para ter certeza.
    Cada 3 palavras seguidas votam em todos os lugares da letra em que aparecem; refrão repetido se espalha, e o lugar certo junta votos."""
    a, b = _palavras(partes), _palavras([(v["inicio"], v["fim"], v["original"]) for v in versos])
    onde = {}
    for j in range(len(b) - 2):
        onde.setdefault(tuple(p[0] for p in b[j:j + 3]), []).append(j)
    votos = [(b[j][1] - a[i][1], i, b[j][2]) for i in range(len(a) - 2) for j in onde.get(tuple(p[0] for p in a[i:i + 3]), [])]

    def quantos(centro, menos=None):
        return len({i for d, i, _ in votos if abs(d - centro) <= PERTO and (menos is None or abs(d - menos) > 2 * PERTO)})
    if not votos:
        return None
    melhor = max((v[0] for v in votos), key=quantos)
    juntos = [v for v in votos if abs(v[0] - melhor) <= PERTO]
    rival = max((quantos(v[0], melhor) for v in votos), default=0)
    if len({verso for _, _, verso in juntos}) < 3 or quantos(melhor) < 1.3 * rival:
        return None
    return statistics.median(d for d, _, _ in juntos)
