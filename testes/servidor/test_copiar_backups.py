"""O PC guarda os backups da TV Box. Sem rede: o ssh e o scp são de mentira."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from utilidades.copiar_backups import FICAM, copiar, guardar_documentos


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

    def test_os_automaticos_nao_tiram_os_manuais(self):
        with tempfile.TemporaryDirectory() as t:
            for d in range(1, 21):
                (Path(t) / f"2026-12-{d:02d}-auto.zip").touch()
            (Path(t) / "2026-11-01-manual.zip").touch()
            copiar("caixa", Path(t), lambda *_: "")
            self.assertEqual((len(list(Path(t).glob("*-auto.zip"))), len(list(Path(t).glob("*-manual.zip")))), (FICAM, 1))

    def test_estragado_nao_entra(self):
        with tempfile.TemporaryDirectory() as t:
            def rodar(programa, *resto):
                if programa == "ssh":
                    return "a-auto.zip"
                Path(resto[-1]).write_bytes(b"cortado")
            with self.assertRaises(zipfile.BadZipFile):
                copiar("caixa", Path(t), rodar)
            self.assertEqual(list(Path(t).iterdir()), [])

    def test_documentos_so_quando_mudam(self):
        with tempfile.TemporaryDirectory() as t:
            raiz, pasta = Path(t), Path(t) / "dados" / "backups-do-pc"
            (raiz / "dados" / "app").mkdir(parents=True)
            (raiz / "dados" / "app" / "chave.jks").write_bytes(b"k")
            (raiz / "PROJETO.md").write_text("um", "utf8")
            nome = guardar_documentos(raiz, pasta)
            self.assertIsNone(guardar_documentos(raiz, pasta))
            (raiz / "PROJETO.md").write_text("dois", "utf8")
            self.assertEqual(guardar_documentos(raiz, pasta)[-15:], nome[-15:])
            with zipfile.ZipFile(sorted(pasta.glob("*.zip"))[-1]) as z:
                self.assertEqual((sorted(z.namelist()), z.read("documentos/PROJETO.md")), (["app/chave.jks", "documentos/PROJETO.md"], b"dois"))


if __name__ == "__main__":
    unittest.main()
