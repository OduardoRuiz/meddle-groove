"""Código do verso: M5V01-7F3A. M é a música, V o verso, e a marca muda se o texto original mudar.
A conta da marca é a mesma da função marca4() de previa/painel.html."""
import struct


def marca(texto):
    a = 5381
    for (unidade,) in struct.iter_unpack("<H", texto.encode("utf-16-le", "surrogatepass")):  # como o charCodeAt do navegador
        a = (a * 33 ^ unidade) & 0xFFFFFFFF
    return f"{a & 0xFFFF:04X}"


def codigo(musica_id, numero, original):
    return f"M{musica_id}V{numero:02d}-{marca(original)}"
