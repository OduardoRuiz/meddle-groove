"""Baixa 162 trechos oficiais de 30 s (iTunes) das cinco bandas, sem repetir música. Uso: python baixar_trechos.py PASTA
Depois: olaf.exe to_wav PASTA/m4a e mover os .wav para PASTA/wav. Apagar a pasta no fim."""
import json,os,random,re,time,urllib.request as u,unicodedata,sys
from concurrent.futures import ThreadPoolExecutor as T
os.makedirs(sys.argv[1]+"/m4a",exist_ok=True)
out={}
for i in (1341828470,95758598,1582307686,1771416958,1511038249):
    d=json.load(u.urlopen(f"https://itunes.apple.com/lookup?id={i}&entity=song&country=BR&limit=200",timeout=30))["results"]
    time.sleep(2)
    for s in d:
        if s.get("wrapperType")!="track" or not s.get("previewUrl"): continue
        if s["artistId"]!=i: continue
        t=unicodedata.normalize("NFKD",s["trackName"].lower()).encode("ascii","ignore").decode()
        t=re.sub(r"[\(\[].*?[\)\]]| - .*","",t); t=re.sub(r"\W+"," ",t).strip()
        out.setdefault((i,t),dict(id=s["trackId"],artist=d[0]["artistName"],title=s["trackName"],key=t,url=s["previewUrl"],ms=s["trackTimeMillis"]))
v=list(out.values())
json.dump(v,open(sys.argv[1]+"/catalogo.json","w",encoding="utf8"),ensure_ascii=False)

# sorteio e download
S=sys.argv[1]
v=json.load(open(S+"/catalogo.json",encoding="utf8")); random.seed(1)
by={}
for x in v: by.setdefault(x["artist"],[]).append(x)
sel=[]
for a in sorted(by): sel+=random.sample(by[a],min(40,len(by[a])))
random.shuffle(sel)
def g(x):
    p=f"{S}/m4a/{x['id']}.m4a"
    try:
        if not os.path.exists(p): open(p,"wb").write(u.urlopen(x["url"],timeout=40).read())
        return x
    except Exception as e: print(x["title"],e)
with T(6) as p: ok=[x for x in p.map(g,sel) if x]
for i,x in enumerate(ok): x["fora"]= i<40
json.dump(ok,open(S+"/sel.json","w",encoding="utf8"),ensure_ascii=False)
print(len(ok),"baixadas;",sum(x["fora"] for x in ok),"fora da biblioteca")
