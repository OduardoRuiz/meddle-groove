"""O botão "TV", com uma TV LG de mentira que fala o mesmo protocolo."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from servidor import tv
from servidor.banco import Banco
from servidor.canal import Canal
from servidor.servicos import Servicos
from servidor.tv import Tv
from servidor.web import criar


class TvFalsa:
    def __init__(self):
        self.aceita, self.abre, self.respondeu = True, True, asyncio.Event()
        self.registros, self.abertas, self.perguntas = [], [], 0

    async def atender(self, pedido):
        ws = web.WebSocketResponse()
        await ws.prepare(pedido)
        async for m in ws:
            m = json.loads(m.data)
            if m["type"] == "register":
                self.registros.append(m["payload"])
                if m["payload"].get("client-key") != "segredo":
                    self.perguntas += 1
                    await ws.send_json({"type": "response", "id": m["id"], "payload": {"pairingType": "PROMPT", "returnValue": True}})
                    await self.respondeu.wait()
                    if not self.aceita:
                        await ws.send_json({"type": "error", "id": m["id"], "error": "403 User rejected pairing", "payload": {}})
                        continue
                await ws.send_json({"type": "registered", "id": m["id"], "payload": {"client-key": "segredo"}})
            elif self.abre:
                self.abertas.append((m["uri"], m["payload"]["target"]))
                await ws.send_json({"type": "response", "id": m["id"], "payload": {"returnValue": True}})
            else:
                await ws.send_json({"type": "error", "id": m["id"], "error": "401 insufficient permissions", "payload": {}})
        return ws


class TesteTv(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta, self.falsa = Path(t.name), TvFalsa()
        app = web.Application()
        app.router.add_get("/", self.falsa.atender)
        self.site = TestServer(app)
        await self.site.start_server()
        self.addAsyncCleanup(self.site.close)
        self.buscas, self.achadas = 0, ["127.0.0.1"]
        self.tv = self.nova()

    def nova(self):
        def procurar():
            self.buscas += 1
            return self.achadas
        t = Tv(self.pasta / "tv.json", 8770, procurar, (("ws", self.site.port),))
        self.addAsyncCleanup(t.fechar)
        return t

    async def test_primeira_vez_pergunta_e_depois_nao(self):
        self.assertEqual(await self.tv.abrir(), tv.PERGUNTA)
        espera = asyncio.create_task(self.tv.abrir())
        await asyncio.sleep(0.05)
        self.assertFalse(espera.done())
        self.falsa.respondeu.set()
        self.assertEqual(await espera, tv.ABERTA)
        self.assertEqual(self.falsa.abertas, [("ssap://system.launcher/open", "http://127.0.0.1:8770/?tela=tv")])
        self.assertEqual(await self.nova().abrir(), tv.ABERTA)                      # servidor religado: a chave e o endereço ficaram
        self.assertEqual((self.falsa.perguntas, self.buscas, len(self.falsa.abertas)), (1, 1, 2))
        self.assertEqual(self.falsa.registros[0]["manifest"]["permissions"], ["LAUNCH", "LAUNCH_WEBAPP"])      # só abrir página

    async def test_toques_seguidos_viram_um_pedido(self):
        self.falsa.respondeu.set()
        (self.pasta / "tv.json").write_text('{"ip": "127.0.0.1", "chave": "segredo"}', "utf8")
        self.assertEqual(await asyncio.gather(*(self.tv.abrir() for _ in range(3))), [tv.ABERTA] * 3)
        self.assertEqual(len(self.falsa.abertas), 1)

    async def test_recusou_ou_ninguem_respondeu(self):
        self.falsa.aceita = False
        await self.tv.abrir()
        self.falsa.respondeu.set()
        self.assertEqual(await self.tv.abrir(), tv.RECUSOU)
        self.falsa.respondeu.clear()
        with mock.patch.object(tv, "ACEITE", 0.1):
            await self.tv.abrir()
            self.assertEqual(await self.tv.abrir(), tv.RECUSOU)
        self.assertFalse((self.pasta / "tv.json").exists())
        self.falsa.respondeu.set()

    async def test_desligada_mudou_de_endereco_ou_nao_abre(self):
        self.achadas = []
        self.assertEqual(await self.tv.abrir(), tv.SEM_TV)
        self.achadas = ["127.0.0.1"]
        self.falsa.respondeu.set()
        (self.pasta / "tv.json").write_text('{"ip": "127.0.0.9.9", "chave": "segredo"}', "utf8")
        self.assertEqual(await self.tv.abrir(), tv.ABERTA)
        self.assertEqual(json.loads((self.pasta / "tv.json").read_text("utf8"))["ip"], "127.0.0.1")
        self.falsa.abre = False
        self.assertEqual(await self.tv.abrir(), tv.FALHOU)

    async def test_rota_so_pela_nossa_pagina(self):
        self.falsa.respondeu.set()
        (self.pasta / "tv.json").write_text('{"ip": "127.0.0.1", "chave": "segredo"}', "utf8")
        banco = Banco(self.pasta / "m.db")
        self.addCleanup(banco.fechar)
        async with TestClient(TestServer(criar(banco, Canal(), Servicos([], []), self.pasta / "capas", tv=self.tv))) as site:
            self.assertEqual((await site.post("/tv")).status, 403)
            self.assertEqual(self.falsa.abertas, [])
            self.assertEqual(await (await site.post("/tv", headers={"X-Meddle-Groove": "1"})).json(), {"tv": "aberta"})


if __name__ == "__main__":
    unittest.main()
