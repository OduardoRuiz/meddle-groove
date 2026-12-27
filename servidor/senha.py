"""A senha do painel. Só o resumo dela (scrypt) fica guardado, em dados/senha-do-painel.json: fora do Git e do backup.
Esqueceu a senha: apague esse arquivo e crie outra. Quem já entrou fica em memória, então religar o servidor pede a senha de novo."""
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

MINIMO, ERROS, ESPERA, VALE = 6, 5, 30, 7 * 24 * 3600


def _resumo(senha, sal):
    return hashlib.scrypt(senha.encode(), salt=sal, n=2 ** 14, r=8, p=1).hex()


class Senha:
    def __init__(self, arquivo, relogio=time.time):
        self.arquivo, self.relogio = Path(arquivo), relogio
        self._sessoes, self._erros, self._livre_em = {}, 0, 0.0

    @property
    def existe(self):
        return self.arquivo.is_file()

    def criar(self, senha):
        if self.existe or len(senha) < MINIMO:
            raise ValueError
        sal, parcial = os.urandom(16), self.arquivo.with_name(self.arquivo.name + ".parcial")
        parcial.write_text(json.dumps(dict(sal=sal.hex(), resumo=_resumo(senha, sal))), encoding="utf8")
        parcial.replace(self.arquivo)

    def falta_esperar(self):
        """Segundos até poder tentar de novo, depois de errar várias vezes seguidas."""
        return max(0, round(self._livre_em - self.relogio()))

    def confere(self, senha):
        g = json.loads(self.arquivo.read_text(encoding="utf8"))
        certa = hmac.compare_digest(_resumo(senha, bytes.fromhex(g["sal"])), g["resumo"])
        self._erros = 0 if certa else self._erros + 1
        if self._erros >= ERROS:
            self._erros, self._livre_em = 0, self.relogio() + ESPERA
        return certa

    def abrir(self):
        agora = self.relogio()
        self._sessoes = {t: ate for t, ate in self._sessoes.items() if ate > agora}
        ficha = secrets.token_urlsafe(32)
        self._sessoes[ficha] = agora + VALE
        return ficha

    def vale(self, ficha):
        return self._sessoes.get(ficha or "", 0) > self.relogio()

    def sair(self, ficha):
        self._sessoes.pop(ficha, None)
