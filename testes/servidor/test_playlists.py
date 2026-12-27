"""O script das playlists, contra um Spotify de mentira."""
import json, sqlite3, tempfile, threading, unittest, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from utilidades import playlists as p


def disco(codigo, artista, nome, ano="", observacao=""):
    return {"codigo": codigo, "artista": artista, "disco": nome, "ano": ano, "observacao": observacao}


def album(id_, artista, nome, faixas=10, ano="2000", tipo="album"):
    return {"id": id_, "name": nome, "artists": [{"name": artista}], "total_tracks": faixas, "release_date": ano, "album_type": tipo}


class Escolha(unittest.TestCase):
    def test_prefere_o_disco_certo(self):
        d = disco("D1", "Gurriers", "Nobody's Coming to Save You", "2026")
        achados = [album("single", "Gurriers", "Nobody's Coming To Save You", 1, "2026", "single"), album("certo", "Gurriers", "Nobody's Coming To Save You", 11, "2026"),
                   album("outra", "Outra Banda", "Nobody's Coming to Save You", 11, "2026"), None]
        self.assertEqual(p.escolher(d, achados)[0]["id"], "certo")
        beatles = [album("luxo", "The Beatles", "Revolver (Super Deluxe)", 63, "1966"), album("comum", "The Beatles", "Revolver (Remastered)", 14, "1966")]
        a, certeza = p.escolher(disco("D2", "The Beatles", "Revolver", "1966"), beatles)
        self.assertEqual((a["id"], certeza), ("comum", "igual"))

    def test_na_duvida_avisa_ou_nao_escolhe(self):
        a, certeza = p.escolher(disco("D1", "Questions", "Pushed Out..."), [album("x", "Questions", "Pushed Out...of Society")])
        self.assertEqual((a["id"], certeza), ("x", "conferir"))
        self.assertEqual(p.escolher(disco("D1", "Vacations", "Friends"), [album("x", "Vacations", "Friends Forever")]), (None, None))
        self.assertEqual(p.escolher(disco("D1", "Vários artistas", "Pulp Fiction"), [album("x", "Kool", "Pulp Fiction")])[1], "conferir")

    def test_ao_vivo_nao_e_a_mesma_musica(self):
        self.assertEqual(p.sem_edicao("Help! - Remastered 2009"), "Help!")
        self.assertEqual(p.sem_edicao("Help! (Remastered 2015)"), "Help!")
        self.assertEqual(p.sem_edicao("Money (Live)"), "Money (Live)")

    def test_monta_sem_repetir_e_com_famosos_no_fim(self):
        f = lambda a, t: {"uri": t, "titulo": t, "artista": a, "ms": 3_600_000}
        achados = p.Guardado("nao-existe.json", {"D1": {"faixas": [f("The Beatles", "Help!"), f("The Beatles", "Girl")]}, "D2": {"faixas": [f("Zander", "Bug"), f("Zander", "Sabe")]},
                                                 "D3": {"faixas": [f("The Beatles", "Help! - Remastered 2009")]}, "D4": None})
        grupos = p.montar([disco("D1", "The Beatles", "a"), disco("D2", "Zander", "b"), disco("D3", "The Beatles", "c"), disco("D4", "X", "d")], achados,
                          {("zander", "sabe")}, ["the beatles"])
        self.assertEqual([[x["codigo"] for x in g] for g in grupos], [["D2", "D1"]])
        self.assertEqual([x["uri"] for d in grupos[0] for x in d["faixas"]], ["Bug", "Help!", "Girl"])

    def test_reparte_sem_partir_disco(self):
        ds = [{"codigo": n, "faixas": [{"ms": h * 3_600_000}]} for n, h in (("a", 3), ("b", 1), ("c", 1), ("d", 9))]
        self.assertEqual([[d["codigo"] for d in g] for g in p.repartir(ds)], [["a", "b"], ["c"], ["d"]])

    def test_so_deixa_de_fora_o_que_aprendeu_quase_inteiro(self):
        with tempfile.TemporaryDirectory() as t:
            c = sqlite3.connect(Path(t) / "m.db")
            c.executescript("""CREATE TABLE musica (id INTEGER PRIMARY KEY, artista, titulo, duracao); CREATE TABLE impressao (musica_id, duracao);
                INSERT INTO musica VALUES (1, 'Zander', 'Bug', 200), (2, 'Zander', 'Meia', 200), (3, 'Oasis', 'Live Forever (Remaster)', 100);
                INSERT INTO impressao VALUES (1, 100), (1, 90), (2, 100), (3, 100);""")
            c.close()
            self.assertEqual(p.aprendidas(Path(t) / "m.db"), {("zander", "bug"), ("oasis", "liveforever")})


class Falso(BaseHTTPRequestHandler):
    def do_GET(self):
        self.tratar()

    do_POST = do_GET

    def tratar(self):
        s, u = self.server, urllib.parse.urlparse(self.path)
        corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        s.vistos.append((self.command, u.path))
        q = dict(urllib.parse.parse_qsl(u.query))
        if s.falhas and u.path != "/api/token" and (f := s.falhas[0])[0] in u.path:
            s.falhas.pop(0)
            if len(f) > 4:                      # o pedido valeu, mas a resposta se perdeu
                s.postas.append(json.loads(corpo)["uris"])
            return self.responder(f[1], f[2], f[3])
        if u.path == "/api/token":
            s.tokens.append(dict(urllib.parse.parse_qsl(corpo.decode())))
            return self.responder(200, {"access_token": "acesso", "expires_in": 3600, "refresh_token": "renova"})
        if self.headers["Authorization"] != "Bearer acesso":
            return self.responder(401, {})
        if u.path == "/search":
            return self.responder(200, {"albums": {"items": [album("a1", "Zander", "Brasa", 120)] if "Brasa" in q["q"] else []}})
        if u.path == "/albums/a1/tracks":
            n = int(q["offset"])
            return self.responder(200, {"next": "x" if n + 50 < 120 else None, "items": [
                {"uri": f"spotify:track:{i}", "name": f"Faixa {i}", "artists": [{"name": "Zander"}], "duration_ms": 60_000} for i in range(n, min(n + 50, 120))]})
        if u.path == "/me/playlists":
            s.criadas.append(json.loads(corpo))
            return self.responder(201, {"id": f"p{len(s.criadas)}"})
        if u.path.endswith("/items") and self.command == "GET":
            return self.responder(200, {"total": sum(map(len, s.postas))})
        s.postas.append(json.loads(corpo)["uris"])
        self.responder(201, {})

    def responder(self, codigo, dados, cabecalhos=None):
        self.send_response(codigo)
        for k, v in (cabecalhos or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(json.dumps(dados).encode())

    def log_message(self, *_):
        pass


class ComSpotifyFalso(unittest.TestCase):
    def setUp(self):
        self.s = HTTPServer(("127.0.0.1", 0), Falso)
        self.s.vistos, self.s.tokens, self.s.criadas, self.s.postas, self.s.falhas = [], [], [], [], []
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta, self.dormiu = Path(t.name), []
        base = f"http://127.0.0.1:{self.s.server_port}"
        self.sp = p.Spotify(self.pasta, base, base, 0, self.dormiu.append)
        self.sp.conta.d = {"client_id": "c", "renovar": "r", "vence": 0}
        self.discos = [disco("D1", "Zander", "Brasa"), disco("D2", "Zander", "Nada")]
        self.achados = p.Guardado(self.pasta / "discos.json", {})

    def plano(self):
        return p.Guardado(self.pasta / "plano.json", {"playlists": [{"nome": "Meddle Groove 01", "id": None, "criando": False, "postas": 0, "horas": 2,
                                                                     "uris": [f"spotify:track:{i}" for i in range(120)]}]})

    def test_do_inicio_ao_fim(self):
        dito = []
        p.procurar(self.sp, self.discos, self.achados, dito.append)
        self.assertEqual(len(self.achados.d["D1"]["faixas"]), 120)
        self.assertIn("NÃO ACHEI D2", dito[0])
        antes = len(self.s.vistos)
        p.procurar(self.sp, self.discos, p.Guardado(self.pasta / "discos.json", {}), dito.append)
        self.assertEqual(len(self.s.vistos), antes)                                  # o que já achou não é perguntado de novo
        plano = self.plano()
        p.criar(self.sp, plano, dito.append)
        self.assertEqual((len(self.s.criadas), self.s.criadas[0]["public"], [len(x) for x in self.s.postas]), (1, False, [100, 20]))
        p.criar(self.sp, plano, dito.append)
        self.assertEqual((len(self.s.criadas), len(self.s.postas)), (1, 2))          # rodar de novo não repete
        self.assertEqual(self.s.tokens[0]["grant_type"], "refresh_token")

    def test_espera_quando_pedem_e_para_na_cota(self):
        self.s.falhas = [("/search", 429, {"error": {"status": 429}}, {"Retry-After": "7"})]
        self.assertEqual(self.sp.procurar(self.discos[0])[0]["id"], "a1")
        self.assertIn(7, self.dormiu)
        self.s.falhas = [("/search", 429, {"error": {"reason": "QUOTA_EXCEEDED"}}, {"Retry-After": "7200"})]
        antes = len(self.s.vistos)
        with self.assertRaisesRegex(p.Parou, "120 min"):
            p.procurar(self.sp, self.discos, self.achados, lambda _: None)
        self.assertEqual(len(self.s.vistos) - antes, 1)
        p.procurar(self.sp, self.discos, self.achados, lambda _: None)
        self.assertEqual(set(self.achados.d), {"D1", "D2"})

    def test_resposta_perdida_nao_repete_musica_nem_playlist(self):
        plano = self.plano()
        self.s.falhas = [("/items", 502, {}, {}, "valeu")]
        with self.assertRaises(p.Parou):
            p.criar(self.sp, plano, lambda _: None)
        p.criar(self.sp, p.Guardado(self.pasta / "plano.json", {}), lambda _: None)
        self.assertEqual((len(self.s.criadas), [len(x) for x in self.s.postas]), (1, [100, 20]))
        (self.pasta / "plano.json").unlink()
        plano = self.plano()
        self.s.falhas = [("/me/playlists", 502, {}, {})]
        with self.assertRaises(p.Parou):
            p.criar(self.sp, plano, lambda _: None)
        with self.assertRaisesRegex(p.Parou, "Olhe no Spotify"):
            p.criar(self.sp, p.Guardado(self.pasta / "plano.json", {}), lambda _: None)

    def test_entrar_so_aceita_a_volta_certa(self):
        with HTTPServer(("127.0.0.1", 0), Falso) as livre:
            porta = livre.server_port
        codigos = []

        def navegador(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            self.assertEqual((q["redirect_uri"], q["code_challenge_method"]), (f"http://127.0.0.1:{porta}/callback", "S256"))

            def voltar():
                for estado in ("errado", q["state"]):
                    try:
                        codigos.append(urllib.request.urlopen(f"http://127.0.0.1:{porta}/callback?" + urllib.parse.urlencode({"code": "abc", "state": estado}), timeout=10).status)
                    except urllib.error.HTTPError as erro:
                        codigos.append(erro.code)
            self.volta = threading.Thread(target=voltar)
            self.volta.start()

        self.sp.entrar("0" * 32, navegador, porta)
        self.volta.join()
        self.assertEqual(codigos, [404, 200])
        self.assertEqual((self.s.tokens[-1]["code"], self.s.tokens[-1]["grant_type"]), ("abc", "authorization_code"))
        self.assertGreaterEqual(len(self.s.tokens[-1]["code_verifier"]), 43)
        self.assertNotIn("client_secret", self.s.tokens[-1])


if __name__ == "__main__":
    unittest.main()
