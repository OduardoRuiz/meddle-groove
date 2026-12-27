import sqlite3
import tempfile
import unittest
from pathlib import Path

from servidor.banco import Banco
from servidor.versos import codigo, marca

VERSOS = [{"original": "The harbor lights", "inicio": 1.0, "fim": 3.0}, {"original": "I left my name", "inicio": 3.0, "fim": 5.5}]


class TesteBanco(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta = Path(t.name)
        self.b = Banco(self.pasta / "m.db")
        self.addCleanup(lambda: self.b.fechar())
        self.m = self.b.criar_musica("Tideline", "The Slow Lanterns", ano=1974, duracao=98.0)

    def test_reabrir_nao_perde_nada(self):
        self.b.salvar_letra(self.m, "ok", VERSOS, "auto")
        antes = self.b.mensagem_musica(self.m)
        self.b.fechar()
        self.b = Banco(self.pasta / "m.db")
        self.assertEqual(self.b.mensagem_musica(self.m), antes)

    def test_banco_mais_novo_e_recusado(self):
        self.b.c.execute("PRAGMA user_version = 99")
        self.b.fechar()
        with self.assertRaises(RuntimeError):
            Banco(self.pasta / "m.db")
        self.b = Banco(self.pasta / "outro.db")

    def test_automatico_nao_troca_o_que_e_do_dono(self):
        self.assertTrue(self.b.renomear(self.m, "Certo", "Banda", "dono"))
        self.assertFalse(self.b.renomear(self.m, "Errado", "Outra", "auto"))
        self.assertEqual(self.b.musica(self.m)["titulo"], "Certo")
        self.assertTrue(self.b.salvar_letra(self.m, "ok", VERSOS, "dono"))
        self.assertFalse(self.b.salvar_letra(self.m, "sem_letra", [], "auto"))
        self.assertEqual(len(self.b.versos(self.m)), 2)
        c = codigo(self.m, 1, VERSOS[0]["original"])
        self.assertEqual(self.b.salvar_traducoes({c: "As luzes do porto"}, "dono")["salvos"], 1)
        self.assertEqual(self.b.salvar_traducoes({c: "outra"}, "auto")["do_dono"], 1)
        self.assertEqual(self.b.versos(self.m)[0]["traducao"], "As luzes do porto")

    def test_letra_corrigida_recusa_traducao_antiga(self):
        self.b.salvar_letra(self.m, "ok", VERSOS, "auto")
        pedido = list(self.b.codigos(self.m))
        self.b.salvar_traducoes({pedido[0]: "As luzes"}, "auto")
        self.b.salvar_letra(self.m, "ok", [VERSOS[0], {**VERSOS[1], "original": "I lost my name"}], "dono")
        self.assertEqual([v["traducao"] for v in self.b.versos(self.m)], ["As luzes", None])
        conta = self.b.salvar_traducoes({pedido[1]: "Deixei meu nome", "M99V01-0000": "x", "bobagem": "y"}, "auto")
        self.assertEqual((conta["recusados"], conta["desconhecidos"], conta["salvos"]), (1, 2, 0))

    def test_letra_invalida_nao_apaga_a_atual(self):
        self.b.salvar_letra(self.m, "ok", VERSOS, "auto")
        with self.assertRaises(ValueError):
            self.b.salvar_letra(self.m, "ok", [{"original": "sem tempo"}], "auto")
        with self.assertRaises(sqlite3.IntegrityError):
            self.b.salvar_letra(self.m, "inventada", [], "auto")
        self.assertEqual(len(self.b.versos(self.m)), 2)

    def test_dar_corrigir_e_tirar_nome_da_impressao(self):
        i, outra = self.b.criar_impressao(173.7), self.b.criar_musica("Outra", "Banda")
        self.assertIsNone(self.b.musica_da_impressao(i))
        for m in (self.m, outra, None):
            self.b.ligar_impressao(i, m)
            self.assertEqual(self.b.musica_da_impressao(i), m)
        self.assertIsNone(self.b.musica_da_impressao(12345))  # o Olaf conhece, este banco não
        with self.assertRaises(sqlite3.IntegrityError):
            self.b.ligar_impressao(i, 999)

    def test_id_apagado_nao_volta(self):
        i = self.b.criar_impressao(10)
        with self.b.c:
            self.b.c.execute("DELETE FROM impressao WHERE id = ?", (i,))
        self.assertGreater(self.b.criar_impressao(10), i)

    def test_mensagem_segue_o_combinado(self):
        self.b.salvar_letra(self.m, "ok", VERSOS, "auto")
        self.b.salvar_traducoes({codigo(self.m, 1, VERSOS[0]["original"]): "As luzes"}, "auto")
        m = self.b.mensagem_musica(self.m)
        self.assertEqual((m["id"], m["letra"]["situacao"], m["capa"], m["curiosidades"]), (str(self.m), "sincronizada", None, []))
        self.assertEqual(m["letra"]["versos"][0], {"id": "V01", "inicio": 1.0, "fim": 3.0, "original": "The harbor lights", "traducao": "As luzes"})
        self.b.salvar_letra(self.m, "rascunho", VERSOS, "auto")
        self.assertIsNone(self.b.mensagem_musica(self.m)["letra"]["versos"][0]["traducao"])
        self.b.salvar_letra(self.m, "sem_tempo", [{"original": "só texto"}], "auto")
        self.assertIsNone(self.b.mensagem_musica(self.m)["letra"]["versos"][0]["inicio"])
        self.b.salvar_letra(self.m, "instrumental", [], "auto")
        self.assertIsNone(self.b.mensagem_musica(self.m)["letra"])

    def test_backup_e_restauracao(self):
        self.b.salvar_letra(self.m, "ok", VERSOS, "dono")
        antes = self.b.mensagem_musica(self.m)
        copia = self.b.backup(self.pasta / "copias" / "a.db")
        self.b.renomear(self.m, "Estragado", "X", "dono")
        self.b.restaurar(copia, self.pasta / "copias" / "antes.db")
        self.assertEqual(self.b.mensagem_musica(self.m), antes)
        guardado = Banco(self.pasta / "copias" / "antes.db")
        self.assertEqual(guardado.musica(self.m)["titulo"], "Estragado")
        guardado.fechar()
        self.b.fechar()
        self.b = Banco(self.pasta / "m.db")
        self.assertEqual(self.b.mensagem_musica(self.m), antes)

    def test_backup_estragado_nao_mexe_no_banco(self):
        ruim = self.pasta / "ruim.db"
        ruim.write_bytes(b"isto nao e um banco" * 500)
        for origem, erro in ((ruim, RuntimeError), (self.pasta / "nao-existe.db", FileNotFoundError)):
            with self.assertRaises(erro):
                self.b.restaurar(origem, self.pasta / "antes.db")
        self.assertEqual(self.b.musica(self.m)["titulo"], "Tideline")


class TesteMarca(unittest.TestCase):
    def test_igual_a_do_painel(self):
        # valores calculados pela marca4() de previa/painel.html, no navegador
        for texto, esperada in MARCAS.items():
            self.assertEqual(marca(texto), esperada, texto)


MARCAS = {"The harbor lights are humming low": "7B4A", "Ação é à noite, coração": "79E7", "Привет 夜": "7DDB",
          "emoji 🎵 fim": "AC4A", "": "1505"}
