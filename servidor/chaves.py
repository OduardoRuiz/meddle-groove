"""Os serviços que o dono desligou em Saúde, e o teste de cada um. Guarda só os desligados: serviço novo nasce ligado.
A biblioteca não desliga: é ela que funciona sem internet."""
import asyncio
import json
import logging
import os
import time
from pathlib import Path

import numpy as np

from .servicos import Som

log = logging.getLogger(__name__)
PODEM = ("shazam", "letra", "lrclib", "itunes", "traducao", "curiosidades")
TAXA, LIMITE = 16000, 30


class Desligado(Exception):
    """O dono desligou este serviço."""


class Chaves:
    def __init__(self, arquivo=None):
        self.arquivo, self.desligados = arquivo and Path(arquivo), set()
        if self.arquivo and self.arquivo.is_file():
            try:
                self.desligados = {n for n in json.loads(self.arquivo.read_text("utf-8")) if n in PODEM}
            except (OSError, TypeError, ValueError) as erro:
                log.warning("não li %s, então tudo fica ligado: %r", self.arquivo.name, erro)

    def ligado(self, nome):
        return nome not in self.desligados

    def mudar(self, nome, ligado):
        if nome not in PODEM:
            raise ValueError(nome)
        novos = self.desligados - {nome} if ligado else self.desligados | {nome}
        if self.arquivo:
            parcial = self.arquivo.with_name(self.arquivo.name + ".parcial")
            parcial.write_text(json.dumps(sorted(novos)), "utf-8")
            os.replace(parcial, self.arquivo)
        self.desligados = novos
        log.info("o dono %s: %s", "ligou" if ligado else "desligou", nome)


def som_de_teste():
    """12 segundos de notas inventadas: o que se testa é se o serviço responde, e não se ele conhece a música."""
    notas = np.repeat([220, 277.2, 329.6, 440, 370, 293.7, 246.9, 311.1] * 6, TAXA // 4)
    t = np.arange(len(notas)) / TAXA
    x = sum(np.sin(2 * np.pi * np.cumsum(notas * k) / TAXA) / k for k in (1, 2, 3))
    return Som((x * 0.15 * (1 - (t * 4 % 1) * 0.8)).astype(np.float32), TAXA, time.time())


async def testar(nome, servicos, busca=None, descobridor=None, fila=None):
    """(respondeu, o que dizer). Faz no máximo uma pergunta, e não gasta a cota do Gemini."""
    if nome in ("biblioteca", "shazam"):
        estado = next((s for s in servicos.saude() if s["nome"] == nome), None)
        if not estado or estado["estado"] == "nao_instalado":
            return False, "Não instalado"
        respondeu, _ = await servicos.consultar(nome, som_de_teste())
        estado = next(s for s in servicos.saude() if s["nome"] == nome)["estado"]
        if respondeu or estado == "ok":      # sem responder e sem defeito: foi consultado há menos de 30 segundos, e ele pede esse intervalo
            return True, "Respondeu" if respondeu else "Respondeu há pouco"
        return False, "Em pausa, volta sozinho" if estado == "pausa" else "Não respondeu"
    if nome == "letra":
        s = descobridor.saude() if descobridor else None
        return (True, "Pronto") if s and s["estado"] == "ok" else (False, {"falha": "Falhou na última vez", "pausa": "O PC do Gemini está desligado"}.get(s and s["estado"], "Não instalado"))
    if nome in ("traducao", "curiosidades"):
        return (True, "PC ligado") if fila and fila.saude()["ligado"] else (False, "O PC do Gemini está desligado")
    if nome in ("lrclib", "itunes"):
        try:
            await asyncio.wait_for(busca.testar(nome), LIMITE)
            return True, "Respondeu"
        except Exception as erro:
            log.warning("teste de %s: %r", nome, erro)
            return False, "Não respondeu"
    raise ValueError(nome)
