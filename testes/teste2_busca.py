"""Teste 2, segunda parte: o agy acha a música pelo texto do Whisper?

Uso: python teste2_busca.py buscar|avaliar sel.json transcricoes.json respostas.json
"""
import difflib, json, os, re, shutil, subprocess, sys, unicodedata
from concurrent.futures import ThreadPoolExecutor

AGY = shutil.which("agy") or "agy"
ESQUEMA = json.dumps({"type": "object", "properties": {"artista": {"type": "string"}, "musica": {"type": "string"},
                      "confianca": {"type": "string", "enum": ["alta", "media", "baixa", "nenhuma"]}}, "required": ["artista", "musica", "confianca"]})
PEDIDO = ("Responda direto aqui com o resultado final. Não crie plano, arquivo nem peça aprovação. "
          "O texto abaixo é a transcrição automática de um trecho cantado, com possíveis erros. Pesquise na internet e diga de que música é. "
          "Pode ser de banda pouco conhecida. Sem certeza, deixe artista e musica vazios e confianca nenhuma. Não reproduza a letra. Texto: ")


def norm(s):
    s = unicodedata.normalize("NFKD", re.sub(r"[\(\[].*?[\)\]]| - .*", "", s.lower())).encode("ascii", "ignore").decode()
    return re.sub(r"\W+", " ", s).strip()


def perguntar(a):
    k, texto = a
    if len(texto.split()) < 5:
        return k, dict(pulado="menos de 5 palavras")
    try:
        r = subprocess.run([AGY, "-p", PEDIDO + texto, "--model", "gemini-4-hydrogen-low", "--mode", "plan", "--output-format", "json",
                            "--json-schema", ESQUEMA, "--print-timeout", "60s"], stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
        o = json.loads(r.stdout.decode("utf8"))
        return k, dict(status=o.get("status"), r=o.get("structured_output"))
    except Exception as e:
        return k, dict(status="FALHA " + type(e).__name__)


def buscar(sel, tr, saida):
    t = json.load(open(tr, encoding="utf8"))
    ja = json.load(open(saida, encoding="utf8")) if os.path.exists(saida) else {}
    with ThreadPoolExecutor(3) as p:
        for k, r in p.map(perguntar, [(k, v["texto"]) for k, v in t.items() if ja.get(k, {}).get("status") != "SUCCESS"]):
            ja[k] = r
            json.dump(ja, open(saida, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    print(len(ja), "respostas;", sum("FALHA" in str(v.get("status")) for v in ja.values()), "falhas")


def fidelidade(texto, letra):
    """% das palavras transcritas que aparecem na letra, na ordem, em blocos de 2 ou mais."""
    a, b = norm(texto).split(), norm(letra.replace("(", " ").replace(")", " ").replace("[", " ").replace("]", " ")).split()
    ok = sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks() if m.size >= 2)
    return len(a), round(100 * ok / len(a)) if a else 0


def avaliar(sel, tr, saida):
    S = {str(m["id"]): m for m in json.load(open(sel, encoding="utf8"))}
    t, r = json.load(open(tr, encoding="utf8")), json.load(open(saida, encoding="utf8"))
    tot = {}
    for k, v in t.items():
        m = S.get(k) or next(x for x in S.values() if x.get("alias") and k.startswith(x["alias"]))
        q = r.get(k, {}); o = q.get("r") or {}
        art, mus = norm(o.get("artista", "")), norm(o.get("musica", ""))
        c = "certa" if mus and norm(m["title"]).replace(" ", "") == mus.replace(" ", "") and norm(m["artist"]) in art else "vazia" if not mus else "ERRADA"
        n, f = fidelidade(v["texto"], m["letra"])
        tot.setdefault(m["artist"], []).append(c)
        print(f"{m['artist'][:12]:12} {m['title'][:28]:28} {v['lingua']} palavras {n:3} fieis {f:3}% {v['tempo']:5}s  {c} {o.get('confianca','')} {'-> '+o.get('artista','')+' / '+o.get('musica','') if c=='ERRADA' else ''} {q.get('pulado','') or ('' if q.get('status')=='SUCCESS' else q.get('status'))}")
    for a, l in tot.items():
        print(a, {c: l.count(c) for c in set(l)})


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
