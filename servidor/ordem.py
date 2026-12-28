"""Nomes pela ordem da playlist: quando o dono toca a playlist de aprender, a música sem nome está entre duas que já se conhecem.

Só diz o nome com certeza se a conta inteira fechar: conhecida antes, conhecida depois, nenhuma faixa sobrando no meio e todas as durações batendo.
Se só um dos lados for conhecido, é palpite, e quem decide é o dono. A ordem vem de dados/playlist.json (utilidades/playlists.py ordem)."""
import json
import re
import unicodedata
from typing import NamedTuple

from .letras import sem_remaster

FOLGA = 6            # segundos entre o fim previsto de uma faixa e o começo da outra
DURACAO = -8, 5      # quanto o som guardado pode ter a menos (começo e fim baixinhos são cortados) ou a mais que a faixa
CURTA = 66           # faixa menor que isto não é guardada como sem nome: pode faltar no histórico
MAIOR_FILA = 30      # faixas sem nome seguidas


class Toque(NamedTuple):
    inicio: float
    tocou: float
    chave: tuple | None        # (título, artista) de uma conhecida
    sem_nome: int | None = None


class Achado(NamedTuple):
    faixa: int                 # posição na playlist
    ponto: float | None        # em que segundo da faixa o som começa; None: no começo, ou perto dele


def chave(titulo, artista):
    def limpo(t):
        t = unicodedata.normalize("NFKD", (t or "").casefold())
        return re.sub(r"[^\w]", "", "".join(c for c in t if not unicodedata.combining(c)))
    return limpo(sem_remaster(titulo)) or limpo(titulo), limpo(artista)


def chave_solta(titulo, artista):
    """Como chave(), também sem o convidado no título."""
    return chave(re.sub(r"\s*[(\[](?:feat|ft|with|com)\b[^)\]]*[)\]]", "", titulo, flags=re.I) or titulo, artista)


def mesma(a, b):
    """Duas chaves soltas são da mesma música? O artista de uma pode ter a mais a segunda banda."""
    return a[0] == b[0] and (a[1] == b[1] or bool(a[1] and b[1]) and (a[1].startswith(b[1]) or b[1].startswith(a[1])))


def dura_isso(tocou, segundos):
    return DURACAO[0] <= tocou - segundos <= DURACAO[1]


def ler(arquivo):
    try:
        return [f | {"chave": chave(f["titulo"], f["artista"])} for f in json.loads(arquivo.read_text("utf8"))]
    except FileNotFoundError:
        return []


def _andar(ordem, i, conhecida, toques, seguinte=None):
    """Da conhecida da posição i em diante. {sem nome: Achado}, ou None se algo não encaixar.
    seguinte: (posição, começo) da próxima conhecida. Sem ela, vai até onde encaixar."""
    achados, k, comeco = {}, i, conhecida.inicio

    def proxima(inicio, serve):
        """A faixa depois da k que começa nesta hora. As curtas podem ter tocado sem deixar rastro."""
        fim, n, folga = comeco + ordem[k]["segundos"], k + 1, FOLGA
        while n < len(ordem):
            if abs(inicio - fim) <= folga and serve(n):
                return n
            if ordem[n]["segundos"] >= CURTA:
                return None
            fim, n, folga = fim + ordem[n]["segundos"], n + 1, folga + FOLGA
        return None

    for t in toques:
        dentro, fim = t.inicio - comeco, comeco + ordem[k]["segundos"]
        if t.sem_nome in achados:      # o mesmo som em dois lugares: não dá para saber de qual ele é
            return None
        if dentro > 0 and t.inicio + t.tocou <= fim + FOLGA:      # o resto de uma que só se conhecia em parte
            # a conhecida ainda era ouvida quando este som começou, e ele vai até o fim dela. Senão, pode ser outra no lugar
            if k != i or conhecida.tocou < dentro + FOLGA or t.inicio + t.tocou < fim - 2 * FOLGA:
                return None if seguinte else achados
            achados[t.sem_nome] = Achado(k, dentro)
            continue
        n = proxima(t.inicio, lambda n: dura_isso(t.tocou, ordem[n]["segundos"]))
        if n is None:
            return None if seguinte else achados
        k, comeco = n, t.inicio
        achados[t.sem_nome] = Achado(k, None)
    if seguinte and proxima(seguinte[1], lambda n: n == seguinte[0]) is None:
        return None
    return achados


def _para_tras(ordem, j, comeco, toques):
    achados = {}
    for t in reversed(toques):
        j -= 1
        if j < 0 or t.sem_nome in achados or not dura_isso(t.tocou, ordem[j]["segundos"]) or abs(t.inicio + ordem[j]["segundos"] - comeco) > FOLGA:
            break
        achados[t.sem_nome], comeco = Achado(j, None), t.inicio
    return achados


def descobrir(ordem, toques):
    """toques: o histórico, em ordem. Devolve ({sem nome: Achado} com certeza, {sem nome: Achado} de palpite)."""
    onde = {}
    for i, f in enumerate(ordem):
        onde.setdefault(f["chave"], []).append(i)
    certos, palpites, duvidas, incertas = {}, {}, set(), set()

    def anotar(destino, duvidas, respostas):
        """Só vale se houver um jeito só de encaixar."""
        respostas = [r for r in respostas if r]
        for id_ in {s for r in respostas for s in r}:
            ditas = {r[id_] for r in respostas if id_ in r}
            if len(ditas) > 1 or destino.get(id_, *ditas) not in ditas:
                duvidas.add(id_)
            destino.setdefault(id_, *ditas) if len(ditas) == 1 else None

    limites = [n for n, t in enumerate(toques) if t.chave]        # uma de fora da playlist interrompe a sequência
    for antes, n, depois in zip([-1, *limites], limites, [*limites[1:], len(toques)]):
        if toques[n].chave not in onde:
            continue
        if meio := toques[n + 1:depois][:MAIOR_FILA + 1]:
            if depois < len(toques) and toques[depois].chave in onde and len(meio) <= MAIOR_FILA:
                anotar(certos, duvidas, [_andar(ordem, i, toques[n], meio, (j, toques[depois].inicio))
                                for i in onde[toques[n].chave] for j in onde[toques[depois].chave] if i < j])
            anotar(palpites, incertas, [_andar(ordem, i, toques[n], meio) for i in onde[toques[n].chave]])
        if meio := toques[antes + 1:n][-MAIOR_FILA:]:
            anotar(palpites, incertas, [_para_tras(ordem, j, toques[n].inicio, meio) for j in onde[toques[n].chave]])
    return ({s: a for s, a in certos.items() if s not in duvidas}, {s: a for s, a in palpites.items() if s not in certos and s not in duvidas | incertas})
