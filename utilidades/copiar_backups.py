"""Traz para este PC os backups que o servidor da TV Box faz: se o cartão dela estragar, nada se perde.

    python utilidades/copiar_backups.py         fica ligado e olha a cada 3 horas (utilidades/ligar.py cuida dele)
    python utilidades/copiar_backups.py agora   uma vez só

Usa o SSH do Windows, com a chave que já abre a caixa. O endereço é o de [ajudante] servidor. Ficam em dados/backups-da-caixa."""
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from servidor import config  # noqa: E402

LA = "/opt/meddle-groove/dados/backups"
FICAM = 14            # de cada tipo
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def rodar(*chamada):
    r = subprocess.run(chamada, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL, timeout=600, creationflags=SEM_JANELA)
    if r.returncode:
        raise OSError(r.stderr.strip()[-200:])
    return r.stdout


def copiar(maquina, pasta, rodar=rodar):
    """Devolve os que chegaram agora."""
    pasta.mkdir(parents=True, exist_ok=True)
    opcoes = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", f"HostKeyAlias={maquina}")
    chegaram = []
    for nome in rodar("ssh", *opcoes, f"root@{maquina}", f"ls -1 {LA}").split():
        if not nome.endswith(".zip") or "/" in nome or "\\" in nome or (pasta / nome).exists():
            continue
        parcial = pasta / (nome + ".parcial")
        rodar("scp", "-q", *opcoes, f"root@{maquina}:{LA}/{nome}", str(parcial))
        with zipfile.ZipFile(parcial) as z:
            if ruim := z.testzip():
                raise OSError(f"{nome} chegou estragado: {ruim}")
        parcial.replace(pasta / nome)
        chegaram.append(nome)
    for tipo in ("-sons.zip", ""):
        velhos = sorted(a for a in pasta.glob("*.zip") if a.name.endswith("-sons.zip") == bool(tipo))[:-FICAM]
        for a in velhos:
            a.unlink()
    return chegaram


def main():
    maquina = urlsplit(config.ler()["ajudante"]["servidor"]).hostname
    if not maquina:
        sys.exit("falta o endereço da caixa em [ajudante] servidor")
    while True:
        try:
            chegaram = copiar(maquina, RAIZ / "dados" / "backups-da-caixa")
            print(time.strftime("%d/%m/%Y %H:%M"), "chegou:", ", ".join(chegaram) or "nada novo", flush=True)
        except (OSError, subprocess.TimeoutExpired, zipfile.BadZipFile) as erro:
            print(time.strftime("%d/%m/%Y %H:%M"), "não deu:", erro, flush=True)
            if "agora" in sys.argv:
                sys.exit(1)
        if "agora" in sys.argv:
            return
        time.sleep(3 * 3600)


if __name__ == "__main__":
    main()
