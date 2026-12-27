import asyncio
import json
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

import numpy as np
from aiohttp import ClientError
from aiohttp.test_utils import TestClient, TestServer

from servidor import celular as mod_celular
from servidor import config
from servidor.banco import Banco
from servidor.canal import Canal
from servidor.celular import CABECALHO, Celular
from servidor.escuta import Escuta
from servidor.ouvido import BLOCO, TAXA, Microfone, Ouvido
from servidor.servicos import Servicos
from servidor.web import criar


def contagem(de, ate):
    """Som falso em que cada amostra diz o próprio número, para achar buraco, repetição ou troca."""
    return (np.arange(de, ate) % 30000).astype("<i2")


class TesteRedeEngasgada(unittest.TestCase):
    def ouvir(self, *chegadas, contado=True):
        """chegadas: (de que segundo, até que segundo do som, a que hora chegou o fim)."""
        o = Ouvido()
        for de, ate, hora in chegadas:
            n = round((ate - de) * 10)
            for i in range(n):
                o.receber(np.full(BLOCO, 0.1, np.float32), 1000 + (hora if hora is not None else de + (i + 1) / 10), "celular", contado)
        return o

    def test_parada_de_4_s_nao_apaga_a_memoria(self):
        o = self.ouvir((0, 60, None), (60, 64, 64), (64, 90, None))
        self.assertEqual(len(o.ultimos(900).amostras), 90 * TAXA)
        self.assertAlmostEqual(o.agora, 1090, delta=0.05)

    def test_o_microfone_do_computador_continua_como_antes(self):
        o = self.ouvir((0, 60, None), (60, 64, 64), contado=False)
        self.assertLess(len(o.ultimos(900).amostras), 10 * TAXA)

    def test_som_perdido_de_verdade_recomeca(self):
        o = Ouvido()
        for i in range(600 + 100):      # depois de 60 s, 3 s somem sem o celular perceber
            o.receber(np.zeros(BLOCO, np.float32), 1000 + (i + 1) / 10 + (3 if i >= 600 else 0), "celular", True)
        self.assertLess(len(o.ultimos(900).amostras), 10 * TAXA)
        self.assertAlmostEqual(o.agora, 1073, delta=0.05)

    def test_trocar_de_microfone_recomeca(self):
        o = self.ouvir((0, 60, None))
        o.receber(np.zeros(BLOCO, np.float32), 1060.1)
        self.assertEqual((len(o.ultimos(900).amostras), o.fonte), (BLOCO, "computador"))


class TesteVolume(unittest.TestCase):
    def test_cada_microfone_tem_o_seu_corte(self):
        o = Ouvido()
        e = Escuta(o, None, None, None, -45.0, volume_celular=-38.0)
        cortes = []
        for fonte in (None, "celular", "computador"):
            if fonte:
                o.receber(np.zeros(BLOCO, np.float32), 1000, fonte)
            cortes.append(e.volume_minimo)
        self.assertEqual(cortes, [-45.0, -38.0, -45.0])

    def test_o_corte_acompanha_o_ventilador(self):
        """(volume da sala, segundos) e o corte esperado no fim de cada parte. O teto é -39."""
        o = Ouvido()
        e = Escuta(o, None, None, None, -45.0, volume_celular=-39.0)
        g, hora = np.random.default_rng(3), 1000.0
        for nivel, segundos, corte in ((-32, 60, -39), (-42, 20, -39), (-32, 60, -39), (-57, 10, -45), (-33, 300, -45), (-42, 20, -39), (-57, 4, -45), (-33, 60, -45)):
            for _ in range(segundos):
                for bloco in np.split(g.standard_normal(TAXA).astype(np.float32) * 10 ** (nivel / 20), 10):
                    hora += 0.1
                    o.receber(bloco, hora, "celular", contado=True)
                e._medir_a_sala(o.agora)
            self.assertAlmostEqual(e.volume_minimo, corte, delta=0.3)


class TesteCelular(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for nome, valor in (("VOLTA", 0.6), ("MORTO", 1)):
            self.addCleanup(setattr, mod_celular, nome, getattr(mod_celular, nome))
            setattr(mod_celular, nome, valor)
        self.ouvido, banco = Ouvido(), Banco(Path(t.name) / "m.db")
        self.addCleanup(banco.fechar)
        self.celular = Celular(self.ouvido)
        self.site = TestClient(TestServer(criar(banco, Canal(), Servicos([], []), Path(t.name) / "capas", celular=self.celular)))
        await self.site.start_server()
        self.addAsyncCleanup(self.site.close)

    def ligar(self, inicio=0, sessao="a", **outros):
        """Abre um envio que só termina com None na fila."""
        fila = asyncio.Queue()

        async def corpo():
            while (dados := await fila.get()) is not None:
                yield dados

        async def pedir():
            try:
                async with self.site.post("/som", params={"sessao": sessao, "inicio": inicio}, data=corpo(), **{"headers": {CABECALHO: "1"}, **outros}) as r:
                    return r.status
            except ClientError:
                return "caiu"
        tarefa = asyncio.create_task(pedir())
        self.addAsyncCleanup(lambda: asyncio.wait_for(tarefa, 3))
        return fila, tarefa

    async def ate(self, condicao):
        for _ in range(100):
            if condicao():
                return
            await asyncio.sleep(0.02)
        self.fail("não aconteceu")

    def guardado(self):
        return np.round(self.ouvido.ultimos(900).amostras * 32768).astype(int)

    def confere(self, de, ate):
        x = self.guardado()
        self.assertEqual(len(x), ate - de)
        self.assertLessEqual(np.abs(x - contagem(de, ate)).max(), 1)

    async def test_chega_inteiro_mesmo_cortado_no_meio_de_uma_amostra(self):
        fila, tarefa = self.ligar()
        dados = contagem(0, 20000).tobytes()
        for i in range(0, len(dados), 3333):
            fila.put_nowait(dados[i:i + 3333])
        await self.ate(lambda: len(self.guardado()) == 20000)
        self.confere(0, 20000)
        self.assertEqual((self.ouvido.fonte, self.celular.manda), ("celular", True))
        fila.put_nowait(None)
        self.assertEqual(await tarefa, 200)

    async def test_reconectar_repetindo_nao_duplica(self):
        fila, tarefa = self.ligar()
        fila.put_nowait(contagem(0, 10000).tobytes())
        await self.ate(lambda: len(self.guardado()) == 10000)
        fila.put_nowait(None)
        await tarefa
        fila, _ = self.ligar(inicio=4000)
        fila.put_nowait(contagem(4000, 9000).tobytes())
        fila.put_nowait(contagem(9000, 15000).tobytes())
        await self.ate(lambda: len(self.guardado()) == 15000)
        self.confere(0, 15000)
        fila.put_nowait(None)

    async def test_buraco_ou_app_reaberto_recomeca(self):
        for sessao, inicio in (("a", 0), ("a", 20000), ("b", 0)):
            fila, tarefa = self.ligar(inicio, sessao)
            fila.put_nowait(contagem(inicio, inicio + 10000).tobytes())
            await self.ate(lambda: self.celular._sessao == sessao and self.celular._esperada == inicio + 10000)
            self.confere(inicio, inicio + 10000)
            fila.put_nowait(None)
            await tarefa

    async def test_a_ligacao_mais_nova_vale(self):
        velha, tarefa = self.ligar()
        velha.put_nowait(contagem(0, 10000).tobytes())
        await self.ate(lambda: len(self.guardado()) == 10000)
        nova, _ = self.ligar(inicio=10000)
        nova.put_nowait(contagem(10000, 12000).tobytes())
        await self.ate(lambda: len(self.guardado()) == 12000)
        velha.put_nowait(contagem(0, 5000).tobytes())
        velha.put_nowait(None)
        self.assertEqual(await tarefa, "caiu")
        self.confere(0, 12000)
        nova.put_nowait(None)

    async def test_um_microfone_de_cada_vez(self):
        pc = Microfone(self.ouvido, calado=lambda: self.celular.manda)
        bloco = np.zeros(BLOCO, np.float32)
        pc._recebe(bloco, time.time())
        self.assertEqual(self.ouvido.fonte, "computador")
        fila, _ = self.ligar()
        fila.put_nowait(contagem(0, 8000).tobytes())
        await self.ate(lambda: self.ouvido.fonte == "celular")
        pc._recebe(bloco, time.time())
        self.confere(0, 8000)
        await asyncio.sleep(0.4)
        self.assertTrue(self.celular.manda)
        await asyncio.sleep(0.3)
        pc._recebe(bloco, time.time())          # o celular sumiu: o computador volta
        self.assertEqual((self.ouvido.fonte, len(self.guardado())), ("computador", BLOCO))
        fila.put_nowait(None)

    async def test_recusa_quem_nao_e_o_app(self):
        for outros, inicio, status in (({"headers": {}}, 0, 403), ({}, -1, 400), ({}, "x", 400)):
            fila, tarefa = self.ligar(inicio, **outros)
            fila.put_nowait(None)
            self.assertEqual(await tarefa, status)
        self.assertIsNone(self.ouvido.fonte)

    async def test_desligar_com_o_celular_ligado_e_rapido(self):
        fila, tarefa = self.ligar()
        fila.put_nowait(contagem(0, 8000).tobytes())
        await self.ate(lambda: self.celular.manda)
        t = time.monotonic()
        await self.site.server.close()
        self.assertLess(time.monotonic() - t, 2)
        fila.put_nowait(None)


class TesteProgramaInteiro(unittest.TestCase):
    def test_escuta_o_celular_com_o_microfone_do_pc_desligado(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
            arquivo = Path(pasta) / "c.toml"
            arquivo.write_text(f"[servidor]\nporta = 8791\ndados = '{pasta}'\n[microfone]\nligado = false\n[reconhecimento]\nordem = []\n", encoding="utf-8")
            p = subprocess.Popen([sys.executable, "-m", "servidor", str(arquivo)], cwd=config.RAIZ, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                corpo = (np.random.default_rng(1).standard_normal(TAXA * 2) * 3000).astype("<i2").tobytes()
                for _ in range(100):
                    try:
                        pedido = urllib.request.Request("http://127.0.0.1:8791/som?sessao=a&inicio=0", corpo, {CABECALHO: "1"})
                        urllib.request.urlopen(pedido, timeout=5).read()
                        break
                    except OSError:
                        time.sleep(0.2)
                for espera in (1.5, 6):      # e uma queda curta da rede não muda nada
                    time.sleep(espera)
                    s = json.load(urllib.request.urlopen("http://127.0.0.1:8791/saude", timeout=5))
                    self.assertEqual((s["microfone"], s["som_vem_de"], s["estado"]), (True, "celular", "ouvindo"))
            finally:
                p.kill()
                p.wait()
                time.sleep(1)       # no Windows, o Python de verdade fecha um instante depois do que foi chamado


if __name__ == "__main__":
    unittest.main()
