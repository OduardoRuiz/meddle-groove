"""As medidas do aparelho em que o servidor está: temperatura, memória e disco. Só com o que já vem no Python.
O que o aparelho não conta vem como None: o Windows não diz a temperatura, a TV Box diz."""
import ctypes
import re
import shutil
import sys
from pathlib import Path


class _MemoriaDoWindows(ctypes.Structure):
    _fields_ = [("tamanho", ctypes.c_ulong), ("carga", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in (
        "total", "livre", "total_arquivo", "livre_arquivo", "total_virtual", "livre_virtual", "extra")]


def _memoria(raiz):
    if sys.platform == "win32" and raiz == Path("/"):
        m = _MemoriaDoWindows(tamanho=ctypes.sizeof(_MemoriaDoWindows))
        return {"total": m.total, "livre": m.livre} if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None
    try:
        v = dict(re.findall(r"^(MemTotal|MemAvailable):\s+(\d+) kB", (raiz / "proc/meminfo").read_text(), re.M))
        return {"total": int(v["MemTotal"]) * 1024, "livre": int(v["MemAvailable"]) * 1024}
    except (OSError, KeyError):
        return None


def _temperatura(raiz):
    """A mais alta dos sensores, em graus."""
    lidas = []
    for a in (raiz / "sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            t = int(a.read_text())
        except (OSError, ValueError):
            continue
        lidas.append(t / 1000 if abs(t) >= 1000 else t)       # quase todos dizem em milésimos de grau
    return round(max(lidas)) if lidas else None


def _tamanho(pasta, forma="*"):
    total = 0
    for a in pasta.glob(forma):
        try:
            total += a.stat().st_size if a.is_file() else 0
        except OSError:
            pass            # sumiu no meio da conta
    return total


def medir(pasta, raiz="/"):
    """pasta: onde ficam os dados do Meddle Groove."""
    pasta, raiz = Path(pasta), Path(raiz)
    try:
        d = shutil.disk_usage(pasta)
        disco = {"total": d.total, "livre": d.free}
    except OSError:
        disco = None
    return {"temperatura": _temperatura(raiz), "memoria": _memoria(raiz), "disco": disco, "biblioteca": sum(_tamanho(pasta / p) for p in ("capas", "impressoes", "sem_nome")) + _tamanho(pasta, "meddle.db*")}
