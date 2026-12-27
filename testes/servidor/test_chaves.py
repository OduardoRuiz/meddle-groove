"""Ligar, desligar e testar os serviços. Nada aqui usa a internet."""
import json
import tempfile
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from servidor.banco import Banco
from servidor.busca import LRCLIB, Busca
from servidor.canal import Canal
from servidor.chaves import PODEM, Chaves, som_de_teste, testar
from servidor.descobridor import Descobridor
from servidor.fila import Fila
from servidor.ouvido import TAXA
from servidor.painel import API, Painel
from servidor.servicos import EmPausa, Resultado, Servicos, Som
from servidor.servicos.shazam import JANELA
from servidor.web import criar

from .test_descobridor import Falsos, inteiros, musica
from .test_servidor import Falso

CAPA = "https://is1-ssl.mzstatic.com/a/400x400bb.jpg"


class TesteChaves(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta, self.canal, self.pedidos, self.hora = Path(t.name), Canal(), [], 1e9
        self.banco, self.chaves = Banco(self.pasta / "m.db"), Chaves(self.pasta / "d.json")
        self.addCleanup(self.banco.fechar)
        self.resposta = (200, b"[]")

        async def pegar(url, parametros=None):
            self.pedidos.append(url)
            if isinstance(self.resposta, Exception):
                raise self.resposta
            return self.resposta
        self.busca = Busca(self.banco, self.canal, self.pasta, pegar, intervalo=0, chaves=self.chaves)

    def test_lembra_e_a_biblioteca_nao_desliga(self):
        self.chaves.mudar("shazam", False)
        self.chaves.mudar("lrclib", False)
        self.chaves.mudar("lrclib", True)
        self.assertEqual(Chaves(self.pasta / "d.json").desligados, {"shazam"})
        for nome in ("biblioteca", "outro"):
            self.assertRaises(ValueError, self.chaves.mudar, nome, False)
        (self.pasta / "d.json").write_text('["biblioteca", "letra", 3]')
        self.assertEqual(Chaves(self.pasta / "d.json").desligados, {"letra"})
        (self.pasta / "d.json").write_text("estragado")
        with self.assertLogs("servidor.chaves", "WARNING"):
            self.assertEqual(Chaves(self.pasta / "d.json").desligados, set())

    async def test_desligado_nao_e_consultado(self):
        casa, shazam = Falso("biblioteca", lambda: None), Falso("shazam", lambda: Resultado("shazam", 1.0, titulo="A", artista="B"))
        s = Servicos([casa, shazam], ["biblioteca", "shazam"], chaves=self.chaves)
        self.chaves.mudar("shazam", False)
        self.assertIsNone(await s.reconhecer(Som([], TAXA, 0.0)))
        self.assertTrue(s.todos_responderam)              # senão, a tela ficaria procurando para sempre
        self.assertEqual((shazam.chamadas, await s.consultar("shazam", None), [x["nome"] for x in s.saude()]), (0, (False, None), ["biblioteca", "shazam"]))
        self.chaves.mudar("shazam", True)
        self.assertEqual((await s.reconhecer(Som([], TAXA, 0.0))).titulo, "A")

    async def test_letra_e_capa_esperam_ligar(self):
        r = Resultado("shazam", 0, titulo="A", artista="B", capa_url=CAPA)
        m = self.banco.achar_ou_criar(r)
        for nome in ("lrclib", "itunes"):
            self.chaves.mudar(nome, False)
        self.assertIsNone(self.busca.pedir(m, r))
        self.assertEqual((await self.busca.letra_de("A", "B"), await self.busca.capa_de("A", "B"), self.pedidos), (None, (None, None, None), []))
        for nome in ("lrclib", "itunes"):
            self.chaves.mudar(nome, True)
        with self.assertLogs("servidor.busca", "WARNING"):         # a capa de mentira não é imagem
            await self.busca.pedir(m, r)
        self.assertEqual(len(self.pedidos), 2)

    async def test_busca_pela_letra_desligada_deixa_para_o_dono(self):
        f, shazam = Falsos(), Falso("shazam", lambda: None)
        d = Descobridor(self.banco, f, Servicos([shazam], ["shazam"], chaves=self.chaves), f, self.pasta / "sem_nome", f, f, chaves=self.chaves)
        self.chaves.mudar("letra", False)
        self.chaves.mudar("shazam", False)
        d.guardar(inteiros(musica(90)), self.hora, None, True)
        await d.fechar()
        await d.tentar(1)
        s = self.banco.sem_nome(1)
        self.assertEqual((s["situacao"], f.vezes, shazam.chamadas), ("do_dono", 0, 0))
        self.assertTrue((self.pasta / "sem_nome" / s["trecho"]).is_file())      # o dono ainda pode ouvir
        self.assertIn("desligada", json.loads(s["palpite"])["motivo"])

    def test_fila_do_gemini(self):
        m = self.banco.criar_musica("A", "B")
        self.banco.salvar_letra(m, "ok", [{"original": "The harbour is asleep", "inicio": 1.0, "fim": 4.0}], "auto")
        fila = Fila(self.banco, self.canal, self.pasta, chaves=self.chaves)
        self.assertEqual(fila._proxima()[0], "tradução")
        self.chaves.mudar("traducao", False)
        self.assertEqual((fila._proxima()[0], fila._proxima(so_traducao=True)), ("curiosidades", None))
        self.chaves.mudar("curiosidades", False)
        self.assertIsNone(fila._proxima())

    # --- testar ---
    async def test_testar_cada_um(self):
        responde = [None]
        shazam = Falso("shazam", lambda: responde[0])
        shazam.ritmo = 30
        s = Servicos([Falso("biblioteca", lambda: None), shazam], ["biblioteca", "shazam"], relogio=lambda: self.hora)
        self.assertEqual(await testar("biblioteca", s), (True, "Respondeu"))
        self.assertEqual(await testar("shazam", s), (True, "Respondeu"))
        self.assertEqual((await testar("shazam", s), shazam.chamadas), ((True, "Respondeu há pouco"), 1))       # clicar de novo não cansa o Shazam
        for responde[0], diz in ((OSError("sem rede"), "Não respondeu"), (EmPausa(900), "Em pausa, volta sozinho")):
            self.hora += 31
            self.assertEqual(await testar("shazam", s), (False, diz))
        self.assertEqual(await testar("shazam", Servicos([], ["shazam"])), (False, "Não instalado"))
        self.assertEqual((await testar("lrclib", s, self.busca), self.pedidos), ((True, "Respondeu"), [LRCLIB]))
        self.resposta = (200, b'{"results": []}')
        self.assertTrue((await testar("itunes", s, self.busca))[0])
        self.resposta = OSError("sem rede")
        with self.assertLogs("servidor.chaves", "WARNING"):
            self.assertFalse((await testar("itunes", s, self.busca))[0])
        fila = Fila(self.banco, self.canal, self.pasta, relogio=lambda: self.hora)
        self.assertFalse((await testar("traducao", s, fila=fila))[0])
        fila._visto = self.hora
        self.assertTrue((await testar("curiosidades", s, fila=fila))[0])
        self.assertEqual(await testar("letra", s), (False, "Não instalado"))
        som = som_de_teste()
        self.assertEqual((len(som.amostras), som.taxa, float(abs(som.amostras).max()) < 1), (JANELA * TAXA, TAXA, True))

    async def test_pelo_painel(self):
        pedidos = []

        async def teste(nome):
            pedidos.append(nome)
            return True, "Respondeu"
        painel = Painel(self.banco, self.canal, self.pasta, chaves=self.chaves, testar=teste)
        async with TestClient(TestServer(criar(self.banco, self.canal, Servicos([], []), self.pasta / "capas", painel=painel))) as site:
            async def pede(caminho, **d):
                r = await site.post(API + caminho, json=d, headers={"X-Meddle-Groove": "1"})
                return r.status, await r.json()
            await pede("/entrar", senha="senha de teste")
            self.assertEqual([(await pede(f"/servico/{n}", ligado=False))[0] for n in (*PODEM, "biblioteca", "outro")], [200] * len(PODEM) + [404, 404])
            self.assertEqual((await (await site.get("/saude")).json())["desligados"], sorted(PODEM))
            self.assertEqual((await pede("/servico/shazam/testar"))[0], 409)
            self.assertEqual((await pede("/servico/biblioteca/testar"), pedidos), ((200, {"ok": True, "diz": "Respondeu"}), ["biblioteca"]))
            self.assertEqual((await pede("/servico/shazam", ligado=True))[0], 200)
            self.assertNotIn("shazam", Chaves(self.pasta / "d.json").desligados)
