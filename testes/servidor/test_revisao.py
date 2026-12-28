"""Casos raros apontados pela revisão do código em 28/12/2026. Cada um travava a escuta, perdia trabalho ou ensinava errado."""
import asyncio
import tempfile
import unittest
from pathlib import Path

import numpy as np

from servidor import no_pc
from servidor.aprendiz import Aprendiz, Trecho
from servidor.busca import Busca
from servidor.ouvido import TAXA, Ouvido
from servidor.servicos import Resultado
from servidor.servicos.biblioteca import Biblioteca

from . import test_ajudante, test_descobridor, test_painel
from .test_escuta import INICIO, Base, musica


class TesteEscutaRara(Base):
    async def do_dono(self, responde=lambda t: None, antes=30, depois=5):
        """Uma música marcada pelo dono em cima de um som que já tocava."""
        self.montar(responde)
        id_ = self.banco.achar_ou_criar(Resultado("dono", 0, titulo="B", artista="Banda"))
        await self.tocar(musica(antes))
        self.escuta.comecou(id_)
        await self.tocar(musica(depois))
        return id_

    async def test_duas_medidas_na_mesma_hora_nao_travam(self):
        for repetida in ((INICIO + 30, 0.0, 1.0), (INICIO + 31, 0.0, 1.0)):      # a mesma hora, e a mesma posição
            await self.do_dono()
            self.escuta.tocando.update(marcas=[(INICIO + 30, 0.0, 1.0), repetida], dono=False)
            self.mic = False
            await self.escuta.passo()
            self.assertEqual((self.escuta.tocando, self.canal.estado["estado"]), (None, "espera"))

    async def test_nao_e_essa_com_o_celular_religando(self):
        self.montar(lambda t: ("A", t))
        await self.tocar(musica(40))
        self.ouvido.zerar()
        self.assertTrue(self.escuta.nao_e(self.escuta.tocando["id"]))
        self.assertIsNone(self.escuta.tocando)
        await self.escuta.passo()

    async def test_celular_cai_com_a_musica_do_dono(self):
        await self.do_dono()
        self.ouvido.zerar()
        await self.escuta.passo()
        self.assertIsNone(self.escuta.tocando)

    async def test_falha_de_20_s_no_som_com_a_musica_do_dono(self):
        await self.do_dono(depois=30)
        self.hora += 30
        self.ouvido.zerar()
        await self.tocar(musica(20))      # antes, cada passo dava erro até a música sair da tela
        self.assertEqual(self.escuta._som_desde is None, False)

    async def test_aviso_do_dono_vence_o_resto_da_musica_anterior(self):
        id_ = await self.do_dono(lambda t: ("A", t) if t < 100 else None, antes=100, depois=11)
        self.assertEqual(self.canal.estado["musica_id"], str(id_))

    async def test_salto_para_o_meio_nao_ensina_o_som_de_antes(self):
        guardados = []
        self.montar(lambda t: ("A", t if t < 40 else t + 90))
        self.escuta.aprendiz = type("G", (), {"aprender": staticmethod(guardados.append)})
        await self.tocar(musica(200))
        self.mic = False
        await self.escuta.passo()
        for t in guardados[1:]:       # o que se ensina depois do salto não pode começar antes dele
            self.assertGreaterEqual(t.posicao, 130 - 0.5)
        self.assertGreater(len(guardados), 1)


class TesteBibliotecaDividida(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta = Path(t.name)

    async def test_pista_do_descobridor_nao_vaza_para_a_escuta(self):
        class Banco:
            def impressao(self, id_):
                return {"musica_id": 7 if id_ == 1 else None, "inicio": 0.0, "velocidade": 1.0}

            def musica(self, _):
                return {"duracao": None}
        b, solta = Biblioteca("nada", self.pasta, Banco()), asyncio.Event()

        async def candidatas(som):
            if som == "da sala":
                await solta.wait()
            return [(1 if som == "da sala" else 2, 1.0, 9, 0.0, 1.0)]
        b.candidatas = candidatas
        t = asyncio.create_task(b.reconhecer("da sala"))
        await asyncio.sleep(0)
        await b.reconhecer("antigo")
        self.assertEqual(b.pista[0], 2)
        solta.set()
        self.assertEqual((await t).musica_id, 7)
        self.assertIsNone(b.pista)


class TestePainelRaro(test_painel.TestePainel):
    async def test_desfazer_so_mexe_no_que_mudou(self):
        a, b = (v["numero"] for v in self.banco.versos(self.id)[:2])
        versao = await self.versao()
        r = (await self.pede("POST", f"/musica/{self.id}/traducao", versao=versao, traducoes={str(a): "um"}))[1]
        await self.pede("POST", f"/musica/{self.id}/traducao", versao=versao, traducoes={str(b): "dois"})
        self.assertEqual((await self.pede("POST", f"/desfazer/{r['desfazer']}"))[0], 200)
        self.assertEqual([v["traducao"] for v in self.banco.versos(self.id)[:2]], [None, "dois"])

    async def test_nome_corrigido_no_meio_da_busca(self):
        chegou, pedidos = asyncio.Event(), []

        async def pegar(url, parametros=None):
            pedidos.append(parametros["track_name"])
            await chegou.wait()
            return 200, b"[]"
        m = self.banco.criar_musica("Errado", "Banda")
        self.painel.busca = Busca(self.banco, self.canal, self.pasta / "capas", pegar, intervalo=0)
        self.painel._procurar_o_que_falta(m)
        await asyncio.sleep(0.05)
        await self.pede("POST", f"/musica/{m}/nome", titulo="Certo", artista="Banda")
        await asyncio.sleep(0.05)
        chegou.set()
        await self.painel.busca.fechar()
        self.assertEqual(pedidos, ["Errado", "Certo"])

    async def test_senhas_erradas_ao_mesmo_tempo_tambem_contam(self):
        codigos = [c for c, _ in await asyncio.gather(*(self.pede("POST", "/entrar", senha=f"errada {n}") for n in range(12)))]
        self.assertEqual((codigos.count(403), codigos.count(429)), (5, 7))

    async def test_desfazer_depois_de_apagar_a_anterior(self):
        r = (await self.pede("DELETE", f"/sem_nome/{self.sem}"))[1]
        await self.pede("DELETE", f"/musica/{self.id}")
        self.assertEqual((await self.pede("POST", f"/desfazer/{r['desfazer']}"))[0], 200)
        self.assertIsNone(self.banco.sem_nome(self.sem)["anterior_id"])


class TesteDescobridorRaro(test_descobridor.TesteDescobridor):
    async def test_desistir_deixa_um_trecho_para_ouvir(self):
        id_ = await self.nova()

        async def quebra(_):
            raise OSError("sem o Whisper")
        self.d.transcritor = type("T", (), {"transcrever": staticmethod(quebra)})()
        for _ in range(6):
            await self.d.tentar(id_)
        s = self.banco.sem_nome(id_)
        self.assertEqual((s["situacao"], s["trecho"]), ("do_dono", f"{id_}-trecho.wav"))
        self.assertIn(s["trecho"], self.arquivos())

    async def test_pc_desligado_nao_gasta_o_cartao(self):
        id_ = await self.nova()
        fila = type("F", (), {"ligado": lambda _: False})()
        self.d.transcritor, gravados = no_pc.Transcritor(fila), []
        antes = test_descobridor.Descobridor._descobrir.__globals__["gravar"]
        self.addCleanup(test_descobridor.Descobridor._descobrir.__globals__.update, gravar=antes)
        test_descobridor.Descobridor._descobrir.__globals__["gravar"] = lambda *a: (gravados.append(a[0]), antes(*a))
        await self.d.tentar(id_)
        self.assertEqual((gravados, self.banco.sem_nome(id_)["situacao"], self.banco.sem_nome(id_)["falhas"]), ([], "procurando", 0))


class TesteAjudanteRaro(test_ajudante.TesteAjudante):
    async def test_ocupado_nao_e_desligado(self):
        solta = asyncio.Event()

        async def ocupado(sessao, caminho):
            await solta.wait()
        self.ajudante.uma = ocupado           # todos os canais trabalhando
        await self.ligar()
        await self.ate(self.fila.ligado)


class TesteAprendizRaro(unittest.IsolatedAsyncioTestCase):
    async def test_recusada_durante_a_gravacao(self):
        class Banco:
            def __init__(s):
                s.tem = True

            def descartar_inacabadas(s):
                return 0

            def musica(s, _):
                return {"titulo": "A"} if s.tem else None

            def falta_aprender(s, _, a, b):
                return [(a, b)]

            def criar_impressao(s, *_, **__):
                return 5

            def descartar_impressao(s, _):
                pass
        vistas = []

        class Olaf:
            async def guardar(s, id_, som):
                vistas.append(list(t.feitas))
                t.vale = False
        t = Trecho(1, np.zeros(30 * TAXA, np.int16), 0.0, 1.0)
        a = Aprendiz(Olaf(), Banco())
        a.aprender(t)
        r = asyncio.create_task(a.rodar())
        await a.fila.join()
        r.cancel()
        self.assertEqual((vistas, t.amostras), ([[5]], None))      # quem recusar no meio já sabe qual linha tirar, e a memória é solta


class TesteOuvidoRaro(unittest.TestCase):
    def test_trecho_sem_tamanho(self):
        o = Ouvido()
        o.receber(np.zeros(TAXA, np.float32), 1001.0)
        self.assertEqual(o.trecho(1000.5, 1000.5), (None, 0.0))


# as classes de base trazem os testes delas: aqui só interessam os novos
for c in (TestePainelRaro, TesteDescobridorRaro, TesteAjudanteRaro):
    for nome in [n for n in dir(c) if n.startswith("test") and n not in vars(c)]:
        setattr(c, nome, None)

if __name__ == "__main__":
    unittest.main()
