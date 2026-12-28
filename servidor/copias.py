"""O backup. Cada cópia é um .zip em dados/backups, que se restaura aqui ou em outro aparelho (é só pôr o arquivo na mesma pasta).

Todo dia às 04:00, ou assim que o servidor ligar depois disso: o banco, as capas, as músicas sem nome e os documentos que não vão para o Git.
Junto, num arquivo à parte: os sons aprendidos, que são grandes. Se faltarem na hora de restaurar, voltam junto.
A chave do ajudante e a senha do painel ficam de fora: cada aparelho cria as suas.

Restaurar troca os arquivos com o servidor parado (servidor/__main__.py para, chama aplicar() e liga de novo), para nada na memória ficar velho."""
import asyncio
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from .banco import Banco

log = logging.getLogger(__name__)
HORA = 4                                   # da madrugada
GUARDAR = {"auto": 7, "manual": 5, "antes": 5, "sons": 2}       # quantas de cada tipo ficam
DESCANSO, INSISTIR = 120, 3600             # segundos: depois de ligar, e depois de uma falha
NOME = re.compile(r"(\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)-(auto|manual|antes|sons)\.zip")
VOLTA = re.compile(r"(capas/\d+(-\d+)?\.(jpg|png)|sem_nome/\d+(-trecho)?\.wav)")     # o que restaurar pode escrever, além do banco e dos sons
DOCUMENTOS = ("CLAUDE.md", "PROJETO.md", "PASSOS.md", "configuracao.toml", "catalogo/*", "dados/playlist.json")


def _tirar_foto(arquivo, destino):
    """Cópia do banco com o servidor ligado, pela rotina do próprio SQLite."""
    de, para = sqlite3.connect(arquivo), sqlite3.connect(destino)
    try:
        de.backup(para)
        para.execute("PRAGMA journal_mode = DELETE")
    finally:
        de.close()
        para.close()


def _por(z, arquivo, nome):
    try:
        z.write(arquivo, nome)
    except FileNotFoundError:
        pass            # apagado no meio da cópia


class Copias:
    def __init__(self, dados, raiz, outra_pasta="", relogio=time.time):
        """outra_pasta: um segundo lugar, de preferência em outro disco. Vazio: só em dados/backups."""
        self.dados, self.raiz, self.relogio = Path(dados), Path(raiz), relogio
        self.pasta, self.outra = self.dados / "backups", Path(outra_pasta) if outra_pasta else None
        self.pasta.mkdir(parents=True, exist_ok=True)
        for sobra in self.pasta.glob("*.parcial"):         # o servidor caiu no meio
            sobra.unlink()
        for sobra in self.pasta.glob("meio-*"):
            shutil.rmtree(sobra, ignore_errors=True)
        self.biblioteca = None             # quem escreve os sons: a cópia deles espera a vez
        self.pedido = None                 # nome da cópia a restaurar quando o servidor parar
        self.erro, self.erro_outra, self.restaurada = "", "", None
        self._uma = threading.RLock()      # uma de cada vez, mesmo que o servidor pare no meio de uma

    # --- o que há ---
    def lista(self):
        """Da mais nova para a mais velha."""
        achadas = []
        for a in self.pasta.iterdir():
            if n := NOME.fullmatch(a.name):
                try:
                    tamanho = a.stat().st_size
                except FileNotFoundError:          # a poda, em outra linha de execução, acabou de tirar
                    continue
                achadas.append({"nome": a.name, "tipo": n[2], "em": datetime.strptime(n[1], "%Y-%m-%d_%H-%M-%S").timestamp(), "tamanho": tamanho,
                                "em_dois": self._esta_la(a.name)})
        return sorted(achadas, key=lambda c: -c["em"])

    def _esta_la(self, nome):
        try:
            return bool(self.outra) and (self.outra / nome).is_file()
        except OSError:            # o segundo lugar está fora do ar
            return False

    def saude(self):
        return {"copias": self.lista(), "erro": self.erro, "erro_outra": self.erro_outra, "outra_pasta": bool(self.outra), "restaurada": self.restaurada}

    def arquivo(self, nome):
        """O caminho de uma cópia nossa, ou None. O nome vem da rede."""
        return self.pasta / nome if NOME.fullmatch(nome) and (self.pasta / nome).is_file() else None

    # --- fazer ---
    def _meio(self):
        return tempfile.TemporaryDirectory(dir=self.pasta, prefix="meio-")

    def _fazer(self, tipo, poupar=None):
        """poupar: nome da cópia que está sendo restaurada, que não pode sair agora."""
        with self._uma:
            nome = self._escrever_copia(tipo)
            self._podar(self.pasta, tipo, poupar)
            self._levar()
            return nome

    def _podar(self, pasta, tipo, poupar=None):
        mesmas = sorted(a.name for a in pasta.iterdir() if (n := NOME.fullmatch(a.name)) and n[2] == tipo)
        for velha in mesmas[:-GUARDAR[tipo]]:
            if velha != poupar:
                (pasta / velha).unlink()

    def _faltam_la(self):
        """Só as que a poda de lá manteria."""
        lista = self.lista()
        return [c for t in GUARDAR for c in [c for c in lista if c["tipo"] == t][:GUARDAR[t]] if not c["em_dois"]]

    def _levar(self):
        """Leva ao segundo lugar o que falta lá. Se ele estiver fora do ar, a cópia daqui vale e a de lá segue depois."""
        if not self.outra:
            return
        with self._uma:
            try:
                self.outra.mkdir(parents=True, exist_ok=True)
                for c in self._faltam_la():
                    parcial = self.outra / f"{c['nome']}.parcial"
                    try:
                        shutil.copy2(self.pasta / c["nome"], parcial)
                        os.replace(parcial, self.outra / c["nome"])
                    finally:
                        parcial.unlink(missing_ok=True)
                for tipo in GUARDAR:
                    self._podar(self.outra, tipo)
                self.erro_outra = ""
            except OSError as erro:
                if not self.erro_outra:
                    log.warning("não levei o backup ao segundo lugar: %r", erro)
                self.erro_outra = repr(erro)[:200]

    def _ultimo_id(self):
        c = sqlite3.connect(self.dados / "meddle.db")
        try:
            return (c.execute("SELECT seq FROM sqlite_sequence WHERE name = 'impressao'").fetchone() or (0,))[0]
        finally:
            c.close()

    def _escrever_copia(self, tipo):
        nome = f"{datetime.fromtimestamp(self.relogio()):%Y-%m-%d_%H-%M-%S}-{tipo}.zip"
        parcial = self.pasta / f"{nome}.parcial"
        try:
            with self._meio() as t, zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED) as z:
                if tipo == "sons":
                    z.write(self.dados / "impressoes" / "data.mdb", "impressoes/data.mdb")
                    z.writestr("ultimo_id.txt", str(self._ultimo_id()))       # lido depois dos sons: nunca é menor que o último deles
                else:
                    _tirar_foto(self.dados / "meddle.db", Path(t) / "meddle.db")
                    z.write(Path(t) / "meddle.db", "meddle.db")
                    for pasta in ("capas", "sem_nome"):
                        for a in sorted((self.dados / pasta).glob("*")):
                            if VOLTA.fullmatch(f"{pasta}/{a.name}"):
                                _por(z, a, f"{pasta}/{a.name}")
                    for a in sorted((self.dados / "app").glob("*")):       # sem a chave que assina o app, só desinstalando para atualizar
                        _por(z, a, f"app/{a.name}")
                    for forma in DOCUMENTOS:
                        for a in sorted(self.raiz.glob(forma)):
                            if a.is_file():
                                _por(z, a, f"documentos/{a.relative_to(self.raiz).as_posix()}")
            os.replace(parcial, self.pasta / nome)
        finally:
            parcial.unlink(missing_ok=True)
        return nome

    async def fazer(self, tipo="manual"):
        try:
            if tipo == "sons" and self.biblioteca:
                async with self.biblioteca.escrevendo:        # sem ninguém escrevendo, o arquivo está inteiro
                    nome = await asyncio.to_thread(self._fazer, tipo)
            else:
                nome = await asyncio.to_thread(self._fazer, tipo)
        except Exception as erro:
            self.erro = repr(erro)[:200]
            raise
        self.erro = ""
        log.info("backup feito: %s", nome)
        return nome

    def _vencidas(self):
        """Os tipos que já passaram da hora."""
        agora, ultima = datetime.fromtimestamp(self.relogio()), {}
        for c in reversed(self.lista()):
            ultima[c["tipo"]] = c["em"]
        marca = agora.replace(hour=HORA, minute=0, second=0, microsecond=0)
        if marca > agora:
            marca -= timedelta(days=1)
        return [t for t, vencida in (("auto", ultima.get("auto", 0) < marca.timestamp()),
                                     ("sons", ultima.get("sons", 0) < marca.timestamp() and (self.dados / "impressoes" / "data.mdb").is_file())) if vencida]

    async def rodar(self, descanso=DESCANSO):
        await asyncio.sleep(descanso)
        while True:
            espera = 60
            for tipo in self._vencidas():
                try:
                    await self.fazer(tipo)
                except Exception as erro:
                    log.warning("o backup falhou: %r. Tento de novo daqui a uma hora", erro)
                    espera = INSISTIR
            if self.outra and self._faltam_la():
                await asyncio.to_thread(self._levar)
            await asyncio.sleep(espera)

    # --- restaurar ---
    def _preparar(self, nome, pasta):
        """Tira o banco da cópia, confere e atualiza para a versão de hoje. Erro aqui não mexeu em nada."""
        novo = Path(pasta) / "meddle.db"
        with zipfile.ZipFile(self.pasta / nome) as z:
            if z.testzip():
                raise ValueError("o arquivo está estragado")
            with z.open("meddle.db") as de, open(novo, "wb") as para:
                shutil.copyfileobj(de, para)
        c = sqlite3.connect(novo)
        try:
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("o banco da cópia está estragado")
        finally:
            c.close()
        Banco(novo).fechar()
        return novo

    def conferir(self, nome):
        """Erro se a cópia não puder ser restaurada."""
        with self._meio() as t:
            self._preparar(nome, t)

    def aplicar(self):
        """Com o servidor parado. Se algo der errado, fica tudo como estava."""
        nome, self.pedido = self.pedido, None
        try:
            with self._uma, self._meio() as t:
                novo = self._preparar(nome, t)
                self._fazer("antes", poupar=nome)
                sons = None if (self.dados / "impressoes" / "data.mdb").exists() else next((c["nome"] for c in self.lista() if c["tipo"] == "sons"), None)
                self._seguir_contagem(novo, sons)
                with zipfile.ZipFile(self.pasta / nome) as z:
                    for i in z.infolist():
                        if VOLTA.fullmatch(i.filename):
                            self._escrever(z, i.filename)
                if sons:
                    with zipfile.ZipFile(self.pasta / sons) as z:
                        self._escrever(z, "impressoes/data.mdb")
                for resto in ("meddle.db-wal", "meddle.db-shm"):       # um diário do banco velho estragaria o novo
                    (self.dados / resto).unlink(missing_ok=True)
                os.replace(novo, self.dados / "meddle.db")             # por último, e de uma vez só
            self.restaurada = {"nome": nome, "erro": ""}
            log.info("backup restaurado: %s", nome)
        except Exception as erro:
            self.restaurada = {"nome": nome, "erro": repr(erro)[:200]}
            log.error("não restaurei %s: %r", nome, erro)

    def _escrever(self, z, nome):
        destino = self.dados / nome
        destino.parent.mkdir(parents=True, exist_ok=True)
        parcial = destino.with_name(destino.name + ".parcial")
        try:
            with z.open(nome) as de, open(parcial, "wb") as para:
                shutil.copyfileobj(de, para)
            os.replace(parcial, destino)
        finally:
            parcial.unlink(missing_ok=True)

    def _seguir_contagem(self, novo, sons):
        """Os ids novos continuam de onde estavam. Voltar a contagem daria a uma música nova o id de um som que o Olaf já conhece como outra.
        sons: a cópia dos sons que volta junto. Ela pode ser mais nova que o banco restaurado."""
        velho, contagem, c = self.dados / "meddle.db", [], sqlite3.connect(novo)
        try:
            if sons:
                with zipfile.ZipFile(self.pasta / sons) as z:
                    contagem.append(("impressao", int(z.read("ultimo_id.txt"))))
            if velho.exists():
                v = sqlite3.connect(velho)
                try:
                    contagem += v.execute("SELECT name, seq FROM sqlite_sequence").fetchall()
                    v.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                finally:
                    v.close()
            with c:
                for tabela, n in contagem:
                    if not c.execute("UPDATE sqlite_sequence SET seq = max(seq, ?) WHERE name = ?", (n, tabela)).rowcount:
                        c.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (tabela, n))
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            c.close()
