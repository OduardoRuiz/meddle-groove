"""A capa que o iTunes não tem, procurada no Spotify. Roda no PC, dentro do ajudante, com o acesso criado por `utilidades/playlists.py entrar`.
Pelo Spotify passa só o nome da música. A imagem quem baixa e guarda é o servidor."""
from pathlib import Path

from utilidades.playlists import Spotify

from .fila import CAPA  # noqa: F401  (quem usa este arquivo também precisa dele)
from .ordem import chave_solta, mesma


def escolher(m, faixas):
    """O endereço da maior imagem da faixa certa, ou None. Entre as edições: a do mesmo disco, e coletânea por último."""
    nome, disco = chave_solta(m["titulo"], m["artista"]), chave_solta(m["disco"] or "", "")
    certas = [f for f in faixas if f and f["album"]["images"] and any(mesma(chave_solta(f["name"], a["name"]), nome) for a in f["artists"])]
    melhor = min(certas, key=lambda f: (chave_solta(f["album"]["name"], "") != disco, f["album"].get("album_type") == "compilation"), default=None)
    return melhor and max(melhor["album"]["images"], key=lambda i: i.get("width") or 0)["url"]


class Capas:
    def __init__(self, pasta):
        self.pasta = Path(pasta)

    @classmethod
    def achar(cls, pasta):
        """None se este PC não tem o acesso ao Spotify."""
        return cls(pasta) if (Path(pasta) / "conta.json").is_file() else None

    def procurar(self, m):
        # o acesso é lido do arquivo a cada vez: a utilidade das playlists pode tê-lo renovado
        r = Spotify(self.pasta).pedir("GET", "/search", q=f"{m['artista']} {m['titulo']}", type="track", limit=10, market="BR")
        return escolher(m, r["tracks"]["items"])
