"""O que o Spotify deste computador está tocando, para o modo fone. Roda junto com o ajudante, no PC; quem pergunta ao Windows é o spotify.ps1."""
import asyncio
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger(__name__)
FONE = "/ajudante/fone"
SCRIPT = Path(__file__).with_name("spotify.ps1")
DE_NOVO = 10      # segundos antes de chamar de novo o PowerShell que parou


def chamada():
    """O comando que conta o que toca, ou None fora do Windows."""
    programa = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return [str(programa), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), str(os.getpid())] if sys.platform == "win32" and programa.is_file() else None


class Spotify:
    def __init__(self, comando, de_novo=DE_NOVO):
        self.comando, self.de_novo = comando, de_novo
        self._ultimo, self._lido, self._mudou = None, 0.0, asyncio.Event()

    def agora(self):
        """O último aviso, com a posição trazida para este instante: assim nenhuma hora deste computador precisa viajar."""
        d = dict(self._ultimo)
        if d.get("tocando"):
            d["posicao"] += time.monotonic() - self._lido
        return d

    async def _ler(self):
        while True:
            p = None
            try:
                p = await asyncio.create_subprocess_exec(*self.comando, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                                         stderr=asyncio.subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                while linha := await p.stdout.readline():
                    if not linha.startswith(b"{"):
                        raise ValueError(linha.decode("cp850", "replace").strip()[:200])      # o PowerShell contando o que deu errado
                    self._ultimo, self._lido = json.loads(linha), time.monotonic()
                    self._mudou.set()
                log.warning("a leitura do Spotify parou. Tento de novo")
            except (OSError, ValueError) as erro:
                log.warning("não consegui ler o Spotify: %r", erro)
            finally:
                if p and p.returncode is None:
                    p.kill()
                    await p.wait()
            await asyncio.sleep(self.de_novo)

    async def contar(self, falar):
        """falar(dados) leva cada aviso ao servidor. Só o mais novo interessa: se a rede demorar, os do meio se perdem."""
        lendo = asyncio.create_task(self._ler())
        try:
            while True:
                await self._mudou.wait()
                self._mudou.clear()
                try:
                    await falar(self.agora())
                except Exception as erro:             # o resto do ajudante já avisa que a ligação caiu
                    log.debug("fone: %r", erro)
        finally:
            lendo.cancel()
            await asyncio.gather(lendo, return_exceptions=True)
