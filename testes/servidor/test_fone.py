"""O modo fone: o que o ajudante conta do Spotify aparece só na tela que pediu, sem mexer na sala."""
import asyncio
import json
import logging
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import aiohttp
import numpy as np
from aiohttp.test_utils import TestServer

from servidor import assinatura, fone
from servidor.ajudante import Ajudante
from servidor.banco import Banco
from servidor.canal import Canal
from servidor.celular import Celular
from servidor.fila import TRADUCAO, Fila
from servidor.madrugada import Madrugada
from servidor.ouvido import TAXA, Ouvido
from servidor.servicos import Resultado, Servicos
from servidor.spotify import FONE, Spotify
from servidor.web import criar


class BuscaFalsa:
    def __init__(self):
        self.pedidas, self.demora = [], 0

    def pedir(self, id_, r):
        self.pedidas.append(id_)

    async def capa_de(self, titulo, artista):
        await asyncio.sleep(self.demora)
        return None, None, 1971

    def saude(self):
        return []


class TesteFone(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.pasta, self.hora = Path(t.name), 1000.0
        self.banco, self.sala, self.busca = Banco(self.pasta / "m.db"), Canal(), BuscaFalsa()
        self.addCleanup(self.banco.fechar)
        noite = Madrugada(self.pasta / "madrugada.json", 2, 6, {TRADUCAO: 0}, 30, relogio=lambda: datetime(2026, 12, 28, 15).timestamp())
        self.fila = Fila(self.banco, self.sala, self.pasta, olhar=0.01, madrugada=noite)
        self.fone = fone.Fone(self.banco, self.sala, self.busca, self.fila, relogio=lambda: self.hora)
        self.site = TestServer(criar(self.banco, self.sala, Servicos([], []), self.pasta / "capas", fila=self.fila, fone=self.fone, sinal=0.05))
        await self.site.start_server()
        self.addAsyncCleanup(self.site.close)
        self.sessao = aiohttp.ClientSession()
        self.addAsyncCleanup(self.sessao.close)

    def abrir(self):
        """Uma tela em modo fone, sem passar pela rede."""
        self.fone.canal._telas.add(asyncio.Queue(maxsize=500))

    def toca(self, titulo="Echoes", artista="Pink Floyd", posicao=10.0, tocando=True, duracao=200.0, disco="Meddle"):
        self.fone.chegou({"titulo": titulo, "artista": artista, "disco": disco, "duracao": duracao, "posicao": posicao, "tocando": tocando})

    def passa(self, segundos):
        self.hora += segundos
        self.fone.olhar()

    async def ate(self, algo):
        for _ in range(300):
            if algo():
                return
            await asyncio.sleep(0.01)
        self.fail("demorou")

    def musicas(self):
        return self.banco.c.execute("SELECT count(*) FROM musica").fetchone()[0]

    async def test_conhecida_aparece_na_hora_e_so_no_fone(self):
        m = self.banco.criar_musica("Echoes", "Pink Floyd")
        self.abrir()
        self.sala.mudar_estado("ouvindo", True)
        self.toca()
        self.assertEqual((self.fone.canal.estado["estado"], self.fone.canal.musica["id"], self.fone.canal.posicao["posicao"]), ("tocando", str(m), 10.0))
        self.assertEqual((self.sala.estado["estado"], self.sala.musica), ("ouvindo", None))
        self.assertEqual(self.busca.pedidas, [m])

    async def test_historico_do_fone(self):
        self.banco.criar_musica("Echoes", "Pink Floyd")
        self.banco.criar_musica("Fearless", "Pink Floyd")
        self.banco.criar_sem_nome(1000.0, 90.0, "x.wav")
        self.abrir()

        def linhas():
            return [tuple(h) for h in self.banco.c.execute("SELECT musica_id, inicio, tocou FROM historico WHERE quem = 'fone' ORDER BY id")]
        self.toca()
        self.assertEqual(linhas(), [])                      # pulou antes de firmar: não conta
        self.toca("Fearless")
        self.passa(fone.FIRME)
        self.passa(12)
        self.assertEqual(linhas(), [(2, 1000.0, 15.0)])
        self.fone.canal._telas.clear()
        self.passa(5)
        self.abrir()                                        # recarregou a página
        self.toca("Fearless")
        self.passa(fone.FIRME)
        self.assertEqual(len(linhas()), 1)
        toques = self.banco.toques_perto_de_sem_nome()[0]   # o descobridor usa a sequência da sala, sem o fone
        self.assertEqual([t["titulo"] for t in toques], [None])
        self.assertEqual({m["id"] for m in self.banco.sem_codigo()}, {1, 2})

    async def test_painel_aberto_espia_sem_ligar_o_modo(self):
        r = await self.sessao.get(self.site.make_url("/fone/eventos?painel=1"))
        await r.content.readline()
        self.assertEqual((self.fone.canal.telas, len(self.fone.canal._telas)), (0, 1))
        self.toca()
        self.passa(10)
        self.assertEqual(self.musicas(), 0)
        r.close()

    async def test_celular_no_fone_nao_ouve_a_sala(self):
        ouvido = Ouvido()
        c, som = Celular(ouvido, no_fone=self.fone.tem), np.full(TAXA, 1000, "<i2").tobytes()
        c._chegou(som, "1.1.1.1")
        self.fone.entrou("2.2.2.2")              # outro aparelho no fone: não muda nada
        c._chegou(som, "1.1.1.1")
        self.assertEqual((c.manda, len(ouvido.ultimos(60).amostras)), (True, 2 * TAXA))
        self.fone.entrou("1.1.1.1")
        c._chegou(som, "1.1.1.1")
        self.assertEqual((c.manda, c.pausado, c._esperada, len(ouvido.ultimos(60).amostras)), (False, True, 3 * TAXA, 2 * TAXA))
        self.fone.saiu("1.1.1.1")                # recarregou a página: continua em pausa
        c._chegou(som, "1.1.1.1")
        self.assertFalse(c.manda)
        self.hora += fone.SAIU
        c._chegou(som, "1.1.1.1")
        self.assertEqual((c.manda, c._esperada, len(ouvido.ultimos(60).amostras)), (True, 5 * TAXA, TAXA))      # sem juntar com o de antes

    async def test_so_a_tela_no_fone_pausa_e_o_painel_nao(self):
        painel = await self.sessao.get(self.site.make_url("/fone/eventos?painel=1"))
        await painel.content.readline()
        self.assertFalse(self.fone.tem("127.0.0.1"))
        r = await self.sessao.get(self.site.make_url("/fone/eventos"))
        await r.content.readline()
        self.assertTrue(self.fone.tem("127.0.0.1"))
        r.close()
        await self.ate(lambda: self.fone._aparelhos["127.0.0.1"] == 0)
        painel.close()

    async def test_sem_tela_no_fone_nada_entra(self):
        self.toca()
        self.passa(10)
        await asyncio.sleep(0.02)
        self.assertEqual((self.musicas(), self.busca.pedidas, self.fone.canal.estado["estado"]), (0, [], "espera"))
        self.abrir()                             # ligou o modo com a música já tocando: não precisa esperar outro aviso
        self.fone.olhar()
        self.assertEqual(self.fone.canal.estado["estado"], "procurando")

    async def test_nova_entra_depois_de_firmar(self):
        self.abrir()
        for pulada in "ABC":
            self.toca(pulada)
            self.passa(1)
        self.toca("Echoes")
        self.assertEqual((self.fone.canal.estado["estado"], self.fone.canal.estado["microfone"]), ("procurando", True))
        self.passa(fone.FIRME)
        await self.ate(lambda: self.fone.canal.musica)
        m = self.banco.musica(1)
        self.assertEqual((self.musicas(), m["titulo"], m["artista"], m["disco"], m["duracao"], m["ano"]), (1, "Echoes", "Pink Floyd", "Meddle", 200.0, 1971))
        self.assertEqual(self.busca.pedidas, [1])

    async def test_trocou_enquanto_a_capa_vinha(self):
        self.abrir()
        self.busca.demora = 0.05
        self.toca("A")
        self.passa(fone.FIRME)
        await asyncio.sleep(0.01)
        self.toca("B")
        await asyncio.sleep(0.1)
        self.assertEqual(self.musicas(), 0)

    async def test_outra_grafia_e_a_mesma_musica(self):
        a = self.banco.criar_musica("Stay (feat. Mikky Ekko)", "Rihanna")
        b = self.banco.criar_musica("Under Pressure", "Queen & David Bowie")
        self.abrir()
        for titulo, artista, certa in (("Stay", "Rihanna", a), ("Under Pressure - Remastered 2011", "Queen", b)):
            self.toca(titulo, artista)
            self.assertEqual(self.fone.canal.musica["id"], str(certa))
        self.toca("Under Pressure", "Outra Banda")
        self.assertEqual(self.fone.canal.estado["estado"], "procurando")

    async def test_a_sala_aprende_na_que_veio_do_fone(self):
        def shazam(titulo, artista, isrc):
            return Resultado("shazam", 0.0, titulo=titulo, artista=artista, isrc=isrc)
        m = self.banco.criar_musica("Stay", "Rihanna")
        r = shazam("Stay (feat. Mikky Ekko)", "Rihanna", "X1")
        self.assertEqual(self.banco.achar_ou_criar(r), m)
        self.assertEqual(self.banco.musica(m)["isrc"], "X1")                    # da próxima vez, vai direto pelo código
        for outra in (shazam("Stay (Live)", "Rihanna", "X2"), shazam("Stay", "Shakespears Sister", "X3")):
            self.assertNotEqual(self.banco.achar_ou_criar(outra), m)
        com_som = self.banco.criar_musica("Creep", "Radiohead", isrc="Y1")
        self.banco.criar_impressao(200, com_som)
        self.assertIsNone(self.banco.achar(shazam("Creep (feat. Alguém)", "Radiohead", "Y2")))      # a folga é só para quem não tem som

    async def test_codigo_do_shazam(self):
        fichas = {"Reaper": [("Reaper", "No Vacation", "R1")], "Mind Fields": [("Mind Fields (Audiotree Live)", "No Vacation", "M9"), ("Life in the Field", "Outra", "L1")],
                  "Repetida": [("Repetida", "No Vacation", "R1")]}
        pedidas, pode = [], [False]

        async def procurar(titulo, artista):
            pedidas.append(titulo)
            if titulo == "Falha":
                raise OSError("caiu")
            return fichas[titulo]
        self.fone.procurar, self.fone.pode = procurar, lambda: pode[0]
        ids = {t: self.banco.criar_musica(t, "No Vacation") for t in ("Falha", "Repetida", "Mind Fields", "Reaper")}
        tocou = self.banco.criar_musica("Da sala", "No Vacation")
        self.banco.tocou(tocou, 1.0, 0, "shazam")
        self.assertEqual((await self.fone.codigo(), pedidas), (fone.PROCURAR, []))      # Shazam em pausa: não pergunta
        pode[0] = True
        self.assertEqual([await self.fone.codigo() for _ in range(5)], [fone.PROCURAR] * 3 + [fone.FALHOU] * 2)      # a que falhou é tentada de novo; as outras, não
        self.assertEqual(await self.fone.codigo(), fone.PROCURAR)                 # falhou duas vezes: não segura as outras
        self.assertEqual(pedidas, ["Reaper", "Mind Fields", "Repetida", "Falha", "Falha"])
        self.assertEqual([self.banco.musica(ids[t])["isrc"] for t in ("Reaper", "Mind Fields", "Repetida")], ["R1", None, None])

    async def test_pausa_segura_a_letra_e_depois_descansa(self):
        self.banco.criar_musica("Echoes", "Pink Floyd")
        self.abrir()
        self.toca(posicao=10)
        antes = self.fone.canal.posicao
        self.hora += 5
        self.toca(posicao=15.1)                  # andou o esperado: nada a avisar
        self.assertIs(self.fone.canal.posicao, antes)
        self.toca(posicao=15.1, tocando=False)
        self.assertEqual((self.fone.canal.posicao["posicao"], self.fone.canal.posicao["velocidade"]), (15.1, 0.0))
        self.hora += 60
        self.toca(posicao=15.1)
        self.assertEqual((self.fone.canal.posicao["posicao"], self.fone.canal.posicao["velocidade"], self.fone.canal.posicao["medida_em"]), (15.1, 1.0, self.hora))
        self.toca(posicao=90)                    # arrastou a barra
        self.assertEqual(self.fone.canal.posicao["posicao"], 90)
        for _ in range(3):
            self.toca(posicao=90, tocando=False)
            self.hora += fone.PAUSA_LONGA / 2 + 1
        self.toca(posicao=90, tocando=False)
        self.assertEqual((self.fone.canal.estado["estado"], self.fone.canal.estado["microfone"]), ("espera", True))

    async def test_pc_sumiu_spotify_fechado_podcast_e_anuncio(self):
        self.banco.criar_musica("Echoes", "Pink Floyd")
        self.abrir()
        self.toca()
        self.passa(fone.SUMIU + 1)
        self.assertEqual((self.fone.canal.estado["estado"], self.fone.canal.estado["microfone"]), ("espera", False))
        for o_que in ({"titulo": "", "artista": "", "tocando": False}, {"duracao": 4000.0, "titulo": "Episódio"}, {"artista": "Spotify", "titulo": "Anúncio"}):
            self.toca()
            self.toca(**o_que)
            self.passa(fone.FIRME)
            self.assertEqual((self.fone.canal.estado["estado"], self.fone.canal.estado["microfone"]), ("espera", True))
        self.assertEqual(self.musicas(), 1)

    async def test_musica_apagada_no_painel(self):
        m = self.banco.criar_musica("Echoes", "Pink Floyd")
        self.abrir()
        self.toca()
        self.banco.apagar_musica(m)
        self.passa(1)
        self.assertEqual(self.fone.canal.estado["estado"], "procurando")

    async def test_traducao_do_fone_sai_de_dia_e_chega_nele(self):
        m = self.banco.criar_musica("Echoes", "Pink Floyd")
        self.banco.salvar_letra(m, "ok", [{"original": "The harbour is asleep", "inicio": 0.0, "fim": 4.0}], "auto")
        self.assertIsNone(self.fila._proxima(so_traducao=True))
        self.abrir()
        self.toca()
        self.assertEqual(self.fila._proxima(so_traducao=True)[1]["id"], m)
        nova = self.banco.mensagem_musica(m) | {"ano": 1999}
        self.sala.atualizar_musica(nova)         # é por aqui que a busca, a fila e o painel avisam
        self.assertEqual((self.fone.canal.musica["ano"], self.sala.musica), (1999, None))

    async def test_do_pc_ate_a_tela(self):
        """Leitor, ajudante, assinatura, servidor e o canal que a página abre."""
        self.fone.relogio = time.time
        self.banco.criar_musica("Echoes", "Pink Floyd")
        linha = json.dumps({"titulo": "Echoes", "artista": "Pink Floyd", "disco": "Meddle", "duracao": 1400, "posicao": 30, "tocando": True})
        leitor = Spotify([sys.executable, "-c", f"import time; print({linha!r}, flush=True); time.sleep(30)"])
        ajudante = Ajudante(str(self.site.make_url("")), assinatura.ler(self.pasta / "chave-do-ajudante.txt"), None, None, spotify=leitor)
        t = asyncio.create_task(ajudante.rodar_sempre())
        try:
            async with self.sessao.get(self.site.make_url("/fone/eventos")) as r:
                tipos = {}
                async with asyncio.timeout(10):
                    async for l in r.content:
                        if l.startswith(b"data:"):
                            m = json.loads(l[5:])
                            tipos[m["tipo"]] = m
                            if m.get("estado") == "tocando":
                                break
            self.assertAlmostEqual(tipos["posicao"]["posicao"], 30, delta=0.5)
            self.assertEqual(self.sala.estado["estado"], "espera")
        finally:
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)

    async def test_sem_assinatura_nao_entra_e_torto_e_recusado(self):
        self.assertEqual((await self.sessao.post(self.site.make_url(FONE), json={"titulo": "X"})).status, 403)
        chave = assinatura.ler(self.pasta / "chave-do-ajudante.txt")
        for n, corpo in enumerate((b"[]", b"x", b'{"posicao": "meia"}')):
            vez = f"{n:032d}"
            c = {assinatura.VEZ: vez, assinatura.ASSINATURA: assinatura.da_pergunta(chave, "POST", FONE, vez, corpo)}
            self.assertEqual((await self.sessao.post(self.site.make_url(FONE), data=corpo, headers=c)).status, 400)

    async def test_desliga_rapido_com_o_fone_aberto(self):
        r = await self.sessao.get(self.site.make_url("/fone/eventos"))
        await r.content.readline()
        comeco = time.monotonic()
        await self.site.close()
        self.assertLess(time.monotonic() - comeco, 2)


class TesteLeitor(unittest.IsolatedAsyncioTestCase):
    async def test_a_posicao_anda_ate_a_hora_de_mandar(self):
        s = Spotify([])
        s._ultimo, s._lido = {"posicao": 10.0, "tocando": True}, time.monotonic() - 3
        self.assertAlmostEqual(s.agora()["posicao"], 13, delta=0.1)
        s._ultimo["tocando"] = False
        self.assertEqual(s.agora()["posicao"], 10.0)

    async def test_leitor_que_cai_e_servidor_que_falha_nao_param_nada(self):
        s, vieram = Spotify([sys.executable, "-c", 'print("{}")'], de_novo=0.01), []

        async def falar(d):
            vieram.append(d)
            raise OSError("sem rede")
        with mock.patch("servidor.spotify.log"):
            t = asyncio.create_task(s.contar(falar))
            for _ in range(500):
                if len(vieram) >= 2:
                    break
                await asyncio.sleep(0.01)
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)
        self.assertGreaterEqual(len(vieram), 2)
