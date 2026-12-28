"""O modo fone: o botão do fone, em cada tela, mostra a letra do que o Spotify toca no computador do dono, sem mexer na TV, no microfone nem no histórico.

O ajudante conta o que está tocando (servidor/spotify.py). A tela é a mesma da sala, com outro canal (/fone/eventos).
Só trabalha com alguma tela em modo fone: senão, tudo o que se ouve no Spotify entraria na biblioteca e gastaria a cota do Gemini."""
import asyncio
import logging
import re
import time

from aiohttp import web

from .canal import Canal
from .ordem import chave
from .servicos import Resultado
from .spotify import FONE

log = logging.getLogger(__name__)
SUMIU = 20           # segundos sem notícia do PC
PAUSA_LONGA = 600    # parada por mais tempo que isto, a tela descansa
FIRME = 3            # uma música nova só entra na biblioteca depois deste tempo: quem está pulando faixas não a enche
MUSICA = 1800        # segundos: mais comprido que isto é podcast
CAPA = 8             # segundos esperando o iTunes
DIFERENCA = 0.25     # segundos: menos que isto não vale avisar a tela


def _sem_convidado(titulo):
    return re.sub(r"\s*[(\[](?:feat|ft|with|com)\b[^)\]]*[)\]]", "", titulo, flags=re.I) or titulo


def _chave(titulo, artista):
    return chave(_sem_convidado(titulo), artista)


class Fone:
    def __init__(self, banco, principal, busca, fila, relogio=time.time):
        self.banco, self.busca, self.fila, self.relogio = banco, busca, fila, relogio
        self.canal = Canal()
        principal.irmaos.append(self.canal)      # letra, capa e tradução que chegarem depois também vêm para cá
        self._d, self._em, self._parou = None, 0.0, None
        self._faixa, self._desde, self._id, self._criando = None, 0.0, None, None

    async def receber(self, pedido):
        await self.fila.porta(pedido)
        try:
            d = await pedido.json()
            novo = {"titulo": str(d.get("titulo") or "").strip()[:300], "artista": str(d.get("artista") or "").strip()[:300], "disco": str(d.get("disco") or "").strip()[:300] or None,
                    "duracao": float(d.get("duracao") or 0), "posicao": max(0.0, float(d.get("posicao") or 0)), "tocando": d.get("tocando") is True}
        except (AttributeError, TypeError, ValueError):
            raise web.HTTPBadRequest() from None
        self.chegou(novo)
        return self.fila.responder(pedido, {})

    def chegou(self, d):
        agora = self.relogio()
        self._parou = None if d["tocando"] else self._parou or agora
        self._d, self._em = d, agora
        self.olhar()

    def olhar(self):
        """Acerta a tela com o último aviso do PC."""
        d, agora = self._d, self.relogio()
        if not self.canal.telas or not d or agora - self._em > SUMIU:
            return self._descansar(microfone=False)
        if not d["titulo"] or not d["artista"] or d["artista"].casefold() == "spotify" or d["duracao"] > MUSICA or (self._parou and agora - self._parou > PAUSA_LONGA):
            return self._descansar(microfone=True)
        if (faixa := (d["titulo"], d["artista"], round(d["duracao"]))) != self._faixa or (self._id and not self.banco.musica(self._id)):
            self._esquecer()
            self._faixa, self._desde, self._id = faixa, agora, self._achar(d)
            if self._id:
                self.busca.pedir(self._id, Resultado("fone", 0.0))
        if not self._id:
            self.canal.mudar_estado("procurando", microfone=True)
            if self._criando is None and agora - self._desde >= FIRME:
                self._criando = asyncio.create_task(self._criar(faixa, d))
            return None
        velocidade, ajuste = float(d["tocando"]), self.banco.musica(self._id)["ajuste"]
        if self.canal.estado["musica_id"] != str(self._id):
            if not self.canal.estado["microfone"]:
                self.canal.mudar_estado("procurando", microfone=True)
            self.canal.tocar(self.banco.mensagem_musica(self._id), d["posicao"], self._em, velocidade, ajuste)
        elif (p := self.canal.posicao)["velocidade"] != velocidade or p["ajuste"] != ajuste or abs(p["posicao"] + (self._em - p["medida_em"]) * p["velocidade"] - d["posicao"]) > DIFERENCA:
            self.canal.mover(d["posicao"], self._em, velocidade, ajuste)
        return None

    def _descansar(self, microfone):
        self._esquecer()
        self._faixa = self._id = None
        self.canal.mudar_estado("espera", microfone=microfone)

    def _esquecer(self):
        if self._criando:
            self._criando.cancel()
        self._criando = None

    def _achar(self, d):
        """A mesma música, mesmo que o Shazam escreva diferente: com o convidado no título, ou a segunda banda no artista."""
        titulo, artista = _chave(d["titulo"], d["artista"])
        parecida = None
        for m in self.banco.c.execute("SELECT id, titulo, artista FROM musica ORDER BY id"):
            t, a = _chave(m["titulo"], m["artista"])
            if t == titulo and a == artista:
                return m["id"]
            if t == titulo and a and artista and (a.startswith(artista) or artista.startswith(a)):
                parecida = parecida or m["id"]
        return parecida

    async def _criar(self, faixa, d):
        capa = ano = None
        try:
            capa, _, ano = await asyncio.wait_for(self.busca.capa_de(d["titulo"], d["artista"]), CAPA)
        except Exception as erro:
            log.warning("fone, capa de %s: %r", d["titulo"], erro)
        if self._faixa != faixa:
            return
        r = Resultado("fone", 0.0, titulo=d["titulo"], artista=self.banco.grafia_da_banda(d["artista"]), disco=d["disco"], ano=ano, capa_url=capa)
        id_ = self._achar(d) or self.banco.achar_ou_criar(r)      # a sala pode ter criado a mesma enquanto a capa vinha
        self.banco.completar(id_, duracao=d["duracao"] or None, capa_url=capa)
        log.info("fone: %s, %s", d["titulo"], d["artista"])
        self._id, self._criando = id_, None
        self.busca.pedir(id_, r)
        self.olhar()

    async def rodar(self):
        while True:
            try:
                self.olhar()
            except Exception:
                log.exception("fone")
            await asyncio.sleep(0.5)

    async def fechar(self):
        self._esquecer()

    def rotas(self):
        return [web.post(FONE, self.receber)]
