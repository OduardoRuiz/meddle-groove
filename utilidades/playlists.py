"""Monta uma playlist no Spotify do dono com os discos do catálogo, para tocar perto do microfone e a biblioteca aprender.

    python utilidades/playlists.py entrar CLIENT_ID   autoriza no navegador, uma vez
    python utilidades/playlists.py procurar           acha os discos e mostra o que ficou em dúvida
    python utilidades/playlists.py criar              cria a playlist, privada
    python utilidades/playlists.py ordem ID           lê a playlist como ela está e guarda em dados/playlist.json, para o servidor dar nomes pela ordem

Usa a API oficial, no acesso pessoal, sem senha nem chave secreta (PKCE). O limite de pedidos não é divulgado: cada passo é salvo em
dados/spotify, e rodar de novo continua de onde parou."""
import argparse, base64, csv, hashlib, json, os, re, secrets, sqlite3, sys, time, unicodedata, webbrowser
import urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CONTAS, API = "https://accounts.spotify.com", "https://api.spotify.com/v1"
PORTA = 8899
VOLTA = f"http://127.0.0.1:{PORTA}/callback"
PAUSA = 1.0                 # segundos entre pedidos
NOME = "Meddle Groove"
APRENDIDA = 0.8             # parte da música que a biblioteca já precisa ter para ela ficar de fora


class Parou(Exception):
    """O Spotify pediu para esperar, ou recusou. O que já foi feito está salvo. incerto: não dá para saber se o último pedido valeu."""
    def __init__(self, texto, incerto=False):
        super().__init__(texto)
        self.incerto = incerto


def chave(texto):
    texto = (texto or "").casefold()
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()) or texto.strip()


def sem_edicao(titulo):
    """Tira só o que não muda a música: '(Remastered 2009)', ' - 2011 Remaster', '[Deluxe Edition]'. 'Ao vivo' fica."""
    edicao = r"[^()\[\]]*\b(?:remaster(?:ed)?|deluxe|edition|anniversary|mono|stereo mix)\b[^()\[\]]*"
    titulo = re.sub(rf"\s*[(\[]{edicao}[)\]]", "", titulo or "", flags=re.I)
    return re.sub(r"\s+-\s+[^-]*\bremaster(?:ed)?\b[^-]*$", "", titulo, flags=re.I)


def primeiro_artista(artista):
    return re.split(r"\s+&\s+(?!The\b)", artista)[0]


def escolher(disco, achados):
    """(álbum, certeza) ou (None, None). Certeza: 'igual' ou 'conferir'."""
    varios = disco["artista"] == "Vários artistas"
    quem, nome = {chave(disco["artista"]), chave(primeiro_artista(disco["artista"]))}, chave(disco["disco"])
    notas = []
    for a in achados:
        if not a or not (varios or quem & {chave(x["name"]) for x in a["artists"]}):
            continue
        inteiro, limpo = chave(a["name"]), chave(sem_edicao(a["name"]))
        if nome not in (inteiro, limpo) and not (len(nome) >= 8 and limpo.startswith(nome)):
            continue
        igual = nome in (inteiro, limpo)
        ano = disco["ano"] and a.get("release_date", "")[:4] == disco["ano"]
        tipo = (a.get("album_type") == "single") == disco.get("observacao", "").startswith("EP")     # o Spotify chama EP de single
        notas.append(((igual, a["total_tracks"] > 3, tipo, inteiro == nome, bool(ano), -a["total_tracks"]), a))   # -: foge da edição de luxo
    if not notas:
        return None, None
    nota, a = max(notas, key=lambda x: x[0])
    return a, "igual" if nota[0] and not varios else "conferir"


class Guardado:
    """Um JSON que só é trocado depois de escrito por inteiro."""
    def __init__(self, arquivo, vazio):
        self.arquivo = Path(arquivo)
        self.d = json.loads(self.arquivo.read_text("utf-8")) if self.arquivo.exists() else vazio

    def salvar(self):
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        novo = self.arquivo.with_suffix(".novo")
        novo.write_text(json.dumps(self.d, ensure_ascii=False, indent=1), "utf-8")
        os.replace(novo, self.arquivo)


class Spotify:
    def __init__(self, pasta, contas=CONTAS, api=API, pausa=PAUSA, dormir=time.sleep):
        self.conta, self.contas, self.api, self.pausa, self.dormir = Guardado(Path(pasta) / "conta.json", {}), contas, api, pausa, dormir

    def _token(self, **campos):
        corpo = urllib.parse.urlencode({"client_id": self.conta.d["client_id"], **campos}).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(self.contas + "/api/token", corpo), timeout=20) as r:
                t = json.load(r)
        except urllib.error.HTTPError as erro:
            raise Parou(f"o Spotify não aceitou a autorização ({erro.code}). Rode o passo 'entrar' de novo.") from None
        self.conta.d |= {"acesso": t["access_token"], "vence": time.time() + t["expires_in"] - 60, "renovar": t.get("refresh_token") or self.conta.d.get("renovar")}
        self.conta.salvar()

    def entrar(self, client_id, abrir=webbrowser.open, porta=PORTA):
        segredo, estado, veio = secrets.token_urlsafe(64), secrets.token_urlsafe(16), {}

        class Espera(BaseHTTPRequestHandler):
            def do_GET(self):
                u = urllib.parse.urlparse(self.path)
                q = dict(urllib.parse.parse_qsl(u.query))
                certo = u.path == "/callback" and secrets.compare_digest(q.get("state", ""), estado)
                if certo:
                    veio.update(q)
                self.send_response(200 if certo else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(("Pronto, pode fechar esta aba." if certo and "code" in q else "Não deu certo.").encode())

            def log_message(self, *_):
                pass

        volta = f"http://127.0.0.1:{porta}/callback"
        with HTTPServer(("127.0.0.1", porta), Espera) as s:
            s.timeout = 5
            abrir(self.contas + "/authorize?" + urllib.parse.urlencode({
                "client_id": client_id, "response_type": "code", "redirect_uri": volta, "state": estado, "scope": "playlist-modify-private playlist-read-private",
                "code_challenge_method": "S256", "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(segredo.encode()).digest()).rstrip(b"=").decode()}))
            fim = time.time() + 300
            while not veio and time.time() < fim:
                s.handle_request()
        if "code" not in veio:
            raise Parou("a autorização não veio" + (f": {veio['error']}" if "error" in veio else " em 5 minutos."))
        self.conta.d = {"client_id": client_id}
        self._token(grant_type="authorization_code", code=veio["code"], redirect_uri=volta, code_verifier=segredo)

    def pedir(self, metodo, caminho, dados=None, **busca):
        if not self.conta.d.get("renovar"):
            raise Parou("falta autorizar: rode o passo 'entrar'.")
        url = self.api + caminho + ("?" + urllib.parse.urlencode(busca) if busca else "")
        for tentativa in range(4):
            if time.time() > self.conta.d["vence"]:
                self._token(grant_type="refresh_token", refresh_token=self.conta.d["renovar"])
            self.dormir(self.pausa)
            pedido = urllib.request.Request(url, json.dumps(dados).encode() if dados is not None else None, method=metodo, headers={
                "Authorization": "Bearer " + self.conta.d["acesso"], "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(pedido, timeout=30) as r:
                    return json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as erro:
                corpo = erro.read().decode("utf-8", "replace")
                espera = int(erro.headers.get("Retry-After") or 1) if (erro.headers.get("Retry-After") or "1").isdigit() else 1
                if erro.code == 429 and "QUOTA_EXCEEDED" not in corpo and espera <= 60 and tentativa < 3:
                    self.dormir(espera)
                    continue
                if erro.code == 429:
                    raise Parou(f"o Spotify pediu para esperar {max(1, round(espera / 60))} min. Rode de novo depois: continua de onde parou.") from None
                raise Parou(f"o Spotify respondeu {erro.code} em {metodo} {caminho}: {corpo[:300]}", erro.code >= 500) from None
            except (OSError, ValueError) as erro:
                raise Parou(f"sem resposta do Spotify: {erro}", True) from None

    def procurar(self, disco):
        artista = "" if disco["artista"] == "Vários artistas" else primeiro_artista(disco["artista"])
        limpo = disco["disco"].replace('"', "").rstrip(". ")
        for q in (f'album:"{limpo}"' + (f' artist:"{artista}"' if artista else ""), f"{limpo} {artista}".strip()):
            a, certeza = escolher(disco, self.pedir("GET", "/search", q=q, type="album", limit=10)["albums"]["items"])
            if a:
                return a, certeza
        return None, None

    def faixas(self, album_id):
        saida, inicio = [], 0
        while True:
            r = self.pedir("GET", f"/albums/{album_id}/tracks", limit=50, offset=inicio)
            saida += [{"uri": f["uri"], "titulo": f["name"], "artista": f["artists"][0]["name"], "ms": f["duration_ms"]}
                      for f in r["items"] if f and f.get("is_playable", True)]
            inicio += 50
            if not r.get("next"):
                return saida


def ler_catalogo(arquivo):
    """Uma vez cada disco, mesmo que o dono tenha em mais de um formato."""
    vistos = {}
    with open(arquivo, encoding="utf-8-sig", newline="") as f:
        for d in csv.DictReader(f, delimiter=";"):
            vistos.setdefault((chave(d["artista"]), chave(d["disco"])), d)
    return list(vistos.values())


def aprendidas(banco):
    """As músicas que a biblioteca já conhece quase inteiras."""
    if not Path(banco).exists():
        return set()
    c = sqlite3.connect(f"file:{Path(banco).as_posix()}?mode=ro", uri=True)
    try:
        return {(chave(a), chave(sem_edicao(t))) for a, t in c.execute("""SELECT m.artista, m.titulo FROM musica m JOIN impressao i ON i.musica_id = m.id
            WHERE m.duracao > 0 GROUP BY m.id HAVING sum(i.duracao) >= m.duracao * ?""", (APRENDIDA,))}
    finally:
        c.close()


def procurar(spotify, discos, achados, diz=print):
    for d in discos:
        if d["codigo"] in achados.d:
            continue
        a, certeza = spotify.procurar(d)
        achados.d[d["codigo"]] = {"album": a["id"], "nome": a["name"], "de": a["artists"][0]["name"], "ano": a.get("release_date", "")[:4],
                                  "certeza": certeza, "faixas": spotify.faixas(a["id"])} if a else None
        achados.salvar()
    for d in discos:
        a = achados.d[d["codigo"]]
        if not a or a["certeza"] != "igual":
            diz(f"{'NÃO ACHEI' if not a else 'CONFERIR '} {d['codigo']} {d['artista']} | {d['disco']} {d['ano']}" + (f"  =>  {a['de']} | {a['nome']} {a['ano']}, {len(a['faixas'])} faixas" if a else ""))
    diz(f"{sum(bool(achados.d[d['codigo']]) for d in discos)} de {len(discos)} discos achados.")


def montar(discos, achados, fora, famosos=()):
    """Os menos famosos primeiro. Fica de fora o que já foi aprendido e a música que repete em outro disco."""
    vistas, prontos, famosos = set(fora), [], {chave(f) for f in famosos}
    for d in sorted(discos, key=lambda d: chave(d["artista"]) in famosos):
        faixas = []
        for f in (achados.d.get(d["codigo"]) or {"faixas": []})["faixas"]:
            k = chave(f["artista"]), chave(sem_edicao(f["titulo"]))
            if k not in vistas:
                vistas.add(k)
                faixas.append(f)
        if faixas:
            prontos.append({"codigo": d["codigo"], "faixas": faixas})
    return prontos


def criar(spotify, plano, diz=print):
    """O plano é feito uma vez só. Assim, rodar de novo não repete playlist nem música."""
    for n, p in enumerate(plano.d["playlists"], 1):
        if not p["id"]:
            if p.get("criando"):
                raise Parou(f"não sei se '{p['nome']}' chegou a ser criada. Olhe no Spotify antes de rodar de novo.")
            p["criando"] = True
            plano.salvar()
            try:
                p["id"] = spotify.pedir("POST", "/me/playlists", {"name": p["nome"], "public": False, "description": "Tocar sem aleatório e sem transição."})["id"]
            except Parou as erro:
                p["criando"] = erro.incerto
                plano.salvar()
                raise
            p["criando"] = False
            plano.salvar()
        if p["postas"] < len(p["uris"]) and p.get("pondo"):      # parou no meio: o Spotify é quem sabe quantas entraram
            p["postas"] = spotify.pedir("GET", f"/playlists/{p['id']}/items", limit=1)["total"]
        while p["postas"] < len(p["uris"]):
            p["pondo"] = True
            plano.salvar()
            lote = p["uris"][p["postas"]:p["postas"] + 100]
            spotify.pedir("POST", f"/playlists/{p['id']}/items", {"uris": lote, "position": p["postas"]})
            p["postas"] += len(lote)
            p["pondo"] = False
            plano.salvar()
        diz(f"{p['nome']}: {len(p['uris'])} músicas, {p['horas']} h")


def ler_ordem(spotify, playlist):
    saida, inicio = [], 0
    while True:
        r = spotify.pedir("GET", f"/playlists/{playlist}/items", limit=50, offset=inicio)
        saida += [{"titulo": f["name"], "artista": f["artists"][0]["name"], "disco": f["album"]["name"], "segundos": round(f["duration_ms"] / 1000, 1)}
                  for f in (x["item"] for x in r["items"]) if f]
        inicio += 50
        if not r.get("next"):
            return saida


def main():
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("passo", choices=("entrar", "procurar", "plano", "criar", "ordem"))
    a.add_argument("client_id", nargs="?", help="em ordem, o ID da playlist")
    a.add_argument("--dados", default=RAIZ / "dados", type=Path)
    a.add_argument("--catalogo", default=RAIZ / "catalogo" / "catalogo.csv", type=Path)
    a.add_argument("--pular", default="", help="códigos que não entram, separados por vírgula")
    op = a.parse_args()
    pasta = op.dados / "spotify"
    spotify, achados, plano = Spotify(pasta), Guardado(pasta / "discos.json", {}), Guardado(pasta / "plano.json", {})
    try:
        if op.passo == "entrar":
            if not re.fullmatch(r"[0-9a-f]{32}", op.client_id or ""):
                raise Parou("o Client ID tem 32 letras e números. Não é o Client secret.")
            spotify.entrar(op.client_id)
            return print("Autorizado.")
        if op.passo == "ordem":
            if not re.fullmatch(r"\w{22}", op.client_id or ""):
                raise Parou("o ID da playlist tem 22 letras e números: é o que vem depois de /playlist/ no link dela.")
            faixas = ler_ordem(spotify, op.client_id)
            novo = op.dados / "playlist.novo"
            novo.write_text(json.dumps(faixas, ensure_ascii=False, indent=0), "utf-8")
            os.replace(novo, op.dados / "playlist.json")
            return print(len(faixas), "músicas na ordem da playlist.")
        pular = set(filter(None, op.pular.split(",")))
        discos = [d for d in ler_catalogo(op.catalogo) if d["codigo"] not in pular]
        if op.passo == "procurar":
            return procurar(spotify, discos, achados)
        if not plano.d or op.passo == "plano":
            if any(p["id"] or p["criando"] for p in plano.d.get("playlists", [])):
                raise Parou("a playlist já começou a ser criada; o plano não muda mais.")
            if faltam := [d["codigo"] for d in discos if d["codigo"] not in achados.d]:
                raise Parou(f"faltam procurar {len(faltam)} discos: rode o passo 'procurar'.")
            famosos = pasta / "famosos.txt"
            prontos = montar(discos, achados, aprendidas(op.dados / "meddle.db"), famosos.read_text("utf-8").splitlines() if famosos.exists() else ())
            faixas = [f for d in prontos for f in d["faixas"]]
            plano.d = {"playlists": [{"nome": NOME, "id": None, "criando": False, "postas": 0, "discos": [d["codigo"] for d in prontos],
                                      "uris": [f["uri"] for f in faixas], "horas": round(sum(f["ms"] for f in faixas) / 3_600_000, 1)}]}
            plano.salvar()
        if op.passo == "plano":
            for p in plano.d["playlists"]:
                print(p["nome"], len(p["uris"]), "músicas,", p["horas"], "h:", " ".join(p["discos"]))
            return None
        return criar(spotify, plano)
    except Parou as erro:
        sys.exit(f"Parou: {erro}")


if __name__ == "__main__":
    main()
