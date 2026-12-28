"""A biblioteca própria: o que já tocou aqui é reconhecido sem internet.

Quem procura é o programa meddle_olaf (servidor/olaf), num processo à parte: se ele falhar, o servidor continua."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import Resultado


def achar_programa(pasta):
    """O programa compilado para esta máquina, ou None."""
    nome = "meddle_olaf.exe" if sys.platform == "win32" else "meddle_olaf"
    caminho = Path(pasta) / nome
    return caminho if caminho.is_file() else None


DEMAIS = 900    # segundos. O normal é menos de um minuto: travado, seguraria o backup e todo o aprendizado
SOBRA = 10      # segundos além da duração conhecida que ainda podem ser da música


class Biblioteca:
    nome = "biblioteca"

    def __init__(self, programa, pasta, banco, combinacoes=5):
        self.programa, self.pasta, self.banco, self.combinacoes = str(programa), Path(pasta), banco, combinacoes
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.pista = None
        self.escrevendo = asyncio.Lock()       # o backup dos sons também o usa

    async def _rodar(self, comando, valor, amostras, com_calma=False):
        chamada, extra = [self.programa, comando, str(self.pasta), str(valor)], {}
        if sys.platform == "win32":
            extra["creationflags"] = subprocess.CREATE_NO_WINDOW | (subprocess.BELOW_NORMAL_PRIORITY_CLASS if com_calma else 0)
        elif com_calma:
            chamada = ["nice", "-n", "10", *chamada]
        p = await asyncio.create_subprocess_exec(*chamada, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.PIPE, **extra)
        try:
            saida, erro = await p.communicate(amostras.astype("<i2", copy=False).tobytes())
        finally:
            if p.returncode is None:   # passou do tempo ou o servidor está desligando
                p.kill()
                await p.wait()
        if p.returncode:
            raise OSError(f"meddle_olaf saiu com {p.returncode}: {erro.decode(errors='replace').strip()[:200]}")
        return saida.decode()

    async def candidatas(self, som):
        """(id da impressão, nota, acertos, posição, velocidade), da melhor para a pior."""
        if not (self.pasta / "data.mdb").exists():
            return []
        x = (np.clip(som.amostras, -1, 1) * 32767).astype(np.int16)
        linhas = (await self._rodar("consultar", self.combinacoes, x)).splitlines()
        achadas = [(int(i), float(nota), int(n), float(pos), float(vel)) for i, nota, n, pos, vel in (l.split("\t") for l in linhas)]
        return sorted(achadas, key=lambda c: -c[1])

    async def reconhecer(self, som):
        self.pista = pista = None
        for id_, _nota, _acertos, posicao, velocidade in await self.candidatas(som):
            i = self.banco.impressao(id_)
            if i and i["musica_id"]:   # o Olaf pode conhecer impressões sem nome ou que já não existem aqui
                ponto, dura = i["inicio"] + i["velocidade"] * posicao, self.banco.musica(i["musica_id"])["duracao"]
                if dura and not 0 <= ponto + len(som.amostras) / som.taxa / 2 <= dura + SOBRA:
                    continue           # o som aprendido vai além da música: este pedaço é da faixa emendada nela
                self.pista = None          # o descobridor também pergunta aqui, e pode ter deixado a dele
                return Resultado(self.nome, ponto, i["velocidade"] * velocidade, musica_id=i["musica_id"], impressao=id_)
            if i and pista is None:
                pista = (id_, posicao, velocidade)
        self.pista = pista
        return None

    async def guardar(self, impressao_id, amostras):
        async with self.escrevendo:
            await asyncio.wait_for(self._rodar("guardar", impressao_id, amostras, com_calma=True), DEMAIS)

    def tamanho(self):
        arquivo = self.pasta / "data.mdb"
        return os.path.getsize(arquivo) if arquivo.exists() else 0
