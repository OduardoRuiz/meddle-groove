"""O PC guarda os backups da TV Box. Sem rede: o ssh e o scp são de mentira."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from utilidades.copiar_backups import FICAM, copiar


class TesteCopiar(unittest.TestCase):
    def test_traz_so_o_novo_e_guarda_os_ultimos(self):
        with tempfile.TemporaryDirectory() as t:
            la = [f"2026-12-{d:02d}_03-00-00-{k}.zip" for d in range(1, 21) for k in ("auto", "sons")] + ["../fora.zip", "outro.txt"]
            pedidos = []

            def rodar(programa, *resto):
                if programa == "ssh":
                    return "\n".join(la)
                pedidos.append(resto[-2])
                with zipfile.ZipFile(resto[-1], "w") as z:
                    z.writestr("a", "b")
            self.assertEqual(len(copiar("caixa", Path(t) / "b", rodar)), 40)
            nomes = sorted(a.name for a in (Path(t) / "b").iterdir())
            self.assertEqual((len(nomes), nomes[0]), (2 * FICAM, "2026-12-07_03-00-00-auto.zip"))
            la[:] = nomes + ["2026-12-21_03-00-00-auto.zip"]
            self.assertEqual(copiar("caixa", Path(t) / "b", rodar), la[-1:])

    def test_estragado_nao_entra(self):
        with tempfile.TemporaryDirectory() as t:
            def rodar(programa, *resto):
                if programa == "ssh":
                    return "a-auto.zip"
                Path(resto[-1]).write_bytes(b"cortado")
            with self.assertRaises(zipfile.BadZipFile):
                copiar("caixa", Path(t), rodar)
            self.assertEqual(list(Path(t).glob("*.zip")), [])


if __name__ == "__main__":
    unittest.main()
