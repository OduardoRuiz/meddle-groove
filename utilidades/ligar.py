"""Deixa o servidor e o ajudante ligados neste computador, sem janela, e religa o que cair.

    pythonw utilidades/ligar.py servidor ajudante     os dois
    pythonw utilidades/ligar.py ajudante              só o do Gemini, quando o servidor mora em outro aparelho

Para ligar com o Windows, um atalho desta linha na pasta Inicializar (Win+R, shell:startup). O que eles dizem fica em dados/registro-pc.
Para desligar: python utilidades/ligar.py parar"""
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PROGRAMAS = {"servidor": ["-m", "servidor"], "ajudante": ["-X", "utf8", "-m", "servidor.ajudante"]}
PORTA = 8798                 # só neste computador: garante um de cada vez, e é por ela que chega o pedido de parar
ESPERA = (5, 15, 60)         # segundos antes de religar, a cada queda seguida
FIRME = 300                  # ligado por este tempo: a próxima queda conta como a primeira
MAXIMO = 5_000_000           # tamanho do registro antes de virar .antigo


def abrir_registro(pasta, nome):
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"{nome}.log"
    if arquivo.exists() and arquivo.stat().st_size > MAXIMO:
        arquivo.replace(arquivo.with_suffix(".antigo.log"))
    return open(arquivo, "ab")


def cuidar(nome, chamada, pasta, parar, espera=ESPERA):
    """Fica aqui até parar ser acionado."""
    quedas = 0
    while not parar.is_set():
        comeco = time.monotonic()
        with abrir_registro(pasta, nome) as f:
            f.write(f"--- {time.strftime('%d/%m/%Y %H:%M:%S')} ligando ---\n".encode())
            f.flush()
            p = subprocess.Popen(chamada, cwd=RAIZ, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            while p.poll() is None and not parar.is_set():
                parar.wait(1)
            if p.poll() is None:
                p.terminate()
                p.wait(15)
                return
            f.write(f"--- saiu com {p.returncode} ---\n".encode())
        quedas = 1 if time.monotonic() - comeco > FIRME else quedas + 1
        parar.wait(espera[min(quedas, len(espera)) - 1])


def main():
    nomes = sys.argv[1:]
    if nomes == ["parar"]:
        try:
            socket.create_connection(("127.0.0.1", PORTA), 3).close()
        except OSError:
            sys.exit("não estava ligado")
        return
    if not nomes or set(nomes) - set(PROGRAMAS):
        sys.exit(__doc__)
    porta = socket.socket()
    try:
        porta.bind(("127.0.0.1", PORTA))
    except OSError:
        sys.exit("já está ligado")
    porta.listen()
    parar = threading.Event()
    python = Path(sys.executable).with_name("python.exe" if sys.platform == "win32" else "python")
    fios = [threading.Thread(target=cuidar, args=(n, [str(python), *PROGRAMAS[n]], RAIZ / "dados" / "registro-pc", parar)) for n in nomes]
    for f in fios:
        f.start()
    porta.accept()
    parar.set()
    for f in fios:
        f.join()


if __name__ == "__main__":
    main()
