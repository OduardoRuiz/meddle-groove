"""O que este servidor pede ao PC que tem o agy: traduções e curiosidades. O PC se liga aqui e espera (servidor/ajudante.py); assim que
entra música nova, o pedido sai por essa ligação. Com o PC desligado, tudo espera. O que falta fazer está no banco, então religar não perde nada."""
import asyncio
import json
import logging
import secrets
import time
from datetime import datetime
from pathlib import Path

from aiohttp import web

from . import assinatura, tradutor
from .chaves import Chaves
from .versos import codigo

log = logging.getLogger(__name__)
TRADUCAO, CURIOSIDADES = "tradução", "curiosidades"
COTA = "/ajudante/cota"
CAPA = "/ajudante/capa"
VIVO = "/ajudante/vivo"
COTA_VELHA = 1800    # segundos: depois disso, o número já não diz nada
ESPERA = 25          # segundos que a ligação do ajudante fica aberta quando não há nada para fazer
COM_ELE = 400        # segundos para o ajudante responder. Depois disso, a música volta para a fila
TENTAR_DE_NOVO = (60, 600, 3600, 6 * 3600, 24 * 3600)     # segundos, a cada falha da mesma música
TAMANHO = 500        # letras, no máximo, por verso traduzido
SEM_CAPA = 7 * 24 * 3600   # o Spotify também não tem a capa: procura de novo depois de uma semana
NADA = 30 * 24 * 3600     # não achou curiosidade nenhuma: procura de novo depois de um mês


def _nomes(m):
    return {k: m[k] for k in ("titulo", "artista", "disco", "ano")}


class Fila:
    def __init__(self, banco, canal, pasta, relogio=time.time, olhar=2.0, chaves=None, madrugada=None, busca=None):
        """madrugada: servidor/madrugada.py. Sem ela, tudo sai assim que aparece. busca: quem baixa as capas que o PC achar."""
        self.busca, self._capas = busca, {}       # {música: hora em que a capa pode ser pedida de novo}
        self.madrugada, self._pedidos = madrugada, {}
        self.chaves = chaves or Chaves()
        self.banco, self.canal, self.relogio, self.olhar = banco, canal, relogio, olhar
        self._fora = {}            # {(serviço, música): hora em que pode sair de novo}: já está com um ajudante, ou falhou há pouco
        self._falhas, self._visto, self._cota, self._cota_em = {}, 0.0, None, 0.0
        self._porteiro = assinatura.Porteiro(assinatura.criar_ou_ler(Path(pasta) / "chave-do-ajudante.txt"))

    def rotas(self):
        return [web.get("/ajudante/traducao", self.entregar), web.get("/ajudante/pedido", self.entregar), web.get("/ajudante/descobrir", self.entregar_descoberta), web.post("/ajudante/resposta", self.receber),
                web.get(CAPA, self.entregar_capa), web.post(CAPA, self.receber_capa), web.post(COTA, self.receber_cota), web.post(VIVO, self.vivo)]

    def ligado(self):
        return self.relogio() - self._visto < ESPERA * 2

    def saude(self):
        return {"ligado": self.ligado(), "falhando": len(self._falhas), "sem_traducao": len(tradutor.faltam(self.banco)), "sem_curiosidades": len(self._sem_curiosidades()),
                "cota": self._cota_de_agora(), "madrugada": self.madrugada and self.madrugada.saude(self._cota_de_agora())}

    def _cota_de_agora(self):
        return self._cota if self.relogio() - self._cota_em < COTA_VELHA else None

    # --- a conversa ---
    async def porta(self, pedido):
        if not self._porteiro.deixa(pedido.method, pedido.path, pedido.headers, await pedido.read()):
            log.warning("recusei em %s quem não tem a chave do ajudante: %s", pedido.path, pedido.remote)
            raise web.HTTPForbidden()
        self._visto = self.relogio()

    def responder(self, pedido, dados=None):
        corpo, situacao = (json.dumps(dados).encode(), 200) if dados is not None else (b"", 204)
        assinada = assinatura.da_resposta(self._porteiro.chave, pedido.path, pedido.headers[assinatura.VEZ], situacao, corpo)
        return web.Response(status=situacao, body=corpo, content_type="application/json", headers={assinatura.ASSINATURA: assinada})

    async def entregar(self, pedido):
        """Em /ajudante/traducao só sai tradução: assim, muita curiosidade para procurar nunca segura a letra da música que toca."""
        await self.porta(pedido)
        fim = time.monotonic() + ESPERA
        while time.monotonic() < fim and pedido.transport and not pedido.transport.is_closing():    # quem desistiu não leva a música
            if achou := self._proxima(pedido.path.endswith("/traducao")):
                servico, m, versos = achou
                self._fora[servico, m["id"]] = self.relogio() + COM_ELE
                if self.madrugada and servico == TRADUCAO and m["id"] not in self._nas_telas():      # a da tela não espera a noite nem entra na conta dela
                    self.madrugada.contar(servico)
                return self.responder(pedido, {"servico": servico, "musica": m["id"], "nomes": _nomes(m)} | ({"versos": tradutor.versos_do_pedido(m, versos)} if versos else {}))
            await asyncio.sleep(self.olhar)
        return self.responder(pedido)

    # --- o que o descobridor pede ao PC (servidor/no_pc.py) ---
    async def pedir_ao_pc(self, servico, dados, limite):
        """Espera o PC responder. TimeoutError se ele não vier, ou sumir no meio."""
        n, fim = secrets.token_hex(8), time.monotonic() + limite
        self._pedidos[n] = {"servico": servico, "dados": dados, "volta": asyncio.get_running_loop().create_future(), "levado": False}
        try:
            while not (volta := self._pedidos[n]["volta"]).done():
                if time.monotonic() > fim or not self.ligado():
                    raise TimeoutError
                await asyncio.wait([volta], timeout=self.olhar)
            return volta.result()
        finally:
            del self._pedidos[n]

    async def entregar_descoberta(self, pedido):
        """O ajudante faz um por vez. Se ele pede outro sem ter respondido, religou no meio: leva o mesmo de novo."""
        await self.porta(pedido)
        for p in self._pedidos.values():
            p["levado"] = False
        fim = time.monotonic() + ESPERA
        while time.monotonic() < fim and pedido.transport and not pedido.transport.is_closing():
            for n, p in self._pedidos.items():
                if not p["levado"]:
                    p["levado"] = True
                    return self.responder(pedido, {"servico": p["servico"], "pedido": n} | p["dados"])
            await asyncio.sleep(self.olhar)
        return self.responder(pedido)

    def _descobriu(self, d):
        """Uma resposta que chegou tarde não encontra mais o pedido: não faz mal, ele será feito de novo."""
        if (p := self._pedidos.get(d["pedido"])) and not p["volta"].done():
            p["volta"].set_exception(OSError(f"no PC: {str(d['erro'])[:200]}")) if "erro" in d else p["volta"].set_result(d["achado"])
            return 1
        return 0

    # --- a capa que o iTunes não tem ---
    async def entregar_capa(self, pedido):
        await self.porta(pedido)
        fim = time.monotonic() + ESPERA
        while self.busca and time.monotonic() < fim and pedido.transport and not pedido.transport.is_closing():
            if m := next((m for m in self.banco.sem_capa() if self._capas.get(m["id"], 0) <= self.relogio()), None):
                self._capas[m["id"]] = self.relogio() + COM_ELE
                return self.responder(pedido, {"musica": m["id"], "nomes": _nomes(m)})
            await asyncio.sleep(self.olhar)
        return self.responder(pedido)

    async def receber_capa(self, pedido):
        """url vazio: o Spotify não tem."""
        await self.porta(pedido)
        try:
            d = await pedido.json()
            id_, nomes, url = int(d["musica"]), d["nomes"], d["url"] and str(d["url"])
        except (AttributeError, KeyError, TypeError, ValueError):
            raise web.HTTPBadRequest() from None
        m, salvos = self.banco.musica(id_), 0
        if not url:
            self._capas[id_] = self.relogio() + SEM_CAPA
        elif self.busca and m and _nomes(m) == nomes and not m["capa"]:      # o dono pode ter apagado, corrigido o nome ou posto uma capa
            try:
                salvos = int(await self.busca.por_capa(id_, url))
            except Exception as erro:
                log.warning("capa da música %s: %r. Tento de novo mais tarde", id_, erro)
        if salvos:
            self.canal.atualizar_musica(self.banco.mensagem_musica(id_))
            log.info("capa do Spotify: %s, %s", m["titulo"], m["artista"])
        return self.responder(pedido, {"salvos": salvos})

    async def vivo(self, pedido):
        """Com todos os canais ocupados, é por aqui que se sabe que o PC continua ligado."""
        await self.porta(pedido)
        return self.responder(pedido)

    async def receber_cota(self, pedido):
        """Quanto resta do agy, para a tela de Saúde. resta: de 0 a 1. volta: hora em que a cota se renova."""
        await self.porta(pedido)
        try:
            d = await pedido.json()
            cota = {nosso: {"resta": min(1.0, max(0.0, float(d[dele]["resta"]))), "volta": datetime.fromisoformat(v).timestamp() if (v := d[dele].get("volta")) else None}
                    for nosso, dele in (("semana", "weekly"), ("cinco_horas", "5h"))}
        except (AttributeError, KeyError, TypeError, ValueError):
            raise web.HTTPBadRequest() from None
        self._cota, self._cota_em = cota, self.relogio()
        return self.responder(pedido, {})

    async def receber(self, pedido):
        await self.porta(pedido)
        try:
            d = await pedido.json()
            if "pedido" in d:
                return self.responder(pedido, {"salvos": self._descobriu(d)})
            id_, servico = int(d["musica"]), d["servico"]
            if "erro" in d:
                falta = str(d["erro"])[:200] or "sem detalhe"
                salvos = 0
            else:
                salvos, falta = {TRADUCAO: self._traduziu, CURIOSIDADES: self._achou}[servico](id_, d)
        except (AttributeError, KeyError, TypeError, ValueError):
            raise web.HTTPBadRequest() from None
        if salvos:
            self.canal.atualizar_musica(self.banco.mensagem_musica(id_))
            log.info("%s: música %s, %d", servico, id_, salvos)
        if falta:
            n = self._falhas[servico, id_] = self._falhas.get((servico, id_), 0) + 1
            self._fora[servico, id_] = self.relogio() + TENTAR_DE_NOVO[min(n, len(TENTAR_DE_NOVO)) - 1]
            log.warning("%s: música %s não veio inteira (%s). Tento de novo mais tarde", servico, id_, falta)
        else:
            self._falhas.pop((servico, id_), None)
            self._fora.pop((servico, id_), None)
        return self.responder(pedido, {"salvos": salvos})

    # --- o que falta ---
    def _nas_telas(self):
        """A da sala e a do modo fone."""
        return {int(c.musica["id"]) for c in (self.canal, *self.canal.irmaos) if c.musica}

    def _sem_curiosidades(self):
        return self.banco.sem_curiosidades(self.relogio() - NADA)

    def _proxima(self, so_traducao=False):
        """Primeiro a que está tocando, depois a mais nova. Na mesma música, a tradução vai antes. Com a madrugada, as outras traduções
        esperam a noite; as curiosidades só esperam se a cota estiver baixa."""
        agora, nas_telas = self.relogio(), self._nas_telas()
        tudo = [(TRADUCAO, m, versos) for m, versos in tradutor.faltam(self.banco) if self.chaves.ligado("traducao")] + ([] if so_traducao or not self.chaves.ligado("curiosidades") else [(CURIOSIDADES, m, None) for m in self._sem_curiosidades()])
        if self.madrugada:
            cota = self._cota_de_agora()
            noite, tem = self.madrugada.deixa(TRADUCAO, cota), not self.madrugada.sem_cota(cota)
            tudo = [x for x in tudo if (tem if x[0] == CURIOSIDADES else noite or x[1]["id"] in nas_telas)]
        return max((x for x in tudo if self._fora.get((x[0], x[1]["id"]), 0) <= agora),
                   key=lambda x: (x[1]["id"] in nas_telas, x[0] == TRADUCAO, x[1]["id"]), default=None)

    # --- o que voltou: (quantos entraram, o que faltou) ---
    def _traduziu(self, id_, d):
        traducoes = {str(c).strip().upper(): str(t).strip()[:TAMANHO] for c, t in d["traducoes"].items()}
        codigos = {codigo(id_, v["numero"], v["original"]): v["original"] for v in self.banco.versos(id_) if not v["traducao"]}
        novas, iguais = {}, {}
        for cod, original in codigos.items():       # verso repetido, mesma tradução
            if traducoes.get(cod):
                novas[cod] = iguais.setdefault(original, traducoes[cod])
        salvos = self.banco.salvar_traducoes(novas, "auto")["salvos"] if novas else 0
        return salvos, f"{salvos} versos" if any(m["id"] == id_ for m, _ in tradutor.faltam(self.banco)) else ""

    def _achou(self, id_, d):
        boas = [{"texto": str(c["texto"])[:240], "fonte": str(c["fonte"])[:60], "link": str(c["link"])[:500], "prova": str(c["prova"])[:400]}
                for c in d["curiosidades"][:5] if str(c["link"]).startswith(("https://", "http://"))]
        m = self.banco.musica(id_)
        if not m or _nomes(m) != d["nomes"]:        # o dono apagou ou corrigiu o nome enquanto a busca corria
            return 0, ""
        self.banco.salvar_curiosidades(id_, boas)
        return len(boas), ""
