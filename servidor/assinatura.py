"""A conversa entre o servidor e o ajudante. Os dois têm a mesma chave, e ela nunca viaja: cada mensagem vai assinada com ela.

O servidor só atende quem assina certo, e o ajudante só aceita resposta assinada para a pergunta que ele acabou de fazer.
A assinatura prova quem mandou e que nada mudou no caminho. Ela não esconde o texto: na rede de casa, a letra passa aberta."""
import hashlib
import hmac
import secrets
from collections import deque
from pathlib import Path

VEZ, ASSINATURA = "X-Meddle-Vez", "X-Meddle-Assinatura"


def criar_ou_ler(arquivo):
    arquivo = Path(arquivo)
    if not arquivo.is_file():
        parcial = arquivo.with_name(arquivo.name + ".parcial")
        parcial.write_text(secrets.token_urlsafe(32), "utf8")
        parcial.replace(arquivo)
    return ler(arquivo)


def ler(arquivo):
    chave = Path(arquivo).read_text("utf8").strip()
    if len(chave) < 32:
        raise ValueError(f"a chave em {arquivo} está vazia ou cortada")
    return chave.encode()


def _conta(chave, *partes):
    h = hmac.new(chave, digestmod=hashlib.sha256)
    for p in partes:
        p = p if isinstance(p, bytes) else str(p).encode()
        h.update(len(p).to_bytes(8, "big") + p)      # com o tamanho, duas partes não se confundem com uma
    return h.hexdigest()


def da_pergunta(chave, metodo, caminho, vez, corpo):
    return _conta(chave, "pergunta", metodo, caminho, vez, corpo)


def da_resposta(chave, caminho, vez, situacao, corpo):
    return _conta(chave, "resposta", caminho, vez, situacao, corpo)


def confere(certa, veio):
    return hmac.compare_digest(certa.encode(), (veio or "").encode())


class Porteiro:
    """Do lado do servidor. Cada vez só vale uma vez: mensagem copiada e mandada de novo não entra."""

    def __init__(self, chave):
        self.chave, self._vezes = chave, deque(maxlen=5000)

    def deixa(self, metodo, caminho, cabecalhos, corpo):
        vez = cabecalhos.get(VEZ, "")
        if not 16 <= len(vez) <= 64 or vez in self._vezes or not confere(da_pergunta(self.chave, metodo, caminho, vez, corpo), cabecalhos.get(ASSINATURA)):
            return False
        self._vezes.append(vez)
        return True
