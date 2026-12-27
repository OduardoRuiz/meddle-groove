"""Teste 1: a biblioteca local (Olaf) reconhece música degradada como numa vitrola?

Uso: python teste1_biblioteca.py gerar|bancos|consultar|analisar PASTA [banco]
PASTA precisa ter sel.json, wav/ID.wav (16 kHz mono) e exe/olaf.exe.
Cenário A = biblioteca feita com som limpo. B = aprendida pelo microfone.
"""
import json, os, subprocess, sys, time, wave, zlib
from concurrent.futures import ProcessPoolExecutor
import numpy as np

SR = 16000
VELOCIDADES = [-3, -2, -1, 0, 1, 2, 3]
DURACOES = [5, 10, 15]
# (velocidade %, ruído dB, durações). 10 dB é a base; os outros pontos medem só o efeito do ruído.
CONDICOES = [(v, 10, DURACOES) for v in VELOCIDADES] + [(v, r, [10]) for v in (0, 2) for r in (20, 5, 0)]
# O padrão do modo robust (0,05) recusa muito acerto. Aqui passa quase tudo e o corte é escolhido na análise.
CORTE_OLAF = 0.003
CORTE = 0.01  # corte provisório do robust, aplicado na análise
BANCOS = {"robust-A": "robust", "robust-B": "robust", "olaf-A": "olaf", "olaf-B": "olaf"}


def ler(p):
    with wave.open(p) as w:
        assert w.getframerate() == SR and w.getnchannels() == 1
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


def gravar(p, x):
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def simples(n):
    """O número só tem fatores pequenos? Se não, a FFT fica muito lenta."""
    for f in (2, 3, 5, 7, 11):
        while n % f == 0:
            n //= f
    return n == 1


def velocidade(x, v):
    """Muda tom e andamento juntos, como um prato girando rápido demais."""
    alvo = 2 * round(len(x) / v / 2)
    # o tamanho mais próximo que a FFT faz rápido, até 0,03% de diferença
    n = min((k for k in range(alvo - 80, alvo + 81, 2) if simples(k)), key=lambda k: abs(k - alvo), default=alvo)
    return np.fft.irfft(np.fft.rfft(x), n) * (n / len(x))


def sala(x, v, rng):
    """Ordem física: velocidade, sala (eco), microfone (filtro). O ruído entra depois."""
    x = velocidade(x, v) if v != 1 else x
    n = len(x)
    nf = next(k for k in range((n + SR // 2 + 1) // 2 * 2, 10 ** 9, 2) if simples(k))
    f = np.fft.rfftfreq(nf, 1 / SR)
    t = np.arange(int(0.5 * SR)) / SR
    eco = rng.standard_normal(len(t)) * 10 ** (-3 * t / rng.uniform(0.3, 0.6))
    eco[: int(0.003 * SR)] = 0
    eco *= rng.uniform(0.5, 0.9) / np.sqrt((eco ** 2).sum())
    eco[0] = 1
    corte = 1 / np.sqrt(1 + (150 / np.maximum(f, 1)) ** 4) / np.sqrt(1 + (f / 5000) ** 4)
    return np.fft.irfft(np.fft.rfft(x, nf) * np.fft.rfft(eco.astype(np.float32), nf) * corte.astype(np.float32), nf)[:n]


def ruido_rosa(rng):
    n = 540000
    f = np.maximum(np.fft.rfftfreq(n, 1 / SR), 50).astype(np.float32)
    return np.fft.irfft(np.fft.rfft(rng.standard_normal(n, dtype=np.float32)) / np.sqrt(f), n)


def com_ruido(y, db, rosa, rng):
    r = np.roll(rosa, int(rng.integers(len(rosa))))[: len(y)]
    y = y + r * np.sqrt((y ** 2).mean() / (r ** 2).mean() / 10 ** (db / 10))
    return y / np.abs(y).max() * 0.8


def semente(*a):
    return np.random.default_rng(zlib.crc32(repr(a).encode()))


def gerar_musica(a):
    S, m = a
    x = ler(f"{S}/wav/{m['id']}.wav")
    r = semente(m["id"], "ref")
    vb = 1 + r.uniform(-0.01, 0.01)
    if not m["fora"]:
        gravar(f"{S}/refB/{m['id']}.wav", com_ruido(sala(x, vb, r), 10, ruido_rosa(r), r))
    # recorta 16,2 s em volta do trecho; a folga de 0,4 s já traz o eco do que veio antes
    ini = semente(m["id"], "inicio").uniform(0.4, len(x) / SR - 15.85)
    j = round((ini - 0.4) * SR)
    x = x[j:j + 259200]
    out, salas, rosa = [], {}, ruido_rosa(semente(m["id"], "ruido"))
    for v, db, ds in CONDICOES:
        fv = 1 + v / 100
        if v not in salas:
            salas[v] = sala(x, fv, semente(m["id"], v))
        y = com_ruido(salas[v], db, rosa, semente(m["id"], v, db))
        i = round(0.4 / fv * SR)
        for d in ds:
            nome = f"{m['id']}_{v}_{db}_{d}.wav"
            gravar(f"{S}/q/{nome}", y[i:i + d * SR])
            out.append(dict(nome=nome, id=m["id"], fora=m["fora"], v=v, db=db, d=d, ini=j / SR + i * fv / SR, vb=vb))
    return out


def gerar(S):
    sel = json.load(open(f"{S}/sel.json", encoding="utf8"))
    for p in ("q", "refB"):
        os.makedirs(f"{S}/{p}", exist_ok=True)
    with ProcessPoolExecutor(3) as p:
        q = [c for l in p.map(gerar_musica, [(S, m) for m in sel], chunksize=4) for c in l]
    json.dump(q, open(f"{S}/consultas.json", "w"))
    print(len(q), "consultas")


def bancos(S):
    """Um exe por banco: o Olaf lê o olaf_config.json que está ao lado dele."""
    sel = json.load(open(f"{S}/sel.json", encoding="utf8"))
    exe = open(f"{S}/exe/olaf.exe", "rb").read()
    for n in ("data", "lock"):  # defeito do Olaf 4.1.2 no Windows: barra errada no nome do banco
        exe = exe.replace(f"/{n}.mdb\0".encode("utf-16le"), f"\\{n}.mdb\0".encode("utf-16le"))
    for b, modo in BANCOS.items():
        d = os.path.normpath(f"{S}/{b}")
        for p in ("db", "cache"):
            os.makedirs(f"{d}/{p}")
        open(f"{d}/olaf.exe", "wb").write(exe)
        json.dump(dict(preset=modo, db_folder=d + "\\db", cache_folder=d + "\\cache", min_score=CORTE_OLAF), open(f"{d}/olaf_config.json", "w"))
        pasta = "wav" if b.endswith("A") else "refB"
        open(f"{d}/ref.txt", "w").write("\n".join(os.path.normpath(f"{S}/{pasta}/{m['id']}.wav") for m in sel if not m["fora"]))
        t = time.time()
        r = subprocess.run([f"{d}/olaf.exe", "store", "--threads", "3", f"{d}/ref.txt"], capture_output=True, text=True, errors="replace")
        e = subprocess.run([f"{d}/olaf.exe", "stats"], capture_output=True, text=True, errors="replace").stdout
        print(b, r.returncode, f"{time.time()-t:.1f}s", os.path.getsize(f"{d}/db/data.mdb"), "bytes |", " ".join(e.split()[-20:]))


def consultar(S, b):
    q = json.load(open(f"{S}/consultas.json"))
    d = os.path.normpath(f"{S}/{b}")
    open(f"{d}/q.txt", "w").write("\n".join(os.path.normpath(f"{S}/q/{c['nome']}") for c in q))
    t = time.time()
    r = subprocess.run([f"{d}/olaf.exe", "query", "--threads", "2", "--format", "json", f"{d}/q.txt"], capture_output=True, text=True, errors="replace")
    s, i, res, dec = r.stdout, 0, {}, json.JSONDecoder()
    while (i := s.find("{", i)) >= 0:
        o, i = dec.raw_decode(s, i)
        res[os.path.basename(o["query_path"].replace("\\", "/"))] = dict(t=o["search_time_seconds"], m=[
            dict(id=int(os.path.basename(m["path"].replace("\\", "/"))[:-4]), n=m["match_count"], qs=m["query_start"], rs=m["reference_start"],
                 s=m.get("score"), tf=m.get("time_factor"), cob=m.get("coverage")) for m in o["matches"]])
    json.dump(res, open(f"{S}/res-{b}.json", "w"))
    print(b, r.returncode, f"{len(res)}/{len(q)} respostas em {time.time()-t:.0f}s", r.stderr[-200:] if r.returncode else "")


def avaliar(S, b):
    res = json.load(open(f"{S}/res-{b}.json"))
    for c in json.load(open(f"{S}/consultas.json")):
        r = res[c["nome"]]
        m = max((m for m in r["m"] if m["s"] is None or m["s"] >= CORTE), key=lambda m: m["n"], default=None)
        c.update(t=r["t"], n=m["n"] if m else 0, s=(m["s"] or 0) if m else 0, achou=m["id"] if m else None, certo=bool(m) and m["id"] == c["id"], tf=m["tf"] if m else None)
        if c["certo"]:
            fv, vb = 1 + c["v"] / 100, c["vb"] if b.endswith("B") else 1
            c["erro"] = m["rs"] - (c["ini"] + m["qs"] * fv) / vb
            c["erro_v"] = m["tf"] and min(abs(m["tf"] - fv / vb), abs(m["tf"] - vb / fv)) * 100
        yield c


def analisar(S):
    for b in BANCOS:
        if not os.path.exists(f"{S}/res-{b}.json"):
            continue
        R = list(avaliar(S, b))
        fora = [c for c in R if c["fora"]]
        dentro = [c for c in R if not c["fora"]]
        print(f"\n### {b}: {len(dentro)} consultas de músicas da biblioteca, {len(fora)} de fora")
        print("tempo médio %.3fs, máximo %.3fs" % (np.mean([c["t"] for c in R]), max(c["t"] for c in R)))
        errado = [c for c in dentro if c["achou"] and not c["certo"]]
        aceito = [c for c in fora if c["achou"]]
        print("música errada:", len(errado), "| de fora aceitas:", len(aceito),
              "| pontos dos erros:", sorted([c["n"] for c in errado + aceito])[-12:])
        for corte in sorted({0, max([c["n"] for c in errado + aceito], default=0) + 1}):
            print(f"-- certas (%), exigindo pontos >= {corte}")
            ok = lambda s: 100 * np.mean([c["certo"] and c["n"] >= corte for c in s])
            for d in DURACOES:
                print(f"  {d:2}s, 10 dB:", "  ".join(f"{v:+d}%:{ok([c for c in dentro if (c['v'], c['db'], c['d']) == (v, 10, d)]):3.0f}" for v in VELOCIDADES))
            for v in (0, 2):
                print(f"  10s, {v:+d}% :", "  ".join(f"{r}dB:{ok([c for c in dentro if (c['v'], c['db'], c['d']) == (v, r, 10)]):3.0f}" for r in (20, 10, 5, 0)))
        e = np.array([c["erro"] for c in dentro if c["certo"]])
        if len(e):
            print("posição: mediana %+.3fs, 95%% dentro de %.3fs, fora de 0,5s: %d de %d" % (np.median(e), np.percentile(abs(e), 95), (abs(e) > .5).sum(), len(e)))
        ev = [c["erro_v"] for c in dentro if c["certo"] and c["erro_v"] is not None and c["d"] >= 10]
        if ev:
            print("erro da velocidade medida (10 e 15s): mediana %.2f, 95%% até %.2f pontos" % (np.median(ev), np.percentile(ev, 95)))


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
