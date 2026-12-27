import json
import tempfile
import unittest
from pathlib import Path

from servidor.banco import Banco
from servidor.busca import DE_NOVO, LRCLIB, Busca
from servidor.canal import Canal
from servidor.letras import escolher, ler_lrc
from servidor.servicos import Resultado

LRC = "[ar:Banda]\n[00:10.00] primeira linha\n[00:14.50] <00:14.50> segunda <00:15.00> linha\n[00:18.00]\n[00:40.00] terceira linha\n[01:20.00] depois do solo\n"
CAPA = "https://is1-ssl.mzstatic.com/image/x/400x400cc.jpg"


def versao(id=1, titulo="Bug", artista="Fontaines D.C.", disco="Romance", dura=182.0, lrc=LRC, texto="a\n\nb", inst=False):
    return dict(id=id, trackName=titulo, artistName=artista, albumName=disco, duration=dura, instrumental=inst, plainLyrics=texto, syncedLyrics=lrc)


class TesteLetras(unittest.TestCase):
    def test_fim_dos_versos(self):
        v = ler_lrc(LRC, 90.0)
        self.assertEqual([x["original"] for x in v], ["primeira linha", "segunda linha", "terceira linha", "depois do solo"])
        self.assertEqual([x["fim"] for x in v[:2]], [14.5, 18.0])      # o verso seguinte e a linha vazia
        self.assertLess(v[2]["fim"], 50)                               # solo de 40 s sem linha vazia
        self.assertTrue(84 <= v[3]["fim"] <= 90)                       # último
        self.assertTrue(all(x["fim"] > x["inicio"] for x in v))

    def test_verso_repetido_na_mesma_linha_e_texto_sem_tempo(self):
        self.assertEqual([x["inicio"] for x in ler_lrc("[00:05.00][01:05.5] refrao\n")], [5.0, 65.5])
        self.assertEqual(ler_lrc("so texto\noutro"), [])

    def test_escolhe_a_gravacao_certa(self):
        todas = [versao(1, disco="Live at TRNSMT 2025", dura=254), versao(2, dura=15), versao(3, disco="Videos", dura=205), versao(4, disco="Songs"),
                 versao(5, artista="FONTAINES D․C․", dura=181), versao(6, dura=183), versao(7, titulo="Bug Life"), versao(8, artista="Outra"), versao(9, lrc=None)]
        self.assertEqual(escolher(todas, "Bug", "Fontaines D.C.", "Romance")["id"], 5)
        self.assertEqual(escolher(todas, "Bug (Live)", "Fontaines D.C.", None)["id"], 1)
        self.assertEqual(escolher(todas, "Bug", "Fontaines D.C.", "Romance", duracao=205)["id"], 3)
        self.assertIsNone(escolher(todas, "Romance", "Fontaines D.C."))
        self.assertEqual(escolher([versao(1, titulo="Ação")], "acao (Remastered 2011)", "Fontaines D.C.")["id"], 1)


class TesteBusca(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta, self.canal, self.hora, self.pedidos = Path(t.name), Canal(), 1e9, []
        self.banco = Banco(self.pasta / "m.db")
        self.addCleanup(self.banco.fechar)
        self.r = Resultado("shazam", 0, titulo="Bug", artista="Fontaines D.C.", disco="Romance", capa_url=CAPA)
        self.m = self.banco.achar_ou_criar(self.r)
        self.respostas = {"capa": (200, b"\xff\xd8\xff" + b"x" * 100), "letra": (200, json.dumps([versao()]).encode())}

        async def pegar(url, parametros=None):
            self.pedidos.append(url)
            r = self.respostas["letra" if url == LRCLIB else "capa"]
            if isinstance(r, Exception):
                raise r
            return r
        self.busca = Busca(self.banco, self.canal, self.pasta, pegar, lambda: self.hora, intervalo=0)
        self.canal.tocar(self.banco.mensagem_musica(self.m), 0, self.hora)

    async def test_completa_e_avisa_a_tela(self):
        await self.busca.pedir(self.m, self.r)
        m = self.canal.musica
        self.assertEqual((m["capa"], m["letra"]["situacao"], len(m["letra"]["versos"]), m["duracao"]), (f"/capas/{self.m}.jpg", "sincronizada", 4, 182.0))
        self.assertTrue((self.pasta / f"{self.m}.jpg").exists())
        self.assertIn(CAPA.replace("400x400", "1000x1000"), self.pedidos)
        self.assertIsNone(self.busca.pedir(self.m, self.r))       # não pede de novo

    async def test_saude_dos_sites(self):
        def estado():
            return {s["nome"]: (s["estado"], s["desde"]) for s in self.busca.saude()}
        self.assertEqual(estado(), {"lrclib": (None, None), "itunes": (None, None)})
        await self.busca.letra_de("Bug", "Fontaines D.C.")
        self.assertEqual(estado()["lrclib"], ("ok", self.hora))
        self.respostas["letra"], self.respostas["capa"] = (429, b""), OSError("sem rede")
        quando, self.hora = self.hora, self.hora + 50
        for chamada in (self.busca.letra_de("Bug", "X"), self.busca.sugestoes("x")):
            with self.assertRaises(OSError):
                await chamada
        self.assertEqual(estado(), {"lrclib": ("pausa", quando + 50), "itunes": ("falha", quando + 50)})

    async def test_sem_internet_tenta_outra_vez(self):
        certas, self.respostas = self.respostas, dict.fromkeys(self.respostas, OSError("sem rede"))
        with self.assertLogs("servidor.busca", "WARNING"):
            await self.busca.pedir(self.m, self.r)
        self.respostas = certas
        await self.busca.pedir(self.m, self.r)
        self.assertEqual(self.canal.musica["letra"]["situacao"], "sincronizada")

    async def test_letra_que_nao_existe_espera_uma_semana(self):
        self.respostas["letra"] = (200, b"[]")
        await self.busca.pedir(self.m, self.r)
        self.assertIsNone(self.busca.pedir(self.m, self.r))
        self.hora += DE_NOVO + 1
        self.assertIsNotNone(t := self.busca.pedir(self.m, self.r))
        await t

    async def test_sem_tempo_e_instrumental(self):
        for v, esperado in ((versao(lrc=None), "sem_tempo"), (versao(lrc=None, texto=None, inst=True), "instrumental")):
            m = self.banco.criar_musica("Bug", "Fontaines D.C.")
            self.respostas["letra"] = (200, json.dumps([v]).encode())
            await self.busca.pedir(m, self.r)
            self.assertEqual(self.banco.musica(m)["letra"], esperado)

    async def test_nao_mexe_na_letra_do_dono(self):
        self.banco.salvar_letra(self.m, "sem_tempo", [{"original": "do dono"}], "dono")
        await self.busca.pedir(self.m, self.r)
        self.assertNotIn(LRCLIB, self.pedidos)

    async def test_capa_estranha_e_recusada(self):
        self.respostas["capa"] = (200, b"<html>")
        with self.assertLogs("servidor.busca", "WARNING"):
            await self.busca.pedir(self.m, self.r)
        self.r.capa_url = "https://exemplo.org/400x400.jpg"
        with self.assertLogs("servidor.busca", "WARNING"):
            await self.busca.pedir(self.m, self.r)
        self.assertIsNone(self.banco.musica(self.m)["capa"])
        self.assertEqual(list(self.pasta.glob("*.jpg*")), [])


if __name__ == "__main__":
    unittest.main()
