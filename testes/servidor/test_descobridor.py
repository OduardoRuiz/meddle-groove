"""Músicas sem nome: o que a escuta guarda, e o que o descobridor faz depois. Sem internet, sem Whisper e sem microfone."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from servidor import ordem
from servidor.banco import Banco
from servidor.canal import Canal
from servidor.conferir import confere, posicao_inicial, sem_repetir
from servidor.descobridor import Descobridor, gravar
from servidor.escuta import Escuta
from servidor.filtro import parece_musica
from servidor.ouvido import TAXA, Ouvido
from servidor.servicos import Resultado, Servicos
from servidor.servicos.biblioteca import Biblioteca

from .test_biblioteca import PROGRAMA, compor, inteiros
from .test_escuta import INICIO, Base, Gabarito, musica, silencio, ventilador

DITO = [f"verso {n} fala de {a} e depois de {b} na rua {c}" for n, (a, b, c) in enumerate(zip(
    "lua sol mar rio chuva vento fogo terra pedra flor".split(), "casa ponte trem barco carro muro porta sino mesa livro".split(),
    "azul verde longa curta velha nova clara escura alta baixa".split()))]
VERSOS = [dict(original=t, inicio=20.0 + 8 * n, fim=28.0 + 8 * n) for n, t in enumerate(DITO)]


def fala(segundos, semente=5):
    """Chiado em sílabas, com pausas: o jeito da conversa, sem notas."""
    g = np.random.default_rng(semente)
    forma = np.concatenate([np.repeat([g.uniform(0.6, 1), 0.02], [g.integers(1600, 4000), g.integers(1600, 4800)]) for _ in range(int(segundos * 5))])
    n = int(segundos * TAXA)
    return (g.standard_normal(n) * 0.1 * forma[:n]).astype(np.float32)


class Anotador:
    def __init__(self):
        self.guardados = []

    def guardar(self, amostras, hora, anterior, falta_shazam, recusadas):
        self.guardados.append((round(hora - INICIO), round(len(amostras) / TAXA), anterior, falta_shazam))

    def apareceu(self, *_):
        raise AssertionError("não havia pista")


class TesteFiltro(unittest.TestCase):
    def test_na_duvida_e_musica(self):
        self.assertTrue(parece_musica(inteiros(compor(8, 70))))
        self.assertTrue(parece_musica(inteiros(np.concatenate([fala(60), compor(8, 60)]))))
        self.assertFalse(parece_musica(inteiros(fala(70))))
        self.assertFalse(parece_musica(inteiros(ventilador(70))))


class TesteConferir(unittest.TestCase):
    def test_letra_certa_e_errada(self):
        self.assertTrue(confere([" ".join(DITO[2:4])], "\n".join(DITO)))
        self.assertFalse(confere(["uma frase qualquer que não tem nada em comum com a letra"], "\n".join(DITO)))
        self.assertFalse(confere(["verso 1 fala de"], "\n".join(DITO)))      # poucas palavras não bastam

    def test_posicao(self):
        ouvido = [[v["inicio"] - 50.4, v["fim"] - 50.4, v["original"]] for v in VERSOS[5:8]]
        self.assertAlmostEqual(posicao_inicial(ouvido, VERSOS), 50.4, delta=0.1)

    def test_refrao_sozinho_nao_diz_a_posicao(self):
        refrao = [dict(v, original="canta comigo esta canção de novo") for v in VERSOS]
        self.assertIsNone(posicao_inicial([[0.0, 8.0, "canta comigo esta canção de novo"]], refrao))

    def test_corta_repeticao(self):
        self.assertEqual(len(sem_repetir([[0, 1, "Oh yeah"], [1, 2, "oh, yeah"], [2, 3, "fim"]])), 2)


class TesteEscutaGuarda(Base):
    def preparar(self, responde):
        self.montar(responde)
        self.servico.nome = "shazam"
        self.notas = Anotador()
        self.escuta = Escuta(self.ouvido, Servicos([self.servico], ["shazam"], relogio=lambda: self.hora), self.banco, self.canal, descobridor=self.notas)

    def conferir(self, *esperados):
        """Cada esperado: (começo, duração, música anterior, falta o Shazam), com 1 s de folga."""
        self.assertEqual([g[2:] for g in self.notas.guardados], [e[2:] for e in esperados])
        for g, e in zip(self.notas.guardados, esperados):
            self.assertAlmostEqual(g[0], e[0], delta=1)
            self.assertAlmostEqual(g[1], e[1], delta=1)

    async def test_desconhecida_inteira_uma_vez(self):
        self.preparar(lambda t: None)
        await self.tocar(musica(90), silencio(12))
        self.conferir((0, 90, None, False))

    async def test_curta_nao(self):
        self.preparar(lambda t: None)
        await self.tocar(musica(50), silencio(12))
        self.assertEqual(self.notas.guardados, [])

    async def test_parada_no_meio_nao_perde_a_musica(self):
        self.preparar(lambda t: None)
        await self.tocar(musica(40), silencio(3), musica(50), silencio(12))
        self.conferir((0, 93, None, False))

    async def test_pausa_curta_depois_de_um_minuto_nao_divide(self):
        self.preparar(lambda t: None)
        await self.tocar(musica(95), silencio(1.8), musica(92), silencio(12))      # "Cabeçalho", no teste do dono
        self.conferir((0, 189, None, False))

    async def test_duas_faixas_sao_duas(self):
        self.preparar(lambda t: None)
        await self.tocar(musica(80), silencio(3), musica(90), silencio(12))
        self.conferir((0, 80, None, False), (83, 90, None, False))

    async def test_antes_de_uma_conhecida(self):
        self.preparar(lambda t: ("A", t - 85) if t >= 85 else None)
        await self.tocar(musica(170))
        self.conferir((0, 85, None, False))

    async def test_depois_de_uma_conhecida_com_a_pista(self):
        self.preparar(lambda t: ("A", t) if t < 58 else None)
        await self.tocar(musica(70), silencio(3), musica(100), silencio(12))
        a, = self.banco.c.execute("SELECT id FROM musica WHERE titulo = 'A'")
        self.conferir((73, 100, a["id"], False))

    async def test_reconhecida_com_atraso_nao_deixa_sobra(self):
        self.preparar(lambda t: ("A", t) if t > 65 else None)
        await self.tocar(musica(170), silencio(12))
        self.assertEqual(self.notas.guardados, [])

    async def test_sem_internet_avisa_que_falta_o_shazam(self):
        self.preparar(lambda t: OSError("sem rede"))
        await self.tocar(musica(90), silencio(12))
        self.conferir((0, 90, None, True))

    async def test_desligar_no_meio(self):
        self.preparar(lambda t: None)
        await self.tocar(musica(90))
        await self.escuta.fechar()
        self.conferir((0, 90, None, False))

    async def test_som_sem_fim_vira_uma_so(self):
        self.preparar(lambda t: None)
        await self.tocar(musica(1300), silencio(12))
        self.conferir((0, 600, None, False))


class Falsos:
    """Biblioteca, Whisper, pesquisa e busca que respondem o que o teste mandar."""

    def __init__(self):
        self.pista, self.conhece, self.pedidos, self.vezes = None, None, [], 0
        self.achado, self.letra, self.erro = ("Canção", "Banda"), ("ok", VERSOS, 110.0), None
        self.partes = [[[v["inicio"] - 10, v["fim"] - 10, v["original"]] for v in VERSOS[n:n + 3]] for n in (0, 3, 6)]

    async def reconhecer(self, som):
        return self.conhece

    async def guardar(self, impressao, som):
        pass

    async def transcrever(self, arquivos):
        self.vezes += 1
        # as horas voltam contadas do começo de cada pedaço de 30 s, que ficam em 25%, 50% e 75% do som
        return [[[a - i, b - i, t] for a, b, t in p] for p, i in zip(self.partes, (15, 30, 45))]

    async def procurar(self, texto):
        if self.erro:
            raise self.erro
        return self.achado

    async def letra_de(self, titulo, artista):
        return self.letra

    async def capa_de(self, titulo, artista):
        return "https://is1-ssl.mzstatic.com/400x400bb.jpg", "Disco", 2001

    def pedir(self, musica, r):
        self.pedidos.append((musica, r.capa_url))


class TesteDescobridor(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta, self.f, self.hora = Path(t.name) / "sem_nome", Falsos(), INICIO
        self.banco = Banco(Path(t.name) / "m.db")
        self.addCleanup(self.banco.fechar)
        self.servicos = Servicos([], [])
        self.d = self.ligar()

    def ligar(self):
        return Descobridor(self.banco, self.f, self.servicos, self.f, self.pasta, self.f, self.f, relogio=lambda: self.hora)

    async def nova(self, som=None, falta_shazam=False, recusadas=()):
        self.d.guardar(inteiros(musica(90) if som is None else som), self.hora, None, falta_shazam, recusadas)
        await self.d.fechar()
        s = self.banco.proxima_sem_nome(self.hora)
        return s and s["id"]

    def arquivos(self):
        return sorted(a.name for a in self.pasta.iterdir())

    def historico(self):
        return [tuple(h) for h in self.banco.c.execute("SELECT musica_id, sem_nome_id FROM historico ORDER BY id")]

    async def test_conversa_nao_deixa_rastro(self):
        self.assertIsNone(await self.nova(fala(90)))
        self.assertEqual((self.arquivos(), self.historico()), ([], []))

    async def test_descobre_e_leva_o_historico(self):
        id_ = await self.nova()
        self.assertEqual(self.historico(), [(None, id_)])
        await self.d.tentar(id_)
        m, = self.banco.c.execute("SELECT * FROM musica")
        i, = self.banco.c.execute("SELECT * FROM impressao")
        self.assertEqual((m["titulo"], m["disco"], i["musica_id"]), ("Canção", "Disco", m["id"]))
        self.assertEqual((m["letra"], m["duracao"], self.banco.versos(m["id"])[0]["inicio"]), ("ok", 110.0, 20.0))    # a versão que deu a posição
        self.assertAlmostEqual(i["inicio"], 10, delta=0.1)
        self.assertEqual((self.historico(), self.arquivos(), len(self.f.pedidos)), ([(m["id"], None)], [], 1))

    async def test_resposta_errada_vira_palpite(self):
        id_ = await self.nova()
        self.f.letra = ("ok", [dict(v, original="outra letra sem nenhuma relação") for v in VERSOS], 110.0)
        await self.d.tentar(id_)
        s = self.banco.sem_nome(id_)
        self.assertEqual((s["situacao"], json.loads(s["palpite"])["titulo"], s["som"]), ("do_dono", "Canção", None))
        self.assertEqual((self.arquivos(), self.historico()), ([f"{id_}-trecho.wav"], [(None, id_)]))
        self.assertEqual(self.banco.c.execute("SELECT count(*) FROM musica").fetchone()[0], 0)

    async def test_posicao_incerta_fica_para_o_dono(self):
        id_ = await self.nova()
        self.f.letra = ("ok", [dict(v, inicio=v["inicio"] * (1 + n)) for n, v in enumerate(VERSOS)], 110.0)
        await self.d.tentar(id_)
        self.assertIn("posição", json.loads(self.banco.sem_nome(id_)["palpite"])["motivo"])

    # --- pela ordem da playlist ---
    async def na_playlist(self, conhecidas=(-100, 92), **mais):
        """Uma sem nome de 90 s entre duas conhecidas da playlist. conhecidas: quando elas começaram, contando do começo dela."""
        id_ = await self.nova(**mais)
        await self.d._aprender(id_, inteiros(musica(90)))
        faixas = [dict(titulo=t, artista="Banda", disco="Disco da lista", segundos=s) for t, s in (("Antes", 98.0), ("Canção", 91.0), ("Depois", 100.0))]
        self.d.ordem = [f | {"chave": ordem.chave(f["titulo"], f["artista"])} for f in faixas]
        for t, quando in zip(("Antes", "Depois"), conhecidas):
            if quando is not None:
                self.banco.tocou(self.banco.criar_musica(t, "BANDA"), self.hora + quando, 80, "shazam")
        return id_

    async def test_ordem_da_playlist_da_o_nome(self):
        id_ = await self.na_playlist()
        await self.d.pela_ordem()
        m = self.banco.c.execute("SELECT * FROM musica WHERE titulo = 'Canção'").fetchone()
        i = self.banco.c.execute("SELECT * FROM impressao").fetchone()
        self.assertEqual(m["artista"], "BANDA")              # como já estava escrita aqui
        self.assertEqual((self.banco.sem_nome(id_), m["disco"], m["duracao"], i["musica_id"], i["inicio"]), (None, "Disco da lista", 91.0, m["id"], 0))
        self.assertEqual(self.banco.c.execute("SELECT quem FROM historico WHERE musica_id = ?", (m["id"],)).fetchone()[0], "playlist")
        self.assertEqual(self.arquivos(), [])

    async def test_ordem_com_um_lado_so_e_palpite(self):
        id_ = await self.na_playlist((-100, None))
        await self.d.pela_ordem()
        self.assertIsNone(self.banco.sem_nome(id_)["palpite"])          # ainda procurando de outro jeito
        self.d._deixar_para_o_dono(id_, dict(motivo="a pesquisa não achou"))
        await self.d.pela_ordem()
        self.assertEqual(json.loads(self.banco.sem_nome(id_)["palpite"]), {"motivo": "a pesquisa não achou", "playlist":
                         {"titulo": "Canção", "artista": "Banda", "disco": "Disco da lista", "segundos": 91.0}})

    async def test_ordem_respeita_o_dono_e_a_letra(self):
        id_ = await self.na_playlist(recusadas=[{"id": 99, "isrc": None, "titulo": "Cancao - 2011 Remaster", "artista": "Banda"}])
        await self.d.pela_ordem()
        self.assertIsNotNone(self.banco.sem_nome(id_))
        self.banco.c.execute("UPDATE sem_nome SET recusadas = NULL")
        self.d._deixar_para_o_dono(id_, dict(titulo="Outra", artista="Gente", motivo="a letra não bateu"))
        await self.d.pela_ordem()                                       # a letra diz uma, a playlist diz outra: o dono decide
        self.assertEqual(json.loads(self.banco.sem_nome(id_)["palpite"])["playlist"]["titulo"], "Canção")

    async def test_ordem_confere_de_novo_depois_da_internet(self):
        id_ = await self.na_playlist()

        async def enquanto_isso(*_):
            self.d._deixar_para_o_dono(id_, dict(titulo="Outra", artista="Gente", motivo="a letra não bateu"))
            return None, None, None
        self.f.capa_de = enquanto_isso
        await self.d.pela_ordem()
        self.assertIsNotNone(self.banco.sem_nome(id_))

    async def test_ordem_espera_o_som_ser_aprendido(self):
        id_ = await self.na_playlist()
        self.banco.c.execute("UPDATE impressao SET pronta = 0")
        await self.d.pela_ordem()
        self.assertIsNotNone(self.banco.sem_nome(id_))
        self.banco.c.execute("UPDATE impressao SET pronta = 1")
        await self.d.pela_ordem()
        self.assertIsNone(self.banco.sem_nome(id_))

    async def test_internet_cai_e_o_servidor_religa(self):
        id_ = await self.nova()
        self.f.erro = OSError("sem rede")
        await self.d.tentar(id_)
        self.assertIsNone(self.banco.proxima_sem_nome(self.hora))
        self.f.erro, self.hora, self.d = None, self.hora + 700, self.ligar()
        await self.d.tentar(self.banco.proxima_sem_nome(self.hora)["id"])
        self.assertEqual((self.f.vezes, self.arquivos()), (1, []))      # o Whisper não trabalhou duas vezes
        self.assertEqual(self.banco.c.execute("SELECT count(*) FROM impressao").fetchone()[0], 1)

    async def test_falhas_demais_ficam_para_o_dono(self):
        id_ = await self.nova()
        self.f.erro = OSError("defeito")
        for _ in range(6):
            await self.d.tentar(id_)
        self.assertEqual(self.banco.sem_nome(id_)["situacao"], "do_dono")

    async def test_letra_que_ja_temos_dispensa_a_pesquisa(self):
        m = self.banco.criar_musica("Nossa", "Banda")
        self.banco.salvar_letra(m, "ok", VERSOS, "auto")
        self.f.erro = AssertionError("não devia pesquisar")
        await self.d.tentar(await self.nova())
        self.assertEqual(self.historico(), [(m, None)])

    async def test_shazam_que_estava_fora_e_consultado_primeiro(self):
        shazam = Gabarito(lambda t: OSError("sem rede"))
        shazam.nome, shazam.ritmo = "shazam", 0
        self.servicos = Servicos([shazam], ["shazam"], relogio=lambda: self.hora)
        self.d = self.ligar()
        id_ = await self.nova(falta_shazam=True)
        await self.d.tentar(id_)
        self.assertEqual((self.banco.sem_nome(id_)["falhas"], self.f.vezes), (0, 0))      # adiado, sem contar como falha
        shazam.responde = lambda t: ("Do Shazam", 60.0)
        self.hora += 100
        await self.d.tentar(id_)
        i, = self.banco.c.execute("SELECT * FROM impressao")
        self.assertAlmostEqual(i["inicio"], 60 - 39, delta=0.1)       # perguntou pelo meio: 39 s depois do começo
        self.assertEqual((self.banco.musica(i["musica_id"])["titulo"], self.f.vezes), ("Do Shazam", 0))

    async def test_a_que_o_dono_recusou_nao_volta(self):
        """Nem pela biblioteca, nem pelo Shazam, nem pela letra que já temos, nem pela pesquisa."""
        shazam = Gabarito(lambda t: ("Canção", 60.0))
        shazam.nome, shazam.ritmo = "shazam", 0
        self.servicos = Servicos([shazam], ["shazam"], relogio=lambda: self.hora)
        self.d = self.ligar()
        m = self.banco.criar_musica("Canção", "Banda")
        self.banco.salvar_letra(m, "ok", VERSOS, "auto")
        self.f.conhece = Resultado("biblioteca", 0.0, musica_id=m)
        id_ = await self.nova(falta_shazam=True, recusadas=[self.banco.recusar(m)])
        await self.d.tentar(id_)
        self.assertEqual((self.banco.sem_nome(id_)["situacao"], self.historico()), ("do_dono", [(None, id_)]))
        self.assertIn("disse que não é", json.loads(self.banco.sem_nome(id_)["palpite"])["motivo"])

    async def test_sem_whisper_guarda_so_o_trecho(self):
        self.d.transcritor = None
        id_ = await self.nova()
        await self.d.tentar(id_)
        self.assertEqual((self.banco.sem_nome(id_)["situacao"], self.arquivos()), ("do_dono", [f"{id_}-trecho.wav"]))

    async def test_frase_curta_inventada_nao_vai_para_a_pesquisa(self):
        self.f.partes = [[[0.0, 30.0, "I'll see you next time."]], [[0.0, 30.0, "Thank you."]], []]
        self.f.erro = AssertionError("não devia pesquisar")
        id_ = await self.nova()
        await self.d.tentar(id_)
        self.assertIn("entender", json.loads(self.banco.sem_nome(id_)["palpite"])["motivo"])

    async def test_nome_dado_durante_a_procura(self):
        id_, m = await self.nova(), self.banco.criar_musica("Do dono", "Banda", "dono")

        async def enquanto_isso(_):
            self.banco.dar_nome(id_, m)
            return self.f.achado
        self.f.procurar = enquanto_isso
        await self.d.tentar(id_)
        self.assertEqual((self.historico(), self.banco.c.execute("SELECT count(*) FROM musica").fetchone()[0]), ([(m, None)], 1))


@unittest.skipUnless(PROGRAMA, "falta compilar o meddle_olaf")
class TesteComABiblioteca(unittest.IsolatedAsyncioTestCase):
    async def test_toca_de_novo_e_depois_ganha_nome(self):
        with tempfile.TemporaryDirectory() as t:
            banco, f = Banco(Path(t) / "m.db"), Falsos()
            b = Biblioteca(PROGRAMA, Path(t) / "impressoes", banco)
            d = Descobridor(banco, b, Servicos([], []), f, Path(t) / "sem_nome", None, None)
            x, recusada = compor(21, 80), dict(id=99, isrc=None, titulo="Errada", artista="Banda")
            for hora in (INICIO, INICIO + 500):
                d.guardar(inteiros(x), hora, None, False, [recusada] if hora == INICIO else [])
                await d.fechar()
                await d.tentar(banco.proxima_sem_nome(1e12)["id"])
            conta = [banco.c.execute(f"SELECT count(*) FROM {n}").fetchone()[0] for n in ("sem_nome", "historico", "impressao")]
            self.assertEqual(conta, [1, 2, 1])
            escuta = Escuta(Ouvido(), Servicos([b], ["biblioteca"]), banco, Canal())
            escuta.servicos.pista = (banco.sem_nome(1)["impressao_id"], 0.0, 1.0)       # tocou outra vez: a recusa de antes ainda vale
            self.assertTrue(escuta._recusa(Resultado("shazam", 0.0, titulo="errada", artista="Banda")))
            self.assertFalse(escuta._recusa(Resultado("shazam", 0.0, titulo="Agora sei", artista="Banda")))
            som, _ = d._janela(inteiros(x), 0.5)
            self.assertIsNone(await b.reconhecer(som))
            m = banco.criar_musica("Agora sei", "Banda")
            d.apareceu(b.pista, m, Resultado("shazam", 64.0, titulo="Agora sei", artista="Banda"))      # o som começou aos 30 s da música
            r = await b.reconhecer(som)
            self.assertEqual(r.musica_id, m)
            self.assertAlmostEqual(r.posicao, 64.0, delta=0.2)
            self.assertEqual([h["musica_id"] for h in banco.c.execute("SELECT * FROM historico")], [m, m])
            banco.fechar()

    async def test_faixas_emendadas_nao_ficam_com_o_mesmo_nome(self):
        with tempfile.TemporaryDirectory() as t:
            banco, f = Banco(Path(t) / "m.db"), Falsos()
            b = Biblioteca(PROGRAMA, Path(t) / "impressoes", banco)
            d = Descobridor(banco, b, Servicos([], []), f, Path(t) / "sem_nome", f, f)
            x, y = compor(31, 100), compor(32, 90)
            f.letra = ("ok", VERSOS, 100.0)
            f.partes = [[[v["inicio"], v["fim"], v["original"]] for v in VERSOS[n:n + 3]] for n in (3, 6)] + [[]]    # só a primeira foi entendida

            async def transcrever(arquivos):
                return [[[a - i, c - i, dito] for a, c, dito in p] for p, i in zip(f.partes, (40, 80, 120))]
            d.transcritor = type("W", (), {"transcrever": staticmethod(transcrever)})
            d.guardar(inteiros(np.concatenate([x, y])), INICIO, None, False)
            await d.fechar()
            await d.tentar(1)
            m, = banco.c.execute("SELECT * FROM musica")

            async def quem(som):
                r = await b.reconhecer(d._janela(inteiros(som), 0.5)[0])
                return r and r.musica_id
            self.assertEqual((await quem(x), await quem(y)), (m["id"], None))
            f.achado = None      # a segunda, sozinha, vira outra, sem nome
            d.guardar(inteiros(y), INICIO + 900, None, False)
            await d.fechar()
            await d.tentar(banco.proxima_sem_nome(1e12)["id"])
            self.assertEqual([(h["musica_id"], h["sem_nome_id"] is None) for h in banco.c.execute("SELECT * FROM historico ORDER BY id")], [(m["id"], True), (None, False)])
            self.assertIsNone(await quem(y))
            self.assertIsNotNone(b.pista)
            banco.fechar()


if __name__ == "__main__":
    unittest.main()
