"""A rotina da madrugada: guarda as traduções para a hora em que ninguém usa a cota, com um limite por noite.
De dia só sai a tradução da música que está na tela. As curiosidades saem a qualquer hora, sem limite, enquanto houver cota. Quem decide é o servidor (servidor/fila.py); o ajudante só faz o que recebe."""
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)
CINCO_HORAS = 0.1     # parte da cota de 5 horas que fica sempre livre


class Madrugada:
    """limites: {serviço: quantos por noite}. A conta fica em arquivo, para religar o servidor no meio não começar outra noite."""
    def __init__(self, arquivo, hora, ate, limites, cota_minima, relogio=time.time):
        if not 0 <= hora < ate <= 24:
            raise ValueError("[madrugada]: 'hora' precisa vir antes de 'ate', no mesmo dia")
        self.arquivo, self.hora, self.ate, self.limites, self.cota_minima, self.relogio = Path(arquivo), hora, ate, limites, cota_minima / 100, relogio
        try:
            self._feito = json.loads(self.arquivo.read_text("utf8"))
            self._feito = {"dia": str(self._feito["dia"]), "saiu": {s: int(self._feito["saiu"].get(s, 0)) for s in limites}}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self._feito = {"dia": "", "saiu": dict.fromkeys(limites, 0)}

    def _noite(self):
        """O dia da noite de agora, ou None fora do horário."""
        d = datetime.fromtimestamp(self.relogio())
        return d.strftime("%Y-%m-%d") if self.hora <= d.hour < self.ate else None

    def _saiu(self, servico):
        return self._feito["saiu"][servico] if self._feito["dia"] == self._noite() else 0

    def sem_cota(self, cota):
        """O que falta de cota, a qualquer hora. Vazio: tem."""
        if not cota:                                     # sem saber quanto resta, não arrisca
            return "sem_cota_conhecida"
        return "cota_baixa" if cota["semana"]["resta"] <= self.cota_minima or cota["cinco_horas"]["resta"] <= CINCO_HORAS else ""

    def motivo(self, cota):
        """Por que não trabalha agora. Vazio: pode trabalhar."""
        if not self._noite():
            return "fora_da_hora"
        if falta := self.sem_cota(cota):
            return falta
        return "limite" if all(self._saiu(s) >= n for s, n in self.limites.items()) else ""

    def deixa(self, servico, cota):
        return not self.motivo(cota) and self._saiu(servico) < self.limites[servico]

    def contar(self, servico):
        """Conta o que saiu, e não o que voltou certo: a tentativa que falha também gasta cota."""
        if not (noite := self._noite()):
            return
        if self._feito["dia"] != noite:
            self._feito = {"dia": noite, "saiu": dict.fromkeys(self.limites, 0)}
        self._feito["saiu"][servico] += 1
        try:
            novo = self.arquivo.with_suffix(".novo")
            novo.write_text(json.dumps(self._feito), "utf8")
            os.replace(novo, self.arquivo)
        except OSError as erro:
            log.warning("não consegui guardar a conta da madrugada: %s", erro)

    def saude(self, cota):
        return {"hora": self.hora, "ate": self.ate, "motivo": self.motivo(cota), "sem_cota": self.sem_cota(cota), "ultima": self._feito if self._feito["dia"] else None}
