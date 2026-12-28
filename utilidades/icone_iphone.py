"""Desenha servidor/telas/icone.png, o ícone do iPhone: o mesmo disco do app (app/res/drawable/disco.xml), sem transparência.
Rodar só se o desenho mudar: python utilidades/icone_iphone.py"""
import struct
import zlib
from pathlib import Path

import numpy as np

LADO, FINO = 180, 8                 # 8 x 8 amostras por ponto, para a borda sair lisa
SAIDA = Path(__file__).parent.parent / "servidor" / "telas" / "icone.png"


def cor(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def desenhar():
    n = LADO * FINO
    eixo = 18 + (np.arange(n) + .5) * 72 / n              # o Android mostra os 72 do meio dos 108
    x, y = np.meshgrid(eixo, eixo)
    r = np.hypot(x - 54, y - 54)
    im = np.empty((n, n, 3), np.float32)
    im[:] = cor("#050F14")
    im[r <= 30] = cor("#1F1E1C")
    for raio in (24, 18):
        im[abs(r - raio) <= .6] = cor("#43B8AC")
    im[r <= 10] = cor("#E89238")
    im[r <= 2] = cor("#081C21")
    return im.reshape(LADO, FINO, LADO, FINO, 3).mean((1, 3)).round().astype(np.uint8)


def png(im):
    def parte(nome, dados):
        return struct.pack(">I", len(dados)) + nome + dados + struct.pack(">I", zlib.crc32(nome + dados))
    linhas = b"".join(b"\0" + linha.tobytes() for linha in im)
    return (b"\x89PNG\r\n\x1a\n" + parte(b"IHDR", struct.pack(">IIBBBBB", *im.shape[1::-1], 8, 2, 0, 0, 0))
            + parte(b"IDAT", zlib.compress(linhas, 9)) + parte(b"IEND", b""))


if __name__ == "__main__":
    SAIDA.write_bytes(png(desenhar()))
