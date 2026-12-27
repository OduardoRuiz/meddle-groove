"""O programa que mantém o servidor e o ajudante ligados."""
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from utilidades import ligar


class TesteLigar(unittest.TestCase):
    def rodar(self, codigo, ate):
        with tempfile.TemporaryDirectory() as t:
            parar = threading.Event()
            fio = threading.Thread(target=ligar.cuidar, args=("x", [sys.executable, "-u", "-c", codigo], Path(t), parar, (0.05,)))
            fio.start()
            fim = time.monotonic() + 20
            try:
                while time.monotonic() < fim and not ate((Path(t) / "x.log").read_text("utf8") if (Path(t) / "x.log").exists() else ""):
                    time.sleep(0.05)
            finally:
                parar.set()
                fio.join(20)
            self.assertFalse(fio.is_alive())
            return (Path(t) / "x.log").read_text("utf8")

    def test_religa_o_que_cai(self):
        texto = self.rodar("print('oi'); raise SystemExit(3)", lambda t: t.count("ligando") >= 3)
        self.assertGreaterEqual(texto.count("saiu com 3"), 2)

    def test_para_o_que_esta_ligado(self):
        texto = self.rodar("import time; print('oi'); time.sleep(60)", lambda t: "oi" in t)
        self.assertEqual((texto.count("ligando"), texto.count("saiu")), (1, 0))

    def test_registro_nao_cresce_sem_fim(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "x.log").write_bytes(b"a" * (ligar.MAXIMO + 1))
            ligar.abrir_registro(Path(t), "x").close()
            self.assertEqual(((Path(t) / "x.log").stat().st_size, (Path(t) / "x.antigo.log").stat().st_size), (0, ligar.MAXIMO + 1))


if __name__ == "__main__":
    unittest.main()
