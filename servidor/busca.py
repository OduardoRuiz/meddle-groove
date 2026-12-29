"""Busca capa e letra em segundo plano, uma vez por música. O que já está no banco não é pedido de novo."""
import asyncio
import json
import logging
import time
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp

from .chaves import Chaves, Desligado
from .letras import escolher, ler_lrc, simples, titulo_base

log = logging.getLogger(__name__)
LRCLIB = "https://lrclib.net/api/search"
ITUNES = "https://itunes.apple.com/search"
QUEM = {"User-Agent": "leitor-de-letras/0.1"}
INTERVALO = 3                     # a LRCLIB bloqueia quem pede rápido demais
DE_NOVO = 7 * 24 * 3600           # letra que não existia: procurar outra vez depois de uma semana
CAPAS = (".mzstatic.com", ".shazam.com", ".scdn.co")     # iTunes, Shazam e Spotify
TAMANHO_MAXIMO = 5_000_000


async def pegar(url, parametros=None):
    """(código, conteúdo). Função à parte para os testes não usarem a internet."""
    async with aiohttp.ClientSession(headers=QUEM, timeout=aiohttp.ClientTimeout(total=25)) as s:
        async with s.get(url, params=parametros) as r:
            dados = bytearray()
            async for pedaco in r.content.iter_chunked(65536):
                dados += pedaco
                if len(dados) > TAMANHO_MAXIMO:
                    raise ValueError("resposta grande demais")
            return r.status, bytes(dados)


def _ler(achada):
    """(situação, versos) de uma resposta da LRCLIB."""
    if versos := ler_lrc(achada.get("syncedLyrics") or "", achada["duration"]):
        return "ok", versos
    if versos := [{"original": v.strip()} for v in (achada.get("plainLyrics") or "").splitlines() if v.strip()]:
        return "sem_tempo", versos
    return ("instrumental" if achada.get("instrumental") else "sem_letra"), []


def tipo_da_imagem(dados):
    """Pelos primeiros bytes, e não pelo que dizem que é."""
    return "jpg" if dados[:3] == b"\xff\xd8\xff" else "png" if dados[:8] == b"\x89PNG\r\n\x1a\n" else None


class Busca:
    def __init__(self, banco, canal, pasta_capas, pegar=pegar, relogio=time.time, intervalo=INTERVALO, chaves=None):
        self.chaves = chaves or Chaves()
        self.banco, self.canal, self.pasta = banco, canal, Path(pasta_capas)
        self.pegar, self.relogio, self.intervalo = pegar, relogio, intervalo
        self._em_curso, self._vez, self._livre_em = {}, asyncio.Lock(), 0.0
        self._estado = {n: {"nome": n, "estado": None, "desde": None} for n in ("lrclib", "itunes")}     # None: ainda não foi preciso

    def _exige(self, nome):
        if not self.chaves.ligado(nome):
            raise Desligado(nome)

    async def testar(self, nome):
        """Uma pergunta só, com uma música que os dois conhecem."""
        if nome == "lrclib":
            await self._procurar("Echoes", "Pink Floyd")
        else:
            await self.capas("Pink Floyd Meddle")

    def saude(self):
        return list(self._estado.values())

    async def _pegar(self, nome, url, parametros):
        """pegar(), anotando se o site respondeu."""
        estado = "falha"
        try:
            codigo, dados = await self.pegar(url, parametros)
            estado = "ok" if codigo == 200 else "pausa" if codigo == 429 else "falha"
            return codigo, dados
        except asyncio.CancelledError:
            estado = self._estado[nome]["estado"]       # nós desistimos: não diz nada sobre o site
            raise
        finally:
            if self._estado[nome]["estado"] != estado:
                self._estado[nome].update(estado=estado, desde=self.relogio())

    def pedir(self, musica_id, r):
        """Chamado a cada reconhecimento. Não faz nada se já está buscando ou se não falta nada."""
        m = self.banco.musica(musica_id)
        capa = (r.capa_url or m["capa_url"]) if not m["capa"] and self.chaves.ligado("itunes") else None
        letra = self.chaves.ligado("lrclib") and m["letra"] == "sem_letra" and m["letra_origem"] == "auto" and self.relogio() - (m["letra_buscada_em"] or 0) > DE_NOVO
        if musica_id in self._em_curso or not (capa or letra):
            return None
        t = asyncio.create_task(self._buscar(musica_id, capa, letra))
        self._em_curso[musica_id] = t
        t.add_done_callback(lambda _: self._em_curso.get(musica_id) is t and self._em_curso.pop(musica_id))
        return t

    async def _buscar(self, musica_id, capa, letra):
        async def tentar(o_que, tarefa):
            try:
                if await tarefa:
                    self.canal.atualizar_musica(self.banco.mensagem_musica(musica_id))
            except Exception as erro:
                log.warning("%s da música %s: %r. Tento de novo na próxima escuta", o_que, musica_id, erro)
        await asyncio.gather(*([tentar("capa", self.por_capa(musica_id, capa))] if capa else []),
                             *([tentar("letra", self._letra(musica_id))] if letra else []))

    async def baixar_capa(self, url):
        """(imagem, "jpg" ou "png")"""
        partes = urlsplit(url)
        if partes.scheme != "https" or not (partes.hostname or "").endswith(CAPAS):
            raise ValueError(f"endereço de capa inesperado: {partes.hostname}")
        codigo, dados = await self.pegar(url.replace("400x400", "1000x1000"))
        tipo = tipo_da_imagem(dados)
        if codigo != 200 or not tipo:
            raise ValueError(f"capa não veio (código {codigo}, {len(dados)} bytes)")
        return dados, tipo

    def guardar_capa(self, nome, dados):
        parcial = self.pasta / (nome + ".parcial")
        parcial.write_bytes(dados)
        parcial.replace(self.pasta / nome)

    async def por_capa(self, musica_id, url):
        dados, tipo = await self.baixar_capa(url)
        nome = f"{musica_id}.{tipo}"
        self.guardar_capa(nome, dados)
        return self.banco.completar(musica_id, capa=nome)

    async def _letra(self, musica_id):
        m = self.banco.musica(musica_id)
        achada = None
        for titulo in dict.fromkeys((m["titulo"], titulo_base(m["titulo"]))):
            achada = escolher(await self._procurar(titulo, m["artista"]), m["titulo"], m["artista"], m["disco"], m["duracao"])
            if achada:
                break
        self.banco.letra_buscada(musica_id, self.relogio())
        if not achada:
            log.info("sem letra na LRCLIB: %s, %s", m["titulo"], m["artista"])
            return False
        self.banco.completar(musica_id, duracao=achada["duration"])
        situacao, versos = _ler(achada)
        if situacao == "sem_letra":
            return False
        log.info("letra: %s, %d versos (%s)", m["titulo"], len(versos), situacao)
        return self.banco.salvar_letra(musica_id, situacao, versos, "auto")

    async def _procurar(self, titulo, artista):
        async with self._vez:
            await asyncio.sleep(max(0, self._livre_em - time.monotonic()))
            try:
                codigo, dados = await self._pegar("lrclib", LRCLIB, {"track_name": titulo, "artist_name": artista})
            finally:
                self._livre_em = time.monotonic() + self.intervalo
            if codigo == 429:
                self._livre_em = time.monotonic() + 60 * bool(self.intervalo)
            if codigo != 200:
                raise OSError(f"LRCLIB respondeu {codigo}")
            return json.loads(dados)

    def desistir(self, musica_id):
        """A música foi apagada ou mudou de nome: o que estava a caminho não deve gravar mais nada, e já se pode pedir de novo."""
        if t := self._em_curso.pop(musica_id, None):
            t.cancel()

    async def letra_de(self, titulo, artista):
        """A letra que a LRCLIB tem com esse nome: (situação, versos, duração), ou None."""
        if not self.chaves.ligado("lrclib"):
            return None
        achada = escolher(await self._procurar(titulo_base(titulo), artista), titulo, artista)
        situacao, versos = _ler(achada) if achada else ("sem_letra", [])
        return (situacao, versos, achada["duration"]) if versos else None

    async def sugestoes(self, termo):
        """Até 6 músicas do iTunes com esse nome, para o dono escolher."""
        self._exige("itunes")
        codigo, dados = await self._pegar("itunes", ITUNES, {"term": termo, "entity": "song", "limit": "6", "country": "BR"})
        if codigo != 200:
            raise OSError(f"iTunes respondeu {codigo}")
        achadas = []
        for c in json.loads(dados).get("results", []):
            url, ano = c.get("artworkUrl100"), (c.get("releaseDate") or "")[:4]
            if c.get("trackName") and c.get("artistName"):
                achadas.append({"titulo": c["trackName"], "artista": c["artistName"], "disco": c.get("collectionName"),
                                "ano": int(ano) if ano.isdigit() else None,
                                "duracao": c["trackTimeMillis"] / 1000 if c.get("trackTimeMillis") else None, "capa_url": url and url.replace("100x100", "400x400")})
        return achadas

    async def capas(self, termo):
        """Até 12 discos do iTunes com esse nome, para o dono escolher a capa."""
        self._exige("itunes")
        codigo, dados = await self._pegar("itunes", ITUNES, {"term": termo, "entity": "album", "limit": "12", "country": "BR"})
        if codigo != 200:
            raise OSError(f"iTunes respondeu {codigo}")
        return [{"disco": c.get("collectionName") or "", "artista": c.get("artistName") or "", "ano": (c.get("releaseDate") or "")[:4], "capa_url": c["artworkUrl100"].replace("100x100", "400x400")}
                for c in json.loads(dados).get("results", []) if c.get("artworkUrl100")]

    async def capa_de(self, titulo, artista):
        """(endereço da capa, disco, ano) no iTunes. Tudo None se ele não tiver exatamente esta música."""
        if not self.chaves.ligado("itunes"):
            return None, None, None
        codigo, dados = await self._pegar("itunes", ITUNES, {"term": f"{artista} {titulo_base(titulo)}", "entity": "song", "limit": "10", "country": "BR"})
        for c in json.loads(dados).get("results", []) if codigo == 200 else []:
            if simples(c.get("artistName")) == simples(artista) and simples(titulo_base(c.get("trackName") or "")) == simples(titulo_base(titulo)):
                url, ano = c.get("artworkUrl100"), (c.get("releaseDate") or "")[:4]
                return url and url.replace("100x100", "400x400"), c.get("collectionName"), int(ano) if ano.isdigit() else None
        return None, None, None

    async def fechar(self):
        tarefas = list(self._em_curso.values())
        for t in tarefas:
            t.cancel()
        await asyncio.gather(*tarefas, return_exceptions=True)
