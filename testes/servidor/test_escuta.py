import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np

from servidor import banco as mod_banco
from servidor.banco import Banco
from servidor.canal import Canal
from servidor.escuta import Escuta
from servidor.ouvido import BLOCO, TAXA, Ouvido, variacao, volume
from servidor.servicos import EmPausa, Resultado, Servicos
from servidor.servicos.shazam import Shazam, _ler
from shazamio.exceptions import RateLimited

INICIO = 1_800_000_000.0
G = np.random.default_rng(7)


def musica(segundos):
    """Som que muda de volume a cada 0,1 s, como música."""
    x = G.standard_normal(int(segundos * TAXA)).astype(np.float32) * 0.1
    return x * np.repeat(G.uniform(0.2, 1.5, len(x) // BLOCO + 1), BLOCO)[:len(x)]


def ventilador(segundos, nivel=0.1):
    return G.standard_normal(int(segundos * TAXA)).astype(np.float32) * nivel


def silencio(segundos):
    return ventilador(segundos, 0.0005)


class Gabarito:
    """Um serviço falso que responde o que o teste mandar, de acordo com a hora do som."""
    nome, ritmo = "falso", 30

    def __init__(self, responde):
        self.responde, self.horas = responde, []

    async def reconhecer(self, som):
        self.horas.append(som.comeco - INICIO)
        r = self.responde(som.comeco - INICIO)
        if isinstance(r, Exception):
            raise r
        return r and Resultado("falso", r[1], 1.0, titulo=r[0], artista="Banda")


class Base(unittest.IsolatedAsyncioTestCase):
    def montar(self, responde):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.banco, self.canal, self.ouvido, self.mic = Banco(Path(t.name) / "m.db"), Canal(), Ouvido(), True
        self.addCleanup(self.banco.fechar)
        self.servico, self.hora, self.telas = Gabarito(responde), INICIO, []
        self.escuta = Escuta(self.ouvido, Servicos([self.servico], ["falso"], relogio=lambda: self.hora), self.banco, self.canal, microfone=lambda: self.mic)

    async def tocar(self, *sons):
        for n, bloco in enumerate(np.split(x := np.concatenate(sons), range(BLOCO, len(x), BLOCO))):
            self.hora += len(bloco) / TAXA
            self.ouvido.receber(bloco, self.hora)
            if n % 10 == 9:
                await self.escuta.passo()
                e = self.canal.estado["estado"]
                if not self.telas or self.telas[-1] != e:
                    self.telas.append(e)

    def historico(self):
        return [(self.banco.musica(h["musica_id"])["titulo"], round(h["tocou"])) for h in self.banco.c.execute("SELECT * FROM historico ORDER BY id")]


class TesteEscuta(Base):
    async def test_reconhece_confere_e_para(self):
        self.montar(lambda t: ("A", t - 5))
        await self.tocar(silencio(5), musica(80), silencio(12))
        self.assertEqual(self.telas, ["espera", "ouvindo", "tocando", "espera"])
        self.assertEqual(len(self.servico.horas), 3)
        self.assertLess(self.servico.horas[0], 6.1)
        self.assertTrue(all(b - a >= 30 for a, b in zip(self.servico.horas, self.servico.horas[1:])))
        (titulo, tocou), = self.historico()
        self.assertEqual(titulo, "A")
        self.assertAlmostEqual(tocou, 80, delta=11)

    async def test_silencio_e_ventilador_nao_consultam(self):
        self.montar(lambda t: ("A", t))
        await self.tocar(silencio(60), ventilador(60))
        self.assertEqual(self.servico.horas, [])

    async def test_barulhos_soltos_nao_consultam(self):
        self.montar(lambda t: ("A", t))
        await self.tocar(*[p for _ in range(60) for p in (musica(0.3), silencio(0.7))])
        self.assertEqual(self.servico.horas, [])

    async def test_barulhinhos_depois_da_musica_nao_a_seguram_na_tela(self):
        self.montar(lambda t: ("A", t))
        await self.tocar(musica(60), *[p for _ in range(8) for p in (silencio(4.7), musica(0.3))])
        self.assertEqual(self.telas[-1], "espera")
        self.assertLess(self.historico()[0][1], 75)

    async def test_biblioteca_insiste_sem_incomodar_o_shazam(self):
        self.montar(lambda t: ("A", t) if t > 4 else None)      # não reconhece a introdução
        self.servico.nome, self.servico.ritmo = "biblioteca", 0
        shazam = Gabarito(lambda t: OSError("sem rede"))
        shazam.nome = "shazam"
        self.escuta.servicos = Servicos([self.servico, shazam], ["biblioteca", "shazam"], relogio=lambda: self.hora)
        await self.tocar(musica(24))
        self.assertEqual((self.telas[-1], len(shazam.horas)), ("tocando", 1))

    async def test_som_misterioso_nao_cansa_a_biblioteca(self):
        self.montar(lambda t: None)
        self.servico.nome, self.servico.ritmo = "biblioteca", 0
        self.escuta.servicos = Servicos([self.servico], ["biblioteca"], relogio=lambda: self.hora)
        await self.tocar(musica(600))
        self.assertEqual(self.telas[-1], "desconhecida")
        self.assertLessEqual(len(self.servico.horas), 13)

    async def test_som_misterioso_consulta_consulta_cada_vez_menos(self):
        self.montar(lambda t: None)
        await self.tocar(musica(900))
        self.assertEqual(self.telas[-1], "desconhecida")
        self.assertLessEqual(len(self.servico.horas), 7)
        await self.tocar(silencio(3), musica(14))   # pausa: pode ser outra faixa
        self.assertGreater(self.servico.horas[-1], 902)

    async def test_troca_de_faixa(self):
        self.montar(lambda t: ("A", t) if t < 60 else ("B", t - 62))
        await self.tocar(musica(60), silencio(2), musica(60), silencio(12))
        self.assertEqual([h[0] for h in self.historico()], ["A", "B"])
        self.assertLess(self.servico.horas[2], 77)

    async def test_faixa_seguinte_desconhecida_tira_a_letra_velha(self):
        self.montar(lambda t: ("A", t) if t < 60 else None)
        await self.tocar(musica(60), silencio(2), musica(35))
        self.assertNotEqual(self.canal.estado["estado"], "tocando")

    async def test_uma_falha_no_meio_nao_tira_a_musica(self):
        self.montar(lambda t: None if 20 < t < 50 else ("A", t))
        await self.tocar(musica(100))
        self.assertEqual((self.telas[-1], len(self.historico())), ("tocando", 1))

    async def test_salto_so_vale_confirmado(self):
        self.montar(lambda t: ("A", t + (40 if 20 < t < 50 else 0)))   # refrão repetido engana uma vez
        await self.tocar(musica(100))
        self.assertAlmostEqual(self.canal.posicao["posicao"] - (self.canal.posicao["medida_em"] - INICIO), 0, delta=0.01)
        self.montar(lambda t: ("A", t + (40 if t > 20 else 0)))        # a agulha pulou de verdade
        await self.tocar(musica(100))
        self.assertAlmostEqual(self.canal.posicao["posicao"] - (self.canal.posicao["medida_em"] - INICIO), 40, delta=0.01)

    async def test_o_dono_diz_que_comecou(self):
        """Ninguém conhece a música, e ela tem uma parada de 1,5 s no meio. O aviso chega um pouco antes do som."""
        class Guarda:
            trechos = []
            aprender = trechos.append
        self.montar(lambda t: None)
        self.escuta.aprendiz = Guarda
        id_ = self.banco.achar_ou_criar(Resultado("dono", 0, titulo="Cabeçalho", artista="Banda"))
        await self.tocar(silencio(5))
        self.assertTrue(self.escuta.comecou(id_))
        await self.tocar(silencio(1.5), musica(60), silencio(1.7), musica(60))
        self.assertEqual((self.telas[-1], self.canal.estado["musica_id"]), ("tocando", str(id_)))
        self.assertAlmostEqual(self.canal.posicao["medida_em"] - self.canal.posicao["posicao"] - INICIO, 6.5, delta=0.2)
        await self.tocar(silencio(12))
        (titulo, tocou), = self.historico()
        self.assertEqual((self.telas[-1], titulo), ("espera", "Cabeçalho"))
        self.assertAlmostEqual(tocou, 122, delta=11)
        t, = Guarda.trechos
        self.assertTrue(t.refazer)
        self.assertAlmostEqual(t.posicao, 0, delta=0.2)
        self.assertAlmostEqual(len(t.amostras) / TAXA, 121.7, delta=0.5)

    async def test_depois_da_musica_do_dono_vem_outra(self):
        self.montar(lambda t: None)
        id_ = self.banco.achar_ou_criar(Resultado("dono", 0, titulo="A", artista="Banda"))
        guardados = []
        self.escuta.aprendiz = type("G", (), {"aprender": staticmethod(guardados.append)})
        await self.tocar(musica(30))
        self.escuta.comecou(id_)                                  # já havia som antes: vale a hora do aviso
        await self.tocar(musica(60), silencio(3), musica(40))
        self.assertNotEqual(self.canal.estado["estado"], "tocando")
        self.assertAlmostEqual(len(guardados[0].amostras) / TAXA, 60, delta=1)

    async def test_barulho_entre_o_aviso_e_o_play(self):
        for quieto in (3, 11):
            self.montar(lambda t: None)
            id_ = self.banco.achar_ou_criar(Resultado("dono", 0, titulo="A", artista="Banda"))
            await self.tocar(silencio(5))
            self.escuta.comecou(id_)
            await self.tocar(musica(3), silencio(quieto), musica(40))
            self.assertEqual(self.canal.estado["estado"], "tocando")
            self.assertAlmostEqual(self.canal.posicao["medida_em"] - self.canal.posicao["posicao"] - INICIO, 8 + quieto, delta=0.2)

    async def test_so_som_alto_troca_o_que_ja_se_sabia(self):
        class NaoSabe:
            nome = "biblioteca"

            async def reconhecer(self, som):
                return None
        for corte, troca in ((-45.0, True), (-24.5, False)):       # o mesmo som, longe e perto do corte
            self.montar(lambda t: ("A", t))
            guardados = []
            self.escuta = Escuta(self.ouvido, Servicos([NaoSabe(), self.servico], ["biblioteca", "falso"], relogio=lambda: self.hora), self.banco, self.canal,
                                 volume_minimo=corte, aprendiz=type("G", (), {"aprender": staticmethod(guardados.append)}))
            self.banco.criar_impressao(200, self.banco.criar_musica("A", "Banda"))
            await self.tocar(musica(100), silencio(12))
            self.assertEqual([g.refazer for g in guardados], [troca])

    async def test_ouvir_de_novo_a_mesma_musica(self):
        self.montar(lambda t: ("A", t))
        await self.tocar(musica(40))
        self.assertTrue(self.escuta.ouvir_de_novo())
        self.assertEqual(self.canal.estado["estado"], "procurando")
        consultas = len(self.servico.horas)
        await self.tocar(musica(2))                               # pergunta na hora, com o que já ouviu
        self.assertEqual((len(self.servico.horas), self.canal.estado["estado"]), (consultas + 1, "tocando"))
        self.escuta.ouvir_de_novo()                               # apertar várias vezes seguidas não repete
        self.assertEqual(self.canal.estado["estado"], "tocando")
        await self.tocar(musica(20), silencio(12))
        self.assertEqual([h[0] for h in self.historico()], ["A"])

    async def test_ouvir_de_novo_quando_estava_errado_ou_desconhecida(self):
        certa = []
        self.montar(lambda t: certa and ("B", t) or ("A", t))
        aprendidos = []
        self.escuta.aprendiz = type("G", (), {"aprender": staticmethod(aprendidos.append)})
        await self.tocar(musica(50))
        certa.append(1)
        self.escuta.ouvir_de_novo()
        await self.tocar(musica(2))
        self.assertEqual((self.canal.musica["titulo"], aprendidos), ("B", []))       # o nome errado não ensina nada
        certa.clear()
        self.montar(lambda t: ("C", t) if certa else None)
        await self.tocar(musica(200))
        self.assertEqual(self.canal.estado["estado"], "desconhecida")
        certa.append(1)
        self.escuta.ouvir_de_novo()
        await self.tocar(musica(2))
        self.assertEqual(self.canal.estado["estado"], "tocando")

    async def test_nao_e_essa_e_outro_servico_sabe(self):
        """A biblioteca se engana: sem a recusa, ela responderia de novo e o seguinte nunca seria consultado."""
        self.montar(lambda t: ("B", t))
        a = self.banco.achar_ou_criar(Resultado("x", 0, titulo="A", artista="Banda"))
        errada, boa = self.banco.criar_impressao(60, a), self.banco.criar_impressao(60, a, inicio=100)
        casa = type("C", (), {"nome": "biblioteca"})()

        async def reconhecer(som):
            return Resultado("biblioteca", som.comeco - INICIO, 1.0, musica_id=a, impressao=errada)
        casa.reconhecer = reconhecer
        self.escuta.servicos = Servicos([casa, self.servico], ["biblioteca", "falso"], relogio=lambda: self.hora)
        await self.tocar(musica(20))
        self.assertEqual(self.canal.musica["titulo"], "A")
        self.assertFalse(self.escuta.nao_e(a + 1))                # a tela mostrava outra
        self.assertTrue(self.escuta.nao_e(a))
        self.assertEqual(self.canal.estado["estado"], "procurando")
        await self.tocar(musica(60), silencio(12))
        self.assertEqual([h[0] for h in self.historico()], ["B"])
        self.assertIsNotNone(self.banco.musica(a))                # já existia antes: continua na biblioteca
        self.assertEqual((self.banco.impressao(errada), self.banco.impressao(boa)["musica_id"]), (None, a))

    async def test_nao_e_essa_e_ninguem_sabe(self):
        self.montar(lambda t: ("A", t))
        aprendidos = []
        self.escuta.aprendiz = type("G", (), {"aprender": staticmethod(aprendidos.append)})
        await self.tocar(musica(50))
        self.assertTrue(self.escuta.nao_e(int(self.canal.musica["id"])))
        self.assertFalse(self.escuta.nao_e(1))                    # segundo pedido seguido
        await self.tocar(musica(100))
        self.assertEqual((self.canal.estado["estado"], aprendidos, self.historico()), ("desconhecida", [], []))
        self.assertEqual(self.banco.c.execute("SELECT count(*) FROM musica").fetchone()[0], 0)      # só existia por engano
        await self.tocar(silencio(15), musica(30))                # noutra hora, "A" pode ser ela mesmo
        self.assertEqual(self.canal.estado["estado"], "tocando")

    async def test_nao_e_essa_enquanto_a_resposta_vem(self):
        self.montar(lambda t: ("A", t))
        await self.tocar(musica(40))
        id_, responde = int(self.canal.musica["id"]), self.servico.responde

        def aperta(t):
            self.servico.responde = responde
            self.escuta.nao_e(id_)
            return "A", t
        self.servico.responde = aperta
        await self.tocar(musica(60))
        self.assertNotEqual(self.canal.estado["estado"], "tocando")

    async def test_nao_e_essa_desfaz_o_que_ja_foi_aprendido(self):
        self.montar(lambda t: ("A", t + (300 if t > 100 else 0)))         # a agulha pulou: o primeiro pedaço já foi aprendido
        aprendidos = []
        self.escuta.aprendiz = type("G", (), {"aprender": staticmethod(aprendidos.append)})
        await self.tocar(musica(220))
        id_ = int(self.canal.musica["id"])
        t, = aprendidos
        t.feitas.append(self.banco.criar_impressao(90, id_))
        self.escuta.ouvir_de_novo()                               # antes o dono pediu para ouvir de novo, e veio a mesma
        await self.tocar(musica(2))
        self.assertEqual(self.canal.estado["estado"], "tocando")
        self.escuta.nao_e(id_)
        self.assertFalse(t.vale)
        self.assertEqual([self.banco.c.execute(f"SELECT count(*) FROM {x}").fetchone()[0] for x in ("impressao", "historico", "musica")], [0, 0, 0])

    async def test_ouvir_de_novo_sem_som_nem_microfone(self):
        self.montar(lambda t: None)
        self.assertFalse(self.escuta.ouvir_de_novo())
        await self.tocar(silencio(15))
        self.assertTrue(self.escuta.ouvir_de_novo())
        await self.tocar(silencio(3))
        self.assertEqual(self.canal.estado["estado"], "espera")

    async def test_aviso_do_dono_vence_se_nada_tocar(self):
        self.montar(lambda t: None)
        id_ = self.banco.achar_ou_criar(Resultado("dono", 0, titulo="A", artista="Banda"))
        await self.tocar(silencio(5))
        self.escuta.comecou(id_)
        await self.tocar(silencio(25), musica(20))
        self.assertNotIn("tocando", self.telas)

    async def test_sem_internet_nao_diz_que_e_desconhecida(self):
        self.montar(lambda t: OSError("sem rede"))
        with self.assertLogs("servidor.servicos", "WARNING"):
            await self.tocar(musica(200))
        self.assertEqual(self.telas[-1], "procurando")

    async def test_bloqueio_para_de_perguntar(self):
        self.montar(lambda t: EmPausa(900))
        await self.tocar(musica(300))
        self.assertEqual(len(self.servico.horas), 1)

    async def test_microfone_caiu(self):
        self.montar(lambda t: ("A", t))
        await self.tocar(musica(20))
        self.mic = False
        await self.escuta.passo()
        self.assertEqual((self.canal.estado["estado"], self.canal.estado["microfone"]), ("espera", False))


class TesteOuvido(unittest.TestCase):
    def test_hora_certa_com_blocos_em_solucos(self):
        o = Ouvido(40)
        for n in range(1, 601):
            o.receber(np.zeros(BLOCO, np.float32), INICIO + n * 0.1 + G.choice([0, 0.02, 0.15]))
        self.assertAlmostEqual(o.agora, INICIO + 60, delta=0.03)
        self.assertEqual((len(o.ultimos(12).amostras), len(o.ultimos(99).amostras)), (12 * TAXA, 40 * TAXA))
        self.assertAlmostEqual(o.ultimos(12).comeco, INICIO + 48, delta=0.03)

    def test_buraco_nao_junta_pedacos(self):
        o = Ouvido()
        for hora in (INICIO, INICIO + 0.1, INICIO + 60):
            o.receber(np.zeros(BLOCO, np.float32), hora)
        self.assertEqual(len(o.ultimos(40).amostras), BLOCO)

    def test_medidas(self):
        self.assertLess(variacao(ventilador(12)), 1.8)
        self.assertGreater(variacao(musica(12)), 2.2)
        self.assertAlmostEqual(volume(ventilador(1)), -20, delta=0.5)


class TesteShazam(unittest.IsolatedAsyncioTestCase):
    async def test_429_vira_pausa_cada_vez_maior(self):
        class Bloqueado:
            async def recognize(self, _): raise RateLimited("429")
        s, o = Shazam(Bloqueado()), Ouvido()
        o.receber(np.zeros(12 * TAXA, np.float32), INICIO)
        for esperado in (900, 1800):
            with self.assertRaises(EmPausa) as e:
                await s.reconhecer(o.ultimos(12))
            self.assertEqual(e.exception.segundos, esperado)

    def test_ler_resposta(self):
        self.assertIsNone(_ler({"matches": []}))
        r = _ler({"matches": [{"offset": 44.0, "timeskew": 0.02}], "track": {"title": "T", "subtitle": "A", "isrc": "X", "sections": [
            {"metadata": [{"title": "Álbum", "text": "D"}, {"title": "Lançamento", "text": "2025"}]}], "images": {"coverart": "u"}}})
        self.assertEqual((r.posicao, r.velocidade, r.disco, r.ano, r.isrc, r.capa_url), (44.0, 1.02, "D", 2025, "X", "u"))


class TesteBancoDaEscuta(unittest.TestCase):
    def test_banco_da_versao_anterior_ganha_o_que_falta(self):
        with tempfile.TemporaryDirectory() as t:
            c = sqlite3.connect(Path(t) / "m.db")
            c.executescript(mod_banco.MIGRACOES[0] + "PRAGMA user_version = 1;"
                            "INSERT INTO musica (titulo, artista, nome_origem, criada_em) VALUES ('Velha', 'B', 'auto', 0);")
            c.close()
            b = Banco(Path(t) / "m.db")
            self.assertEqual((b.musica(1)["titulo"], b.musica(1)["disco"]), ("Velha", None))
            b.fechar()

    def test_nao_repete_musica(self):
        with tempfile.TemporaryDirectory() as t:
            b = Banco(Path(t) / "m.db")
            a = b.achar_ou_criar(Resultado("s", 0, titulo="Bug", artista="Fontaines D.C.", isrc="X1", disco="Romance"))
            b.renomear(a, "Nome do dono", "Fontaines", "dono")
            self.assertEqual(b.achar_ou_criar(Resultado("s", 0, titulo="Bug", artista="Fontaines D.C.", isrc="X1")), a)
            self.assertEqual(b.achar_ou_criar(Resultado("s", 0, titulo="nome do dono ", artista="FONTAINES")), a)
            self.assertNotEqual(b.achar_ou_criar(Resultado("s", 0, titulo="Outra", artista="Fontaines", isrc="X2")), a)
            self.assertEqual(b.mensagem_musica(a)["disco"], "Romance")
            b.fechar()


if __name__ == "__main__":
    unittest.main()
