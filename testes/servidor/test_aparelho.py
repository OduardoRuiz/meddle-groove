"""As medidas do aparelho, com arquivos de mentira iguais aos do Linux da TV Box."""
import tempfile
import unittest
from pathlib import Path

from servidor.aparelho import medir


class TesteAparelho(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.raiz = Path(t.name)

    def escreve(self, caminho, texto):
        a = self.raiz / caminho
        a.parent.mkdir(parents=True, exist_ok=True)
        a.write_text(texto)

    def test_como_na_caixa(self):
        self.escreve("sys/class/thermal/thermal_zone0/temp", "71200\n")
        self.escreve("sys/class/thermal/thermal_zone1/temp", "68\n")
        self.escreve("sys/class/thermal/thermal_zone2/temp", "")
        self.escreve("proc/meminfo", "MemTotal:        1000 kB\nMemFree:  1 kB\nMemAvailable:     400 kB\n")
        self.escreve("dados/capas/1.jpg", "x" * 100)
        m = medir(self.raiz / "dados", self.raiz)
        self.assertEqual((m["temperatura"], m["memoria"], m["biblioteca"]), (71, {"total": 1024000, "livre": 409600}, 100))
        self.assertGreater(m["disco"]["total"], m["disco"]["livre"])

    def test_o_que_nao_da_para_medir_vem_vazio(self):
        m = medir(self.raiz / "nao_existe", self.raiz)
        self.assertEqual((m["temperatura"], m["memoria"], m["disco"], m["biblioteca"]), (None, None, None, 0))

    def test_neste_computador(self):
        m = medir(self.raiz)["memoria"]
        self.assertGreater(m["total"], m["livre"])


if __name__ == "__main__":
    unittest.main()
