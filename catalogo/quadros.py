"""Tira uma imagem por segundo de um vídeo, já na posição certa. Uso: quadros.py VIDEO PASTA [segundos entre imagens]"""
import os, sys, av, numpy as np
from fractions import Fraction

def grava(img, destino):
    img = np.ascontiguousarray(img[: img.shape[0] // 2 * 2, : img.shape[1] // 2 * 2])
    c = av.CodecContext.create("mjpeg", "w")
    c.width, c.height, c.pix_fmt, c.time_base = img.shape[1], img.shape[0], "yuvj420p", Fraction(1, 25)
    c.options = {"qmin": "2", "qmax": "4"}
    q = av.VideoFrame.from_ndarray(img, format="rgb24").reformat(format="yuvj420p"); q.pts = 0
    with open(destino, "wb") as f:
        for p in c.encode(q) + c.encode(None): f.write(bytes(p))

v, pasta, passo = sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
os.makedirs(pasta, exist_ok=True); prox, n = 0.0, 0
with av.open(v) as c:
    for q in c.decode(video=0):
        if q.time is None or q.time < prox: continue
        # o celular grava deitado e anota a rotação à parte
        img = np.rot90(q.to_ndarray(format="rgb24"), round(getattr(q, "rotation", 0) / 90) % 4)
        grava(img, os.path.join(pasta, f"{n:04d}_{q.time:.0f}s.jpg")); n += 1; prox = q.time + passo
print(n, "imagens em", pasta)
