"""Transcreve canto com o Whisper. Roda sozinho, no Python que tem o faster-whisper, e devolve a memória ao terminar.

Uso: python transcrever.py PASTA_DO_MODELO arquivo.wav [arquivo.wav ...]     (16 kHz, mono, 16 bits)
Escreve um JSON: para cada arquivo, a lista de [início, fim, texto]."""
import json
import sys
import wave

import numpy as np
from faster_whisper import WhisperModel

LINGUAS = ("pt", "en")


def ler(caminho):
    with wave.open(caminho) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


def main(modelo, arquivos):
    w, tudo = WhisperModel(modelo, device="cpu", compute_type="int8", cpu_threads=2), []
    for a in arquivos:
        # sem filtro de voz: ele costuma jogar fora canto com guitarra
        opcoes = dict(beam_size=5, temperature=0, condition_on_previous_text=False, vad_filter=False)
        x = ler(a)
        partes, info = w.transcribe(x, **opcoes)
        if info.language not in LINGUAS:   # com barulho ele às vezes acha que é outra língua
            certeza = dict(info.all_language_probs or [])
            partes, info = w.transcribe(x, language=max(LINGUAS, key=lambda l: certeza.get(l, 0)), **opcoes)
        tudo.append([[round(p.start, 2), round(p.end, 2), p.text.strip()] for p in partes])
    sys.stdout.buffer.write(json.dumps(tudo, ensure_ascii=False).encode())


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
