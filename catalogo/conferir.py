"""Confere o catalogo.csv: colunas, campos obrigatórios, códigos e discos repetidos. Uso: python catalogo/conferir.py [arquivo]"""
import collections, csv, os, re, sys
sys.stdout.reconfigure(encoding="utf-8")
COL = "codigo artista disco ano formato onde_esta edicao codigo_barras origem situacao observacao".split()
OPC = dict(formato={"vinil", "cd", "cassete", "digital", "outro"}, origem={"foto", "video", "dono"}, situacao={"confirmado", "duvida"})
p = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalogo.csv")
L = list(csv.reader(open(p, encoding="utf-8-sig", newline=""), delimiter=";"))
erros, linhas, cods, vistos = [], [], {}, {}
if not L or L[0] != COL: sys.exit(f"Cabeçalho diferente do combinado: {L[:1]}")
for n, c in enumerate(L[1:], 2):
    if not any(c): continue
    if len(c) != len(COL): erros.append(f"linha {n}: {len(c)} campos em vez de {len(COL)}"); continue
    d = dict(zip(COL, (x.strip() for x in c))); linhas.append(d)
    for k in ("artista", "disco", "onde_esta"):
        if not d[k] and not (d["situacao"] == "duvida" and d["observacao"] and k != "onde_esta"): erros.append(f"linha {n}: falta {k}")
    for k, v in OPC.items():
        if d[k] not in v: erros.append(f"linha {n}: {k} '{d[k]}' não é um de {sorted(v)}")
    if not re.fullmatch(r"D\d{3,}", d["codigo"]): erros.append(f"linha {n}: código '{d['codigo']}' inválido")
    if d["ano"] and not re.fullmatch(r"(19|20)\d\d", d["ano"]): erros.append(f"linha {n}: ano '{d['ano']}' inválido")
    if d["codigo_barras"] and not re.fullmatch(r"\d{8,14}", d["codigo_barras"]): erros.append(f"linha {n}: código de barras inválido")
    if d["codigo"] in cods: erros.append(f"linha {n}: código repetido, já na linha {cods[d['codigo']]}")
    cods.setdefault(d["codigo"], n)
    k = tuple(d[x].casefold() for x in ("artista", "disco", "formato", "onde_esta", "edicao"))
    if d["artista"] and d["disco"]:
        if k in vistos: erros.append(f"linha {n}: disco repetido, já na linha {vistos[k]}")
        vistos.setdefault(k, n)
print(f"{len(linhas)} discos |", *(f"{k}: {dict(collections.Counter(d[k] for d in linhas))}" for k in ("formato", "onde_esta", "situacao")))
print("Sem erros." if not erros else "\n".join(erros)); sys.exit(bool(erros))
