import asyncio
import re
import json
import tempfile
import time
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from servidor import config
from servidor.banco import Banco
from servidor.canal import Canal
from servidor.servicos import EmPausa, Resultado, Servicos
from servidor.web import TELAS, criar


class Falso:
    def __init__(self, nome, faz):
        self.nome, self.faz, self.chamadas = nome, faz, 0

    async def reconhecer(self, som):
        self.chamadas += 1
        r = self.faz()
        if isinstance(r, Exception):
            raise r
        return r


async def ler(resposta, n, com_vivo=False):
    achadas = []
    while len(achadas) < n:
        linha = await asyncio.wait_for(resposta.content.readline(), 3)
        if linha.startswith(b"data: "):
            m = json.loads(linha[6:])
            if com_vivo or m["tipo"] != "vivo":
                achadas.append(m)
    return achadas


class TesteServidor(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.banco, self.canal = Banco(Path(t.name) / "m.db"), Canal()
        self.addCleanup(self.banco.fechar)
        app = criar(self.banco, self.canal, Servicos([], ["shazam"]), Path(t.name) / "capas", sinal=0.1)
        self.site = TestClient(TestServer(app))
        await self.site.start_server()
        self.addAsyncCleanup(self.site.close)
        m = self.banco.criar_musica("Tideline", "The Slow Lanterns")
        self.musica = self.banco.mensagem_musica(m)

    async def test_nao_e_essa(self):
        pedidos = []
        app = criar(self.banco, self.canal, Servicos([], []), Path(self.banco.c.execute("PRAGMA database_list").fetchone()[2]).parent / "capas",
                    escuta=type("E", (), {"nao_e": lambda _, id_: pedidos.append(id_) or id_ == 7})())
        async with TestClient(TestServer(app)) as site:
            respostas = [(await site.post("/nao_e", data=corpo, headers=cab)).status for corpo, cab in (
                ('{"musica": "7"}', {"X-Meddle-Groove": "1"}), ('{"musica": 8}', {"X-Meddle-Groove": "1"}), ("oi", {"X-Meddle-Groove": "1"}), ('{"musica": 7}', {}))]
        self.assertEqual((respostas, pedidos), ([204, 409, 400, 403], [7, 8]))

    async def test_tela_recebe_o_estado_e_acompanha(self):
        r = await self.site.get("/eventos")
        self.assertEqual((await ler(r, 1))[0]["estado"], "espera")
        self.canal.mudar_estado("ouvindo", microfone=True)
        self.canal.tocar(self.musica, 47.3, time.time() - 0.5, 1.004)
        e, m, p, t = await ler(r, 4)
        self.assertEqual((e["estado"], e["microfone"], m["titulo"], t["estado"], t["musica_id"]), ("ouvindo", True, "Tideline", "tocando", m["id"]))
        self.assertAlmostEqual(p["enviada_em"] - p["medida_em"], 0.5, delta=0.3)
        r.close()

    async def test_quem_reconecta_recebe_tudo_de_novo(self):
        self.canal.tocar(self.musica, 10, time.time())
        for _ in range(2):
            r = await self.site.get("/eventos")
            self.assertEqual({m["tipo"] for m in await ler(r, 3)}, {"musica", "posicao", "estado"})
            r.close()
        for _ in range(50):  # a tela que caiu sai da lista
            if not self.canal.telas:
                break
            await asyncio.sleep(0.05)
        self.assertEqual(self.canal.telas, 0)

    async def test_parou_de_tocar_nao_deixa_musica_velha(self):
        self.canal.tocar(self.musica, 10, time.time())
        self.canal.mudar_estado("espera")
        r = await self.site.get("/eventos")
        self.assertEqual([m["tipo"] for m in await ler(r, 2, com_vivo=True)], ["estado", "vivo"])
        r.close()

    async def test_tela_travada_cai_sem_atrapalhar(self):
        parada = self.canal.assistir()
        await anext(parada)
        for n in range(80):
            self.canal.mudar_estado("ouvindo" if n % 2 else "procurando")
        self.assertEqual(self.canal.telas, 0)
        with self.assertRaises(StopAsyncIteration):
            await anext(parada)

    async def test_desligar_com_tela_aberta_e_rapido(self):
        r = await self.site.get("/eventos")
        await ler(r, 1)
        t = time.time()
        await self.site.close()
        self.assertLess(time.time() - t, 2)

    async def test_paginas(self):
        pagina = await (await self.site.get("/")).text()
        self.assertIn("Meddle Groove", pagina)
        for endereco in sorted(set(re.findall(r"url\((/[^)]+)\)", pagina))):
            self.assertEqual((await self.site.get(endereco)).status, 200, endereco)
        for novo_demais in ("?.", "??", "clamp(", "aspect-ratio", "inset:", "async ", "display: grid", "https://"):   # a TV é um Chromium 53, e a tela abre sem internet
            self.assertNotIn(novo_demais, re.sub(r"<!--.*?-->", "", pagina, flags=re.S))
        s = await (await self.site.get("/saude")).json()
        self.assertEqual((s["musicas"], s["servicos"][0]["estado"]), (1, "nao_instalado"))
        self.assertEqual((await self.site.get("/capas/..%2fm.db")).status, 404)

    async def test_icone_do_iphone(self):
        """Sem ele, o iPhone mostra a letra M na tela de início."""
        for pagina in ("index", "painel"):
            self.assertIn('<link rel="apple-touch-icon" href="/tela/icone.png">', (TELAS / f"{pagina}.html").read_text("utf-8"))
        r = await self.site.get("/tela/icone.png")
        self.assertEqual((r.status, r.content_type, (await r.read())[:4]), (200, "image/png", b"\x89PNG"))

    async def test_ouvir_de_novo_so_pela_nossa_pagina(self):
        self.assertEqual((await self.site.post("/ouvir")).status, 403)
        self.assertEqual((await self.site.post("/ouvir", headers={"X-Meddle-Groove": "1"})).status, 409)     # aqui não há microfone


class TesteServicos(unittest.IsolatedAsyncioTestCase):
    async def test_ordem_falha_e_pausa(self):
        achou = Resultado("c", 1.0, titulo="T", artista="A")
        quebrado, cheio, bom = Falso("a", lambda: OSError("caiu")), Falso("b", lambda: EmPausa(60)), Falso("c", lambda: achou)
        s = Servicos([bom, cheio, quebrado], ["a", "b", "c"])
        for _ in range(2):
            self.assertIs(await s.reconhecer(None), achou)
        self.assertEqual([x["estado"] for x in s.saude()], ["falha", "pausa", "ok"])
        self.assertEqual((quebrado.chamadas, cheio.chamadas), (2, 1))  # quem pediu pausa não é incomodado

    async def test_para_no_primeiro_que_sabe(self):
        a, b, c = Falso("a", lambda: None), Falso("b", lambda: Resultado("b", 0)), Falso("c", lambda: None)
        self.assertEqual((await Servicos([a, b, c], ["a", "b", "c"]).reconhecer(None)).quem, "b")
        self.assertEqual(c.chamadas, 0)

    async def test_servico_lento_nao_trava(self):
        class Lento:
            nome = "a"
            async def reconhecer(self, som): await asyncio.sleep(9)
        s = Servicos([Lento()], ["a"], limite=0.05)
        self.assertIsNone(await s.reconhecer(None))
        self.assertEqual(s.saude()[0]["estado"], "falha")


class TesteConfig(unittest.TestCase):
    def escreve(self, texto):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p = Path(t.name) / "configuracao.toml"
        p.write_text(texto, encoding="utf-8")
        return p

    def test_mistura_com_o_padrao(self):
        c = config.ler(self.escreve("[servidor]\nporta = 9000\n"))
        self.assertEqual((c["servidor"]["porta"], c["servidor"]["endereco"]), (9000, "127.0.0.1"))

    def test_volume_sem_o_ponto_tambem_vale(self):
        self.assertEqual(config.ler(self.escreve("[microfone]\nvolume_minimo = -50\n"))["microfone"]["volume_minimo"], -50.0)

    def test_erro_de_digitacao_aparece(self):
        for texto in ("[servidor]\nportta = 1\n", "[servidro]\nporta = 1\n", '[servidor]\nporta = "8770"\n'):
            with self.assertRaises(ValueError):
                config.ler(self.escreve(texto))

    def test_exemplo_igual_ao_padrao(self):
        self.assertEqual(config.ler(config.RAIZ / "configuracao.exemplo.toml"), config.ler(config.RAIZ / "nao-existe.toml"))


if __name__ == "__main__":
    unittest.main()
