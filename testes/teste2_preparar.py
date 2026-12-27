"""Teste 2, preparo: sorteia 20 trechos com letra na LRCLIB, cria o controle e simula o microfone.

Rodar dentro da PASTA do teste1_biblioteca.py (precisa de catalogo.json, do baixar_trechos.py, e de
real/w/teste3_echoes_fontaines_bug.wav, 16 kHz mono).
  python teste2_preparar.py baixar     cria w2/sel.json, w2/controle.json e w2/m4a/*.m4a
  olaf.exe to_wav w2/m4a               converte
  python teste2_preparar.py sons       cria w2/real e w2/mic
Depois: teste2_whisper.py grava w2/{real,mic}-{small,turbo}.json; teste2_busca.py grava w2/ag-{real,mic}-{small,turbo}.json;
teste2_conferencia.py compara. Apagar w2 no fim: tem áudio e letras de terceiros.
"""
import os, sys


def baixar():
    os.makedirs("w2/m4a", exist_ok=True)
    # sorteia 4 por banda entre as que têm letra na LRCLIB; letra só em memória/temporário, para conferir a transcrição
    import json,random,time,urllib.request as u,urllib.parse as up,re
    v=json.load(open("catalogo.json",encoding="utf8")); random.seed(7); by={}
    for m in v: by.setdefault(m["artist"],[]).append(m)
    out=[]
    for a in sorted(by):
        k=0
        for m in random.sample(by[a],len(by[a])):
            if k==4: break
            try: r=json.load(u.urlopen(u.Request("https://lrclib.net/api/search?"+up.urlencode(dict(artist_name=a,track_name=re.sub(r"[\(\[].*?[\)\]]","",m["title"]).strip())),headers={"User-Agent":"teste-letras/0.1"}),timeout=25))
            except Exception as e: print(a,m["title"],e); time.sleep(8); continue
            time.sleep(3)
            r=[x for x in r if x.get("plainLyrics") and not x.get("instrumental") and abs((x.get("duration")or 0)-m["ms"]/1000)<6]
            if not r: continue
            m["letra"]=r[0]["plainLyrics"]; open(f"w2/m4a/{m['id']}.m4a","wb").write(u.urlopen(m["url"],timeout=40).read()); out.append(m); k+=1
        print(a,k)
    r=json.load(u.urlopen(u.Request("https://lrclib.net/api/search?artist_name=Fontaines+D.C.&track_name=Bug",headers={"User-Agent":"teste-letras/0.1"}),timeout=25))
    out.append(dict(id=1737990498,artist="Fontaines D.C.",title="Bug",letra=next(x["plainLyrics"] for x in r if x.get("plainLyrics")),alias="bug"))
    json.dump(out,open("w2/sel.json","w",encoding="utf8"),ensure_ascii=False)
    # controle: 28 palavras da letra verdadeira no lugar da transcrição
    o={}
    for m in out:
        p=m["letra"].split(); i=max(0,len(p)//2-14); o["bug" if m.get("alias") else str(m["id"])]=dict(texto=" ".join(p[i:i+28]),lingua="--",tempo=0)
    json.dump(o,open("w2/controle.json","w",encoding="utf8"),ensure_ascii=False)


def sons():
    import json, teste1_biblioteca as t
    os.makedirs("w2/real",exist_ok=True); os.makedirs("w2/mic",exist_ok=True); os.makedirs("w2/limpo",exist_ok=True)
    x=t.ler("real/w/teste3_echoes_fontaines_bug.wav")
    for i in(45,80,115,150): t.gravar(f"w2/real/bug{i}.wav",x[i*16000:(i+30)*16000])
    for m in json.load(open("w2/sel.json",encoding="utf8")):
        if m.get("alias"): continue
        x=t.ler(f"w2/m4a/{m['id']}.wav"); r=t.semente(m["id"],"w2"); t.gravar(f"w2/limpo/{m['id']}.wav",x); t.gravar(f"w2/mic/{m['id']}.wav",t.com_ruido(t.sala(x,1,r),10,t.ruido_rosa(r),r))


if __name__ == "__main__":
    {"baixar": baixar, "sons": sons}[sys.argv[1]]()
