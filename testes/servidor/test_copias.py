"""O backup: fazer, podar, levar a outro lugar e restaurar, com arquivos de mentira. No fim, o servidor de verdade se restaura sozinho."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from servidor.banco import Banco
from servidor.copias import Copias

RAIZ = Path(__file__).resolve().parents[2]


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.raiz = Path(t.name)
        self.dados, self.outra = self.raiz / "dados", self.raiz / "outro disco"
        for nome, texto in {"dados/capas/1.jpg": "capa um", "dados/app/chave.jks": "chave do app", "dados/impressoes/data.mdb": "sons", "dados/senha-do-painel.json": "senha",
                            "dados/chave-do-ajudante.txt": "chave", "dados/playlist.json": "[]", "PROJETO.md": "projeto", "catalogo/catalogo.csv": "discos", "dados/capas/estranho.txt": "não é nosso"}.items():
            a = self.raiz / nome
            a.parent.mkdir(parents=True, exist_ok=True)
            a.write_text(texto)
        with self.banco() as b:
            b.criar_musica("Tideline", "The Slow Lanterns")
        self.hora = datetime(2026, 12, 27, 15, 0).timestamp()
        self.copias = self.nova()

    def nova(self, outra=""):
        return Copias(self.dados, self.raiz, outra, relogio=lambda: self.hora)

    def banco(self):
        b = Banco(self.dados / "meddle.db")

        class Aberto:
            def __enter__(_):
                return b

            def __exit__(_, *a):
                b.fechar()
        return Aberto()

    def titulos(self):
        with self.banco() as b:
            return [r["titulo"] for r in b.c.execute("SELECT titulo FROM musica ORDER BY id")]

    def tipos(self):
        return [c["tipo"] for c in self.copias.lista()]


class TesteCopias(Base):
    async def test_o_que_vai_dentro(self):
        aberto = Banco(self.dados / "meddle.db")            # com o servidor ligado e gravação ainda no diário
        self.addCleanup(aberto.fechar)
        aberto.criar_musica("Nova", "Banda")
        nome = await self.copias.fazer()
        with zipfile.ZipFile(self.copias.arquivo(nome)) as z:
            self.assertEqual(sorted(z.namelist()), ["app/chave.jks", "capas/1.jpg", "documentos/PROJETO.md", "documentos/catalogo/catalogo.csv", "documentos/dados/playlist.json", "meddle.db"])
            z.extract("meddle.db", self.raiz / "fora")
        b = Banco(self.raiz / "fora" / "meddle.db")
        self.addCleanup(b.fechar)
        self.assertEqual(b.c.execute("SELECT count(*) FROM musica").fetchone()[0], 2)
        self.assertEqual([a.name for a in self.copias.pasta.iterdir()], [nome])          # nada pela metade ficou

    async def test_hora_certa_e_poda(self):
        self.assertEqual(self.copias._vencidas(), ["auto", "sons"])
        for t in self.copias._vencidas():
            await self.copias.fazer(t)
        self.assertEqual(self.copias._vencidas(), [])
        self.hora = datetime(2026, 12, 28, 3, 59).timestamp()
        self.assertEqual(self.copias._vencidas(), [])
        self.hora = datetime(2026, 12, 28, 4, 0).timestamp()
        self.assertEqual(self.copias._vencidas(), ["auto"])
        for _ in range(9):
            await self.copias.fazer("auto")
            self.hora += 86400
        self.assertEqual((self.tipos().count("auto"), self.tipos().count("sons")), (7, 1))
        self.assertEqual(self.copias._vencidas(), ["auto", "sons"])
        await self.copias.fazer("sons")
        ultimo = self.hora
        dias = [d for d in range(1, 9) for self.hora in [ultimo + d * 86400] if "sons" in self.copias._vencidas()]
        self.assertEqual(dias[0], 7)

    async def test_segundo_lugar_fora_do_ar_recebe_depois(self):
        self.outra.write_text("não é pasta")
        self.copias = self.nova(str(self.outra))
        nome = await self.copias.fazer()
        s = self.copias.saude()
        self.assertEqual((s["erro"], bool(s["erro_outra"]), s["copias"][0]["em_dois"]), ("", True, False))
        self.outra.unlink()
        self.copias._levar()
        self.assertEqual((self.copias.saude()["erro_outra"], self.copias.lista()[0]["em_dois"]), ("", True))
        self.assertEqual((self.outra / nome).read_bytes(), (self.copias.pasta / nome).read_bytes())

    async def test_restaurar(self):
        self.copias.pedido = await self.copias.fazer()
        with self.banco() as b:
            b.apagar_musica(1)
            b.criar_musica("Depois", "Banda")
            b.criar_impressao(30)
            b.criar_impressao(30)
        (self.dados / "capas" / "1.jpg").unlink()
        self.hora += 60
        self.copias.aplicar()
        self.assertEqual(self.copias.restaurada["erro"], "")
        self.assertEqual((self.titulos(), (self.dados / "capas" / "1.jpg").read_text()), (["Tideline"], "capa um"))
        with self.banco() as b:                              # os ids seguem adiante: o Olaf já conhece os sons 1 e 2
            self.assertEqual((b.criar_impressao(30), b.criar_musica("X", "Y")), (3, 3))
        self.assertEqual((self.dados / "senha-do-painel.json").read_text(), "senha")
        antes = next(c["nome"] for c in self.copias.lista() if c["tipo"] == "antes")
        self.hora += 60
        self.copias.pedido = antes                           # arrependeu-se: volta ao que era
        self.copias.aplicar()
        self.assertEqual(self.titulos(), ["Depois"])

    async def test_restaurar_a_mais_velha_nao_a_apaga(self):
        for _ in range(5):
            velha = self.copias._fazer("antes")
            self.hora += 60
        velha = self.copias.lista()[-1]["nome"]
        self.copias.pedido = velha
        self.copias.aplicar()
        self.assertEqual(self.copias.restaurada, {"nome": velha, "erro": ""})
        self.assertTrue(self.copias.arquivo(velha))

    async def test_em_outro_aparelho_os_sons_voltam(self):
        nome = await self.copias.fazer()
        with self.banco() as b:                              # aprendeu mais entre uma cópia e outra: os sons vão além do banco restaurado
            for _ in range(4):
                b.criar_impressao(30)
        await self.copias.fazer("sons")
        guardadas = self.copias.pasta
        self.dados = self.raiz / "caixa"
        shutil.copytree(guardadas, self.dados / "backups")
        self.copias = self.nova()
        self.copias.pedido = nome
        with self.banco():
            pass
        self.copias.aplicar()
        self.assertEqual((self.titulos(), (self.dados / "impressoes" / "data.mdb").read_text()), (["Tideline"], "sons"))
        with self.banco() as b:
            self.assertEqual(b.criar_impressao(30), 5)

    async def test_copia_estragada_nao_muda_nada(self):
        nome = await self.copias.fazer()
        a = self.copias.arquivo(nome)
        bom = a.read_bytes()
        for ruim in (bom[:-200], bom[:400] + b"xxxxxxxx" + bom[408:], b""):
            a.write_bytes(ruim)
            with self.assertRaises(Exception):
                self.copias.conferir(nome)
            self.copias.pedido = nome
            with self.assertLogs("servidor.copias", "ERROR"):
                self.copias.aplicar()
            self.assertTrue(self.copias.restaurada["erro"])
            self.assertEqual((self.titulos(), self.tipos()), (["Tideline"], ["manual"]))

    async def test_falha_na_ultima_hora_nao_muda_nada(self):
        self.copias.pedido = await self.copias.fazer()
        with self.banco() as b:
            b.criar_musica("Depois", "Banda")
        de_verdade = os.replace

        def replace(a, b):
            if Path(b).name == "meddle.db":
                raise PermissionError("arquivo em uso")
            de_verdade(a, b)
        self.hora += 60
        with patch("servidor.copias.os.replace", replace), self.assertLogs("servidor.copias", "ERROR"):
            self.copias.aplicar()
        self.assertEqual(self.titulos(), ["Tideline", "Depois"])

    def test_nome_de_fora(self):
        for nome in ("../meddle.db", "..", "2026-12-27_15-00-00-auto.zip", "2026-12-27_15-00-00-auto.zip/../../x"):
            self.assertIsNone(self.copias.arquivo(nome))


class TesteServidorInteiro(Base):
    async def test_restaura_pelo_painel_e_volta_sozinho(self):
        """python -m servidor de verdade: faz o backup, muda a biblioteca, restaura e o mesmo processo volta com o banco antigo."""
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        for de_mentira in ("senha-do-painel.json", "chave-do-ajudante.txt", "impressoes/data.mdb"):
            (self.dados / de_mentira).unlink()
        config = self.raiz / "c.toml"
        config.write_text(f'[servidor]\nporta = {porta}\ndados = "{self.dados.as_posix()}"\n[microfone]\nligado = false\n[reconhecimento]\nordem = ["biblioteca"]\n', encoding="utf8")
        p = subprocess.Popen([sys.executable, "-m", "servidor", str(config)], cwd=RAIZ, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(lambda: subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True) if sys.platform == "win32" else p.kill())
        site, cookie = f"http://127.0.0.1:{porta}", None

        def pede(metodo, caminho, **corpo):
            r = urllib.request.Request(site + caminho, json.dumps(corpo).encode() if metodo != "GET" else None,
                                       {"X-Meddle-Groove": "1", "Content-Type": "application/json", **({"Cookie": cookie} if cookie else {})}, method=metodo)
            return urllib.request.urlopen(r, timeout=5)

        def espera(condicao):
            fim = time.monotonic() + 25
            while time.monotonic() < fim:
                try:
                    s = json.load(pede("GET", "/saude"))
                    if condicao(s):
                        return s
                except OSError:
                    pass
                time.sleep(0.1)
            self.fail("o servidor não voltou")
        espera(lambda s: s["musicas"] == 1)
        cookie = pede("POST", "/painel/api/entrar", senha="senha de teste").headers["Set-Cookie"].split(";")[0]
        nome = json.load(pede("POST", "/painel/api/backup"))["nome"]
        guardado, cookie = cookie, None
        with self.assertRaises(urllib.error.HTTPError) as recusa:           # sem a senha, ninguém baixa
            pede("GET", f"/painel/api/backup/{nome}")
        self.assertEqual(recusa.exception.code, 401)
        cookie = guardado
        self.assertTrue(pede("GET", f"/painel/api/backup/{nome}").read().startswith(b"PK"))
        pede("DELETE", "/painel/api/musica/1")
        espera(lambda s: s["musicas"] == 0)
        pede("POST", f"/painel/api/backup/{nome}/restaurar")
        s = espera(lambda s: s["musicas"] == 1)
        self.assertEqual(s["backup"]["restaurada"], {"nome": nome, "erro": ""})
        self.assertEqual([c["tipo"] for c in s["backup"]["copias"]], ["antes", "manual"])
        self.assertIsNone(p.poll())


if __name__ == "__main__":
    unittest.main()
