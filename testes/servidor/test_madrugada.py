"""A rotina da madrugada: a hora, os limites da noite e a cota."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from servidor import config
from servidor.banco import Banco
from servidor.canal import Canal
from servidor.fila import COTA_VELHA, CURIOSIDADES, TRADUCAO, Fila
from servidor.madrugada import Madrugada


class TesteMadrugada(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta = Path(t.name)
        self.banco, self.canal = Banco(self.pasta / "m.db"), Canal()
        self.addCleanup(self.banco.fechar)
        self.as_(15)
        self.ligar()

    def as_(self, hora, dia=27, minuto=0):
        self.hora = datetime(2026, 12, dia, hora, minuto).timestamp()

    def ligar(self, traducoes=2):
        self.noite = Madrugada(self.pasta / "madrugada.json", 2, 6, {TRADUCAO: traducoes}, 30, relogio=lambda: self.hora)
        self.fila = Fila(self.banco, self.canal, self.pasta, relogio=lambda: self.hora, madrugada=self.noite)
        self.cota()

    def cota(self, semana=0.8, cinco=0.9):
        self.fila._cota, self.fila._cota_em = {"semana": {"resta": semana}, "cinco_horas": {"resta": cinco}}, self.hora

    def musica(self, nome):
        m = self.banco.criar_musica(nome, "Banda")
        self.banco.salvar_letra(m, "ok", [{"original": "The harbour is asleep", "inicio": 0.0, "fim": 4.0}], "auto")
        return m

    def pegar(self):
        """O que entregar() faz com cada pedido."""
        if not (achou := self.fila._proxima()):
            return None
        servico, m = achou[0], achou[1]["id"]
        self.fila._fora[servico, m] = self.hora + 9e9
        if servico == TRADUCAO and m not in self.fila._nas_telas():
            self.noite.contar(servico)
        return servico, m

    def test_de_dia_a_traducao_da_que_toca_e_as_curiosidades(self):
        a, b = self.musica("A"), self.musica("B")
        self.canal.tocar(self.banco.mensagem_musica(a), 1.0, 0.0)
        self.assertEqual(self.pegar(), (TRADUCAO, a))
        self.assertEqual(self.pegar(), (CURIOSIDADES, a))                # logo depois da tradução, as curiosidades dela
        self.assertEqual(self.pegar(), (CURIOSIDADES, b))                # e depois as das outras; a tradução de B espera a noite
        self.assertIsNone(self.pegar())
        self.assertIsNone(self.fila.saude()["madrugada"]["ultima"])      # e não entra na conta da noite

    def test_de_noite_ate_o_limite_mesmo_religando(self):
        for n in "ABCD":
            self.musica(n)
        self.as_(2)
        self.cota()
        self.assertEqual([self.pegar()[0] for _ in range(2)], [TRADUCAO] * 2)
        self.ligar()
        self.assertEqual([self.pegar()[0] for _ in range(4)], [CURIOSIDADES] * 4)      # sem limite
        self.assertIsNone(self.pegar())
        self.assertEqual(self.fila.saude()["madrugada"]["motivo"], "limite")
        self.as_(2, dia=28)
        self.cota()
        self.assertEqual(self.pegar()[0], TRADUCAO)                      # outra noite, outra conta
        self.assertEqual(self.noite.saude(None)["ultima"], {"dia": "2026-12-28", "saiu": {TRADUCAO: 1}})

    def test_para_na_hora_e_na_cota(self):
        self.musica("A")
        for hora, minuto, semana, cinco, motivo in ((1, 59, .8, .9, "fora_da_hora"), (6, 0, .8, .9, "fora_da_hora"), (3, 0, .3, .9, "cota_baixa"), (3, 0, .8, .1, "cota_baixa"), (5, 59, .31, .11, "")):
            self.as_(hora, minuto=minuto)
            self.cota(semana, cinco)
            sai = self.fila._proxima()
            self.assertEqual((self.fila.saude()["madrugada"]["motivo"], sai and sai[0]), (motivo, {"": TRADUCAO, "fora_da_hora": CURIOSIDADES}.get(motivo)), (hora, semana, cinco))
        self.as_(3)
        self.cota()
        self.hora += COTA_VELHA                                          # número velho não vale
        self.assertEqual((self.noite.motivo(self.fila._cota_de_agora()), self.fila._proxima()), ("sem_cota_conhecida", None))

    def test_conta_estragada_e_hora_errada(self):
        for lixo in ("", "[]", '{"dia": 1}', '{"dia": "x", "saiu": []}'):
            (self.pasta / "madrugada.json").write_text(lixo)
            self.ligar()
            self.assertIsNone(self.noite.saude(None)["ultima"])
        with self.assertRaises(ValueError):
            Madrugada(self.pasta / "x", 6, 2, {}, 30)
        exemplo = config.ler(config.RAIZ / "configuracao.exemplo.toml")
        self.assertEqual(exemplo["madrugada"], config.PADRAO["madrugada"])


if __name__ == "__main__":
    unittest.main()
