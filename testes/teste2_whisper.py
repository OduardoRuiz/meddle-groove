"""Teste 2: o Whisper transcreve canto gravado pelo microfone?

Uso: whisper_local/venv/Scripts/python teste2_whisper.py MODELO(small|turbo) SAIDA.json arquivo.wav ...
Os arquivos têm 16 kHz mono e até 30 s. Grava a cada arquivo, então pode ser interrompido e retomado.
"""
import json, os, sys, time, wave
import numpy as np
from faster_whisper import WhisperModel


def ler(p):
    """Lê direto: o faster-whisper 1.2.1 não abre arquivos com o PyAV 19."""
    with wave.open(p) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768


modelo, saida, arqs = sys.argv[1], sys.argv[2], sys.argv[3:]
res = json.load(open(saida, encoding="utf8")) if os.path.exists(saida) else {}
t = time.time()
w = WhisperModel(os.path.join(os.path.dirname(os.path.abspath(__file__)), "whisper_local", modelo), device="cpu", compute_type="int8", cpu_threads=3)
print(f"{modelo} carregado em {time.time()-t:.0f}s", flush=True)
for a in arqs:
    n = os.path.basename(a)[:-4]
    if n in res:
        continue
    t = time.time()
    # sem filtro de voz: ele costuma jogar fora canto com guitarra
    seg, info = w.transcribe(ler(a), beam_size=5, temperature=0, condition_on_previous_text=False, vad_filter=False)
    seg = list(seg)
    res[n] = dict(texto=" ".join(s.text.strip() for s in seg), lingua=info.language, certeza_lingua=round(info.language_probability, 2),
                  logprob=round(sum(s.avg_logprob for s in seg) / max(1, len(seg)), 2), tempo=round(time.time() - t, 1))
    json.dump(res, open(saida, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    print(n, {k: v for k, v in res[n].items() if k != "texto"}, flush=True)
