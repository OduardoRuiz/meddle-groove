"""Lê o configuracao.toml. Nome errado no arquivo é erro na hora, para não ser ignorado em silêncio."""
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PADRAO = {
    "servidor": {"endereco": "127.0.0.1", "porta": 8770, "dados": "dados"},
    "microfone": {"ligado": True, "nome": "", "volume_minimo": -45.0},
    "celular": {"volume_minimo": -45.0},
    "biblioteca": {"combinacoes": 5},
    "letra": {"no_pc": False, "whisper": "", "modelo": "", "agy": ""},
    "ajudante": {"servidor": "", "chave": "", "contato": ""},
    "madrugada": {"ligada": True, "hora": 2, "ate": 6, "traducoes": 200, "cota_minima": 30},
    "backup": {"outra_pasta": ""},
    "reconhecimento": {"ordem": ["biblioteca", "shazam", "letra"]},
}


def ler(caminho=None):
    caminho = Path(caminho or RAIZ / "configuracao.toml")
    config = {secao: dict(valores) for secao, valores in PADRAO.items()}
    if caminho.exists():
        with open(caminho, "rb") as f:
            escrito = tomllib.load(f)
        for secao, valores in escrito.items():
            if secao not in config or not isinstance(valores, dict):
                raise ValueError(f"{caminho.name}: não conheço [{secao}]")
            for nome, valor in valores.items():
                if nome not in config[secao]:
                    raise ValueError(f"{caminho.name}: não conheço '{nome}' em [{secao}]")
                if type(valor) is int and type(config[secao][nome]) is float:
                    valor = float(valor)          # -45 vale o mesmo que -45.0
                if type(valor) is not type(config[secao][nome]):
                    raise ValueError(f"{caminho.name}: '{nome}' devia ser parecido com {config[secao][nome]!r}")
                config[secao][nome] = valor
    config["servidor"]["dados"] = (RAIZ / config["servidor"]["dados"]).resolve()
    return config
