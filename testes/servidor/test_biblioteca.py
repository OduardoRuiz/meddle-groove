"""A biblioteca de ponta a ponta, com o programa de verdade e músicas inventadas na hora. Sem o programa compilado, é pulado."""
import asyncio
import tempfile
import unittest
from pathlib import Path

import numpy as np

from servidor.aprendiz import Aprendiz, Trecho
from servidor.banco import Banco
from servidor.canal import Canal
from servidor.config import RAIZ
from servidor.escuta import Escuta
from servidor.ouvido import BLOCO, TAXA, Ouvido
from servidor.servicos import Resultado, Servicos, Som
from servidor.servicos.biblioteca import Biblioteca, achar_programa

PROGRAMA = achar_programa(RAIZ / "ferramentas")
INICIO = 1_800_000_000.0


def compor(semente, segundos):
    """Uma "música": notas sorteadas, três vozes, com ataque e queda."""
    g, x = np.random.default_rng(semente), np.zeros(int(segundos * TAXA), np.float32)
    for _voz in range(3):
        t = 0.0
        while t < segundos - 0.6:
            dura = g.choice([0.15, 0.2, 0.3, 0.45]) * g.uniform(0.95, 1.05)
            n, f = np.arange(int(dura * TAXA)) / TAXA, 110 * 2 ** (g.integers(0, 48) / 12)
            nota = sum(np.sin(2 * np.pi * f * k * n) / k for k in (1, 2, 3)) * np.exp(-6 * n) * 0.12
            i = int(t * TAXA)
            x[i:i + len(nota)] += nota[:len(x) - i].astype(np.float32)
            t += dura
    return x


def mais_rapida(x, fator):
    return np.interp(np.arange(0, len(x) - 1, fator), np.arange(len(x)), x).astype(np.float32)


def ruido(x, g=np.random.default_rng(3)):
    return x + g.standard_normal(len(x)).astype(np.float32) * 0.01


def inteiros(x):
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


A, B, C = compor(1, 95), compor(2, 95), compor(3, 60)
MUDO = np.random.default_rng(4).standard_normal(12 * TAXA).astype(np.float32) * 0.0005


class ShazamFalso:
    """Conhece o que está tocando, com o mesmo intervalo de 30 s do verdadeiro."""
    nome, ritmo = "shazam", 30.0

    def __init__(self, linha):
        self.linha, self.internet, self.vezes = linha, True, 0

    async def reconhecer(self, som):
        self.vezes += 1
        if not self.internet:
            raise OSError("sem rede")
        meio = som.comeco - INICIO + 6
        for titulo, de, ate, pos in self.linha:
            if titulo and de <= meio < ate:
                return Resultado("shazam", pos + som.comeco - INICIO - de, 1.0, titulo=titulo, artista="Banda")
        return None


@unittest.skipUnless(PROGRAMA, "falta compilar o meddle_olaf")
class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta = Path(t.name)
        self.banco = Banco(self.pasta / "m.db")
        self.addCleanup(self.banco.fechar)
        self.bib = Biblioteca(PROGRAMA, self.pasta / "imp", self.banco)
        self.aprendiz = Aprendiz(self.bib, self.banco)
        self.hora = INICIO

    async def tocar(self, *partes, internet=True):
        """partes: (título ou None, som, ponto da música em que começa). Devolve o que cada tela viu."""
        self.hora += 3600
        zero, linha, t = self.hora, [], 0.0
        for titulo, som, pos in partes:
            linha.append((titulo, t + zero - INICIO, t + zero - INICIO + len(som) / TAXA, pos))
            t += len(som) / TAXA
        self.shazam = ShazamFalso(linha)
        self.shazam.internet = internet
        canal, ouvido = Canal(), Ouvido()
        servicos = Servicos([self.bib, self.shazam], ["biblioteca", "shazam"], relogio=lambda: self.hora)
        escuta, visto = Escuta(ouvido, servicos, self.banco, canal, aprendiz=self.aprendiz), []
        x = np.concatenate([p[1] for p in partes])
        for n in range(0, len(x), BLOCO):
            self.hora += len(x[n:n + BLOCO]) / TAXA
            ouvido.receber(x[n:n + BLOCO], self.hora)
            if (n // BLOCO) % 10 == 9:
                await escuta.passo()
                e = canal.estado["estado"]
                titulo = canal.musica["titulo"] if e == "tocando" else e
                if not visto or visto[-1][1] != titulo:
                    visto.append((round(self.hora - zero), titulo))
        trabalho = asyncio.create_task(self.aprendiz.rodar())
        await asyncio.wait_for(self.aprendiz.fila.join(), 60)
        trabalho.cancel()
        self.canal, self.zero = canal, zero
        return visto

    def aprendido(self, titulo):
        m = self.banco.c.execute("SELECT id FROM musica WHERE titulo = ?", (titulo,)).fetchone()
        return [(round(i["inicio"]), round(i["inicio"] + i["duracao"] * i["velocidade"])) for i in self.banco.c.execute(
            "SELECT * FROM impressao WHERE musica_id = ? ORDER BY inicio", (m["id"],))]

    async def quem_e(self, som):
        r = await self.bib.reconhecer(Som(som, TAXA, INICIO))
        return r and (self.banco.musica(r.musica_id)["titulo"], r.posicao, r.velocidade)


class TesteCasa(Base):
    async def test_segunda_vez_sem_internet(self):
        await self.tocar(("A", A, 0), (None, MUDO, 0))
        (inicio, fim), = self.aprendido("A")
        self.assertEqual(inicio, 0)
        self.assertAlmostEqual(fim, 95, delta=2)
        visto = await self.tocar(("A", ruido(A), 0), (None, MUDO, 0), internet=False)
        self.assertIn("A", [v[1] for v in visto])
        self.assertLess(next(h for h, v in visto if v == "A"), 15)
        self.assertEqual(self.shazam.vezes, 0)
        self.assertEqual(len(self.aprendido("A")), 1)      # nada de novo para aprender

    async def test_velocidade_e_posicao(self):
        await self.tocar(("A", A, 0), (None, MUDO, 0))
        for fator in (0.98, 1.0, 1.02):
            x = mais_rapida(A, fator)
            titulo, posicao, velocidade = await self.quem_e(ruido(x[int(40 * TAXA / fator):][:12 * TAXA]))
            self.assertEqual(titulo, "A")
            self.assertAlmostEqual(posicao, 40, delta=0.15)
            self.assertAlmostEqual(velocidade, fator, delta=0.004)

    async def test_fora_da_biblioteca(self):
        self.assertIsNone(await self.quem_e(A[:12 * TAXA]))    # biblioteca vazia
        await self.tocar(("A", A, 0), (None, MUDO, 0))
        for i in range(0, 48, 12):
            self.assertIsNone(await self.quem_e(C[i * TAXA:(i + 12) * TAXA]))

    async def test_faixas_emendadas_nao_se_misturam(self):
        visto = await self.tocar(("A", A, 0), ("B", B, 0), (None, MUDO, 0))
        self.assertEqual([v[1] for v in visto if v[1] in "AB"], ["A", "B"])
        self.assertLessEqual(self.aprendido("A")[-1][1], 96)
        self.assertGreaterEqual(self.aprendido("B")[0][0], 0)
        self.assertEqual((await self.quem_e(B[2 * TAXA:14 * TAXA]))[0], "B")
        self.assertEqual((await self.quem_e(A[60 * TAXA:72 * TAXA]))[0], "A")

    async def test_meia_musica_e_depois_inteira(self):
        await self.tocar(("A", A[:50 * TAXA], 0), (None, MUDO, 0))
        self.assertAlmostEqual(self.aprendido("A")[0][1], 50, delta=2)
        await self.tocar(("A", ruido(A), 0), (None, MUDO, 0))
        pedacos = self.aprendido("A")
        self.assertEqual(len(pedacos), 2)
        self.assertGreater(pedacos[1][0], 30)                  # só o que faltava, com a emenda
        self.assertAlmostEqual(pedacos[1][1], 95, delta=2)
        self.assertAlmostEqual((await self.quem_e(A[75 * TAXA:87 * TAXA]))[1], 75, delta=0.3)


class TesteMudancas(Base):
    async def test_agulha_pula_para_a_frente(self):
        await self.tocar(("A", A[:45 * TAXA], 0), ("A", np.concatenate([A, C])[70 * TAXA:], 70), (None, MUDO, 0))
        r = await self.quem_e(A[20 * TAXA:32 * TAXA])
        self.assertAlmostEqual(r[1], 20, delta=0.3)
        r = await self.quem_e(np.concatenate([A, C])[100 * TAXA:112 * TAXA])
        self.assertTrue(r is None or abs(r[1] - 100) < 0.3, r)

    async def test_troca_sem_internet_tira_a_letra_velha(self):
        await self.tocar(("A", A, 0), (None, MUDO, 0))
        visto = await self.tocar(("A", A[:50 * TAXA], 0), ("C", C, 0), internet=False)
        self.assertEqual(visto[-1][1], "procurando", visto)
        self.assertLess(visto[-1][0], 100, visto)

    async def test_uma_escuta_so_nao_basta(self):
        await self.tocar(("A", A[:30 * TAXA], 0), (None, MUDO, 0))
        self.assertEqual(self.aprendido("A"), [])

    async def test_troca_logo_depois_de_consultar_o_shazam(self):
        curto = np.zeros(2 * TAXA, np.float32)
        visto = await self.tocar(("A", A[:16 * TAXA], 0), (None, curto, 0), ("B", B, 0))
        self.assertLess(next(h for h, v in visto if v == "B"), 50, visto)   # assim que o intervalo do Shazam permite

    async def test_impressao_sem_nome_nao_esconde_a_certa(self):
        await self.bib.guardar(self.banco.criar_impressao(95), inteiros(A))
        self.assertIsNone(await self.quem_e(A[20 * TAXA:32 * TAXA]))
        await self.bib.guardar(987654, inteiros(A))                          # o Olaf conhece, o banco não
        m = self.banco.criar_musica("A", "Banda")
        await self.bib.guardar(self.banco.criar_impressao(95, m), inteiros(ruido(A)))
        self.assertEqual((await self.quem_e(A[20 * TAXA:32 * TAXA]))[0], "A")

    async def test_som_bom_entra_no_lugar_do_que_nao_servia(self):
        """A primeira vez foi tão baixa que só se aprendeu o ventilador. O dono diz qual é, e a música tocada alto fica no lugar."""
        id_ = self.banco.achar_ou_criar(Resultado("dono", 0.0, titulo="A", artista="Banda"))
        ruido = np.random.default_rng(3).integers(-300, 300, 40 * TAXA).astype(np.int16)
        som = inteiros(compor(1, 60))
        trabalho = asyncio.create_task(self.aprendiz.rodar())
        self.addCleanup(trabalho.cancel)
        self.aprendiz.aprender(Trecho(id_, ruido, 0.0, 1.0))
        await self.aprendiz.fila.join()
        pedaco = (som[20 * TAXA:32 * TAXA] / 32768).astype(np.float32)
        self.assertIsNone(await self.quem_e(pedaco))
        self.aprendiz.aprender(Trecho(id_, som, 0.0, 1.0, refazer=True))
        await self.aprendiz.fila.join()
        self.assertEqual(self.aprendido("A"), [(0, 60)])
        titulo, posicao, _ = await self.quem_e(pedaco)
        self.assertEqual(titulo, "A")
        self.assertAlmostEqual(posicao, 20, delta=0.5)

    async def test_registro_fraco_e_trocado_sozinho(self):
        """O que se sabia da música era só ventilador. O Shazam diz qual é, e ela toca alto: o som novo entra no lugar."""
        id_ = self.banco.criar_musica("A", "Banda")
        fraco = self.banco.criar_impressao(95, id_)
        await self.bib.guardar(fraco, np.random.default_rng(3).integers(-300, 300, 95 * TAXA).astype(np.int16))
        await self.tocar(("A", A, 0), (None, MUDO, 0))
        self.assertIsNone(self.banco.impressao(fraco))
        self.assertEqual(len(self.aprendido("A")), 1)
        await self.tocar(("A", ruido(A), 0), (None, MUDO, 0), internet=False)
        self.assertEqual(self.shazam.vezes, 0)


class TesteQuedas(Base):
    async def test_consulta_enquanto_aprende_e_morte_no_meio(self):
        a, b = self.banco.criar_musica("A", "Banda"), self.banco.criar_musica("B", "Banda")
        await self.bib.guardar(self.banco.criar_impressao(95, a), inteiros(A))
        gravando = asyncio.create_task(self.bib.guardar(self.banco.criar_impressao(950, b, pronta=False), inteiros(np.tile(B, 10))))
        self.assertEqual((await self.quem_e(A[20 * TAXA:32 * TAXA]))[0], "A")
        gravando.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await gravando
        self.assertEqual((await self.quem_e(A[20 * TAXA:32 * TAXA]))[0], "A")
        Aprendiz(self.bib, self.banco)                                       # como se o servidor religasse
        self.assertEqual(self.aprendido("B"), [])
        await self.bib.guardar(self.banco.criar_impressao(95, b), inteiros(B))
        self.assertEqual((await self.quem_e(B[20 * TAXA:32 * TAXA]))[0], "B")

    async def test_erro_ao_gravar_nao_conta_como_aprendido(self):
        self.bib.programa = "nao-existe.exe"
        m = self.banco.criar_musica("A", "Banda")
        self.aprendiz.aprender(Trecho(m, inteiros(A), 0.0, 1.0))
        trabalho = asyncio.create_task(self.aprendiz.rodar())
        with self.assertLogs("servidor.aprendiz", "WARNING"):
            await self.aprendiz.fila.join()
        trabalho.cancel()
        self.assertEqual(self.aprendido("A"), [])


if __name__ == "__main__":
    unittest.main()
