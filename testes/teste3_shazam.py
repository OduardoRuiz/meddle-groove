"""Teste 3: o Shazam reconhece as bandas em ritmo de uso normal?

Rodar na PASTA do teste1_biblioteca.py, com whisper_local/venv/Scripts/python teste3_shazam.py uma|resto|limpas
Precisa de catalogo.json, real/w/teste3_echoes_fontaines_bug.wav e w2/mic-turbo.json (só para repetir as 20 músicas do teste 2).
Uma consulta a cada 30 s, sem repetição automática. Para no primeiro erro. Os trechos são lidos em memória, sem salvar.
"""
import asyncio, io, json, os, sys, time, urllib.request, wave
import numpy as np
from aiohttp_retry import ExponentialRetry
from shazamio import Shazam
from shazamio.client import HTTPClient
import teste1_biblioteca as t

INTERVALO, SAIDA, ULTIMA = 30, "shazam.json", "shazam_ultima.txt"


def wav(x):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return b.getvalue()


def bug(ini, v=0):
    x = t.ler("real/w/teste3_echoes_fontaines_bug.wav")[ini * 16000:(ini + 14) * 16000]
    return t.velocidade(x, 1 + v / 100) if v else x


def trecho(m, limpo=False):
    import av
    b = io.BytesIO(urllib.request.urlopen(m["url"], timeout=40).read())
    r = av.AudioResampler(format="flt", layout="mono", rate=16000)
    with av.open(b) as c:
        x = np.concatenate([q.to_ndarray().ravel() for f in c.decode(audio=0) for q in r.resample(f)])
    if limpo:
        return x[8 * 16000:22 * 16000]
    g = t.semente(m["id"], "shazam")
    return t.com_ruido(t.sala(x[8 * 16000:22 * 16000], 1, g), 10, t.ruido_rosa(g), g)


def lista(fase):
    L = [("Bug real 60s", "Bug", lambda: bug(60))]
    if fase == "resto":
        L += [(f"Bug real {i}s", "Bug", lambda i=i: bug(i)) for i in (120,)]
        L += [(f"Bug real 60s {v:+d}%", "Bug", lambda v=v: bug(60, v)) for v in (1, 2, 3, -2)]
        C = {str(m["id"]): m for m in json.load(open("catalogo.json", encoding="utf8"))}
        L += [(f"{C[k]['artist']} - {C[k]['title']}", C[k]["title"], lambda k=k: trecho(C[k])) for k in json.load(open("w2/mic-turbo.json", encoding="utf8"))]
    if fase == "limpas":  # as que o Shazam não achou com ruído
        ja = json.load(open(SAIDA, encoding="utf8"))
        L = [(f"LIMPO {n}", m["title"], lambda m=m: trecho(m, True)) for m in json.load(open("catalogo.json", encoding="utf8"))
             if (n := f"{m['artist']} - {m['title']}") in ja and not ja[n]["titulo"]]
    return L


async def main(fase):
    res = json.load(open(SAIDA, encoding="utf8")) if os.path.exists(SAIDA) else {}
    async with HTTPClient(ExponentialRetry(attempts=1)) as h:
        s = Shazam(language="pt-BR", endpoint_country="BR", http_client=h)
        for nome, certo, som in lista(fase):
            if nome in res:
                continue
            dados = wav(som())
            falta = INTERVALO - (time.time() - float(open(ULTIMA).read())) if os.path.exists(ULTIMA) else 0
            await asyncio.sleep(max(0, falta))
            open(ULTIMA, "w").write(str(time.time()))
            a = time.time()
            try:
                r = await s.recognize(dados)
            except Exception as e:
                print("PAROU em", nome, type(e).__name__, str(e)[:150], flush=True)
                break
            tr, m = r.get("track") or {}, (r.get("matches") or [{}])[0]
            res[nome] = dict(titulo=tr.get("title"), artista=tr.get("subtitle"), isrc=tr.get("isrc"), capa=bool((tr.get("images") or {}).get("coverart")),
                             pos=m.get("offset"), vel=m.get("timeskew"), tom=m.get("frequencyskew"), tempo=round(time.time() - a, 2))
            json.dump(res, open(SAIDA, "w", encoding="utf8"), ensure_ascii=False, indent=1)
            print(nome, "=>", res[nome], flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
