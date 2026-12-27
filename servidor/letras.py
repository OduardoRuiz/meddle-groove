"""Lê arquivos LRC, calcula o fim de cada verso e escolhe, entre as versões da LRCLIB, a que combina com a gravação."""
import re
import statistics
import unicodedata

TEMPO = re.compile(r"\[(\d+):(\d{1,2}(?:[.:]\d+)?)\]")
PALAVRA = re.compile(r"<\d+:\d+(?:[.:]\d+)?>")
OUTRA_VERSAO = re.compile(r"\b(live|ao vivo|en vivo|remix|acoustic|acustico|demo|karaoke|cover|instrumental|sped up|slowed|nightcore)\b")
SOBRA = re.compile(r"\s*[(\[].*?[)\]]|\s+-\s+.*(remaster|version|edit|mono|stereo).*$", re.I)


def calcular_fins(marcas, duracao=None):
    """marcas: [(início, texto)] em ordem. Texto vazio diz onde o verso anterior termina. Devolve os versos com original, inicio e fim."""
    # ritmo desta música: segundos por letra nos versos em que o seguinte vem logo
    ritmos = [(b[0] - a[0]) / len(a[1]) for a, b in zip(marcas, marcas[1:]) if a[1] and b[1] and 0 < b[0] - a[0] <= 8]
    ritmo = statistics.median(ritmos) if ritmos else 0.12
    versos = []
    for n, (inicio, dito) in enumerate(marcas):
        if not dito:
            continue
        cantando = max(4.0, 1.5 * ritmo * len(dito))
        seguinte = next((m for m in marcas[n + 1:] if m[0] > inicio), None)
        if seguinte is None:
            fim = min(inicio + cantando, duracao) if duracao and duracao > inicio else inicio + cantando
        elif seguinte[1] and seguinte[0] - inicio > max(10.0, 2 * cantando):
            fim = inicio + cantando     # solo sem linha vazia para avisar
        else:
            fim = seguinte[0]
        versos.append({"original": dito, "inicio": round(inicio, 2), "fim": round(fim, 2)})
    return versos


def ler_colado(texto, velhos=(), duracao=None):
    """Letra colada pelo dono, com ou sem tempo: (versos, como). como: vazio, veio (com tempo), mantido (o tempo antigo) ou falta."""
    linhas = [l.strip() for l in texto.splitlines()]
    ditas = [(bool(TEMPO.search(l)), " ".join(PALAVRA.sub("", TEMPO.sub("", l)).split())) for l in linhas]
    ditas = [(tem, d) for tem, d in ditas if d and not re.fullmatch(r"\[.*\]", d)]      # [Refrão] e [ar:...] não são versos
    if not ditas:
        return [], "vazio"
    if all(tem for tem, _ in ditas):
        return ler_lrc("\n".join(l for l in linhas if TEMPO.search(l)), duracao), "veio"
    versos = [{"original": d, "inicio": None, "fim": None} for _, d in ditas]
    if len(velhos) == len(versos) and all(v["inicio"] is not None for v in velhos):
        for v, velho in zip(versos, velhos):
            v.update(inicio=velho["inicio"], fim=velho["fim"])
        return versos, "mantido"
    return versos, "falta"


def ler_lrc(texto, duracao=None):
    """Versos com original, inicio e fim. A linha vazia não vira verso: ela diz onde o anterior termina."""
    marcas = []
    for linha in texto.splitlines():
        tempos = TEMPO.findall(linha)
        dito = " ".join(PALAVRA.sub("", TEMPO.sub("", linha)).split())
        marcas += [(int(m) * 60 + float(s.replace(":", ".")), dito) for m, s in tempos]
    marcas.sort(key=lambda m: m[0])
    return calcular_fins(marcas, duracao)


def simples(texto):
    """Só letras e números, sem acento, para comparar nomes."""
    t = unicodedata.normalize("NFKD", texto or "").casefold()
    return " ".join(re.sub(r"[^\w\s]", "", "".join(c for c in t if not unicodedata.combining(c)).replace("&", " and ")).split())


# "(2014 Remaster)", "[Remastered]", "- Remastered 2009". Remix, ao vivo e acústica ficam: são outra gravação
REMASTER = re.compile(r"\s*[(\[][^()\[\]]*\bre-?master[^()\[\]]*[)\]]|\s+[-–]\s+(?:[^-–]*\s)?re-?master.*$", re.I)


def sem_remaster(nome):
    """O nome como aparece nas telas. No banco fica o que o reconhecedor disse."""
    return nome and (REMASTER.sub("", nome).strip() or nome)


def titulo_base(titulo):
    return SOBRA.sub("", titulo).strip() or titulo


def _versao(*textos):
    return {v for t in textos for v in OUTRA_VERSAO.findall(simples(t))}


def escolher(candidatas, titulo, artista, disco=None, duracao=None):
    """A melhor candidata da LRCLIB, ou None. A duração mais comum elimina trechos, videoclipes e versões ao vivo mal descritas."""
    quem, qual, querida = simples(artista), simples(titulo_base(titulo)), _versao(titulo, disco)
    boas = []
    for c in candidatas:
        de = simples(c.get("artistName"))
        if simples(titulo_base(c.get("trackName") or "")) != qual or not de or not (quem in de or de in quem):
            continue
        if _versao(c.get("trackName"), c.get("albumName")) != querida or not c.get("duration"):
            continue
        boas.append(c)
    if duracao:
        boas = [c for c in boas if abs(c["duration"] - duracao) <= 3]

    def nota(c):
        vizinhas = sum(abs(c["duration"] - o["duration"]) <= 2 for o in boas)
        mesmo_disco = bool(disco) and simples(titulo_base(c.get("albumName") or "")) == simples(titulo_base(disco))
        return bool(c.get("syncedLyrics")), vizinhas + 3 * mesmo_disco, bool(c.get("plainLyrics")), -c.get("id", 0)
    return max(boas, key=nota, default=None)
