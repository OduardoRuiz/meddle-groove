"""Teste 2, conferência: a letra da candidata bate com a transcrição? Rodar na mesma PASTA, depois do teste2_busca.py
(lê w2/sel.json, w2/{mic,real}-MODELO.json e w2/ag-{mic,real}-MODELO.json)."""
import json,sys,time,urllib.request as u,urllib.parse as up
sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__))); import teste2_busca as b
L=json.load(open("w2/sel.json",encoding="utf8")); S={str(m["id"]):m for m in L}; bug=S["1737990498"]
def lrc(a,t):
    time.sleep(3)
    r=json.load(u.urlopen(u.Request("https://lrclib.net/api/search?"+up.urlencode(dict(artist_name=a,track_name=t)),headers={"User-Agent":"teste-letras/0.1"}),timeout=25))
    return next((x["plainLyrics"] for x in r if x.get("plainLyrics")),None)
for k in("small","turbo"):
    certos,outros=[],[]
    for c in("mic","real"):
        T=json.load(open(f"w2/{c}-{k}.json",encoding="utf8")); R=json.load(open(f"w2/ag-{c}-{k}.json",encoding="utf8"))
        for n,v in T.items():
            m=S.get(n) or bug; q=(R[n].get("r") or {})
            if len(v["texto"].split())<5: continue
            outros+=[(b.fidelidade(v["texto"],x["letra"])[1],m["title"],x["title"]) for x in L if x is not m]
            if q.get("musica"):
                ok=b.norm(q["musica"]).replace(" ","")==b.norm(m["title"]).replace(" ","")
                letra=m["letra"] if ok else lrc(q["artista"],q["musica"])
                certos.append((b.fidelidade(v["texto"],letra)[1] if letra else None,ok,q["artista"]+" / "+q["musica"]))
    print(k,"respostas:",sorted(certos,key=lambda z:(z[0] is None,z[0])))
    o=sorted(x[0] for x in outros); print("  letra de OUTRA música: mediana",o[len(o)//2],"95%",o[int(.95*len(o))],"maiores",sorted(outros)[-6:])
