"""Teste 1 com gravações reais: aprende com uma e reconhece na outra. Rodar dentro da PASTA do teste1_biblioteca.py,
com catalogo.json, sel.json, robust-A (banco pronto) e as gravações em real/w/*.wav (16 kHz mono, pelo olaf to_wav)."""
import sys,json,os,subprocess,shutil,collections
sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__))); import teste1_biblioteca as t, numpy as np
S=os.path.abspath("."); sel={m["id"]:m for m in json.load(open("sel.json",encoding="utf8"))}
cat=json.load(open("catalogo.json",encoding="utf8"))
print("Bug no catálogo:",[(m["id"],m["title"],m["id"] in sel and ("fora" if sel[m["id"]]["fora"] else "na biblioteca")) for m in cat if m["key"]=="bug"])
X={}
for f in sorted(os.listdir("real/w")):
    x=t.ler("real/w/"+f); X[f[:-4]]=x; r=[20*np.log10(np.sqrt((x[i:i+80000]**2).mean())+1e-9) for i in range(0,len(x)-80000,160000)]
    P=np.abs(np.fft.rfft(x))**2; fr=np.fft.rfftfreq(len(x),1/16000); print(f,"%.1fs"%(len(x)/16000),"dB a cada 10s",[round(v) for v in r],"energia <150/150-1k/1-4k/>4k %",[round(100*P[(fr>=a)&(fr<b)].sum()/P.sum()) for a,b in((0,150),(150,1000),(1000,4000),(4000,9000))])
def banco(n,refs):
    d=f"{S}\\real\\{n}"
    if os.path.exists(d): shutil.rmtree(d)
    shutil.copytree(f"{S}\\robust-A\\db",d+"\\db"); shutil.copy(f"{S}\\robust-A\\olaf.exe",d)
    json.dump(dict(preset="robust",db_folder=d+"\\db",min_score=0.003),open(d+"/olaf_config.json","w"))
    for r in refs: subprocess.run([d+"\\olaf.exe","store",r],capture_output=True)
    return d
def q(d,nome,dur,passo=5):
    x=X[nome]; p=f"{S}\\real\\q"; shutil.rmtree(p,ignore_errors=True); os.makedirs(p); fs=[]
    for i in np.arange(0,len(x)/16000-dur,passo): t.gravar(f"{p}\\{i:.0f}.wav",x[int(i*16000):int((i+dur)*16000)]); fs.append(f"{p}\\{i:.0f}.wav")
    open(p+"\\l.txt","w").write("\n".join(fs)); s=subprocess.run([d+"\\olaf.exe","query","--threads","3","--format","json",p+"\\l.txt"],capture_output=True,text=True,errors="replace").stdout
    i=0;out=[];dec=json.JSONDecoder()
    while (i:=s.find("{",i))>=0:
        o,i=dec.raw_decode(s,i); a=float(os.path.basename(o["query_path"].replace("\\","/"))[:-4]); m=max(o["matches"],key=lambda m:m["match_count"],default=None)
        out.append((a,None) if not m else (a,os.path.basename(m["path"].replace("\\","/"))[:-4],m["score"],m["match_count"],a+m["query_start"],m["reference_start"],m["time_factor"]))
    return sorted(out,key=lambda z:z[0])
def nome(k): return sel[int(k)]["title"] if k.isdigit() else k
def rel(tit,d,n,dur,det=False):
    R=q(d,n,dur)
    for c in (0.003,.01,.02,.05):
        ok=[r for r in R if r[1] and r[2]>=c]; print(f"{tit} | {n[:6]} {dur}s corte {c}: {len(ok)}/{len(R)}",dict(collections.Counter(nome(r[1]) for r in ok)))
    off=[r[5]-r[4] for r in R if r[1]]
    if off: print("   diferença de posição mediana %.3f, desvios >0,5s: %d de %d; velocidade mediana %.4f; desvio típico %.3f"%(np.median(off),sum(abs(o-np.median(off))>.5 for o in off),len(off),np.median([r[6] for r in R if r[1]]),np.median(np.abs(np.array(off)-np.median(off)))))
    if det: print("   sem resposta ou fraco em (s):",[r[0] for r in R if not r[1] or r[2]<.01]," notas:",[round(r[2],3) if r[1] else 0 for r in R])
a,b,c=X.keys(); names=list(X); t2=[n for n in names if n.startswith("teste2")][0]; t3=[n for n in names if n.startswith("teste3")][0]; t1=[n for n in names if n.startswith("teste_")][0]
W=lambda n:f"{S}\\real\\w\\{n}.wav"
d0=banco("limpa",[]); d2=banco("aprende2",[W(t2)]); d3=banco("aprende3",[W(t3)])
for dur in(5,10,15): rel("aprendeu 2",d2,t3,dur,dur==10)
rel("aprendeu 3",d3,t2,10,True); rel("aprendeu 2",d2,t1,5); rel("só 122 trechos",d0,t3,10,True); rel("só 122 trechos",d0,t2,10)
