"""Shazam, pela biblioteca não oficial ShazamIO. Sai deste computador só a impressão do som, nunca o áudio."""
import io
import wave

import numpy as np
from aiohttp_retry import ExponentialRetry
from shazamio import Shazam as ShazamIO
from shazamio.client import HTTPClient
from shazamio.exceptions import RateLimited

from . import EmPausa, Resultado

JANELA = 12   # com 15 s ou mais o Shazam não responde; com 12 s exatos, a posição é a do começo do trecho


class Shazam:
    nome = "shazam"
    ritmo = 30.0         # no máximo uma consulta a cada 30 s
    limite = 8.0         # internet ruim não pode segurar a escuta

    def __init__(self, cliente=None):
        self._http = None
        self._cliente = cliente
        self._pausa = 900

    def _abrir(self):
        if self._cliente is None:
            self._http = HTTPClient(ExponentialRetry(attempts=1))  # o padrão insiste 20 vezes e causa bloqueio
            self._cliente = ShazamIO(language="pt-BR", endpoint_country="BR", http_client=self._http)
        return self._cliente

    async def reconhecer(self, som):
        amostras = som.amostras[:JANELA * som.taxa]
        if len(amostras) < JANELA * som.taxa:
            return None
        try:
            r = await self._abrir().recognize(_wav(amostras, som.taxa))
        except RateLimited:
            espera, self._pausa = self._pausa, min(self._pausa * 2, 4 * 3600)
            raise EmPausa(espera, "o Shazam pediu para esperar") from None
        self._pausa = 900
        return _ler(r)

    async def procurar(self, titulo, artista):
        """[(título, artista, código da gravação)]. O Shazam não procura mais por nome: a loja da Apple acha a música, e o Shazam dá a ficha."""
        achadas = await self._abrir().search_tracks_via_itunes(f"{titulo} {artista}", limit=2)
        return [(f["title"], f["subtitle"], f.get("isrc")) for f in achadas if f.get("title") and f.get("subtitle")]

    async def fechar(self):
        if self._http:
            await self._http.close()


def _wav(x, taxa):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return b.getvalue()


def _ler(r):
    faixa, achados = r.get("track") or {}, r.get("matches") or []
    if not achados or not faixa.get("title") or not faixa.get("subtitle"):
        return None
    detalhes = {d.get("title"): d.get("text") for s in faixa.get("sections") or [] for d in s.get("metadata") or []}
    ano = str(detalhes.get("Lançamento") or detalhes.get("Lançado") or detalhes.get("Released") or "")[-4:]
    imagens = faixa.get("images") or {}
    return Resultado("shazam", float(achados[0]["offset"]), 1 + float(achados[0].get("timeskew") or 0), titulo=faixa["title"], artista=faixa["subtitle"],
                     disco=detalhes.get("Álbum") or detalhes.get("Album"), ano=int(ano) if ano.isdigit() else None,
                     isrc=faixa.get("isrc"), capa_url=imagens.get("coverart"))
