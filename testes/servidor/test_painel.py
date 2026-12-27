"""O painel: senha, apagar com desfazer, nomes, letra e tradução. Sem internet e sem som."""
import asyncio
import base64
import json
import tempfile
import time
import unittest
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from servidor.banco import Banco
from servidor.busca import Busca
from servidor.canal import Canal
from servidor.copias import VOLTA
from servidor.letras import ler_colado, ler_lrc, sem_remaster
from servidor.lingua import e_portugues
from servidor.painel import API, Painel
from servidor.servicos import Servicos
from servidor.web import criar

CABECALHO = {"X-Meddle-Groove": "1"}
VERSOS = [{"original": "The harbour is asleep", "inicio": 1.0, "fim": 4.0}, {"original": "And I'm the only light", "inicio": 4.0, "fim": 7.0},
          {"original": "The harbour is asleep", "inicio": 20.0, "fim": 24.0}]


class EscutaFalsa:
    def __init__(self):
        self.esquecidas = []

    def esquecer_musica(self, id_):
        self.esquecidas.append(id_)


class TestePainel(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta = Path(t.name)
        for sub in ("capas", "sem_nome"):
            (self.pasta / sub).mkdir()
        self.banco, self.canal, self.escuta = Banco(self.pasta / "m.db"), Canal(), EscutaFalsa()
        self.addCleanup(self.banco.fechar)
        self.id = self.banco.criar_musica("Tideline", "The Slow Lanterns", capa="1.jpg", duracao=30.0)
        self.banco.salvar_letra(self.id, "ok", VERSOS, "auto")
        self.impressao = self.banco.criar_impressao(30, self.id)
        self.banco.tocou(self.id, 1000.0, 30, "shazam")
        (self.pasta / "capas" / "1.jpg").write_bytes(b"capa")
        self.sem = self.banco.criar_sem_nome(2000.0, 90, "x.wav", self.id)
        self.solta = self.banco.criar_impressao(90)
        self.banco.mudar_sem_nome(self.sem, impressao_id=self.solta, trecho=f"{self.sem}-trecho.wav", situacao="do_dono", som=None, palpite='{"motivo": "teste"}')
        self.trecho = self.pasta / "sem_nome" / f"{self.sem}-trecho.wav"
        self.trecho.write_bytes(b"som")
        self.painel = Painel(self.banco, self.canal, self.pasta, self.escuta, desfazer=30)
        self.app = criar(self.banco, self.canal, Servicos([], []), self.pasta / "capas", painel=self.painel)
        self.site = TestClient(TestServer(self.app))
        await self.site.start_server()
        self.addAsyncCleanup(self.site.close)
        self.assertEqual((await self.pede("POST", "/entrar", senha="senha de teste"))[0], 200)

    async def pede(self, metodo, caminho, **corpo):
        r = await self.site.request(metodo, API + caminho, json=corpo, headers=CABECALHO)
        return r.status, await r.json()

    def retrato(self):
        """Tudo o que está no banco, para comparar antes e depois de desfazer."""
        return {t: [tuple(r) for r in self.banco.c.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in ("musica", "verso", "impressao", "historico", "sem_nome")}

    async def versao(self):
        return (await self.pede("GET", f"/musica/{self.id}"))[1]["versao"]

    # --- quem pode ---
    async def test_sem_senha_nada_muda(self):
        antes = self.retrato()
        self.site.session.cookie_jar.clear()
        fechadas = 0
        for rota in self.app.router.routes():
            if rota.method in ("GET", "HEAD") or not rota.resource.canonical.startswith("/painel"):
                continue
            caminho = rota.resource.canonical.replace("{id}", str(self.id)).replace("{n}", "1")
            self.assertEqual((await self.site.request(rota.method, caminho, json={})).status, 403, caminho)      # sem o cabeçalho
            if not caminho.endswith(("/entrar", "/sair")):
                self.assertEqual((await self.site.request(rota.method, caminho, json={}, headers=CABECALHO)).status, 401, caminho)
                fechadas += 1
        self.assertGreaterEqual(fechadas, 10)
        self.assertEqual(self.retrato(), antes)
        self.assertFalse((await self.pede("GET", "/tudo"))[1]["liberado"])

    async def test_senha_errada_espera_e_sair(self):
        for _ in range(5):
            self.assertEqual((await self.pede("POST", "/entrar", senha="errada"))[0], 403)
        self.assertEqual((await self.pede("POST", "/entrar", senha="senha de teste"))[0], 429)
        self.assertNotIn("senha de teste", (self.pasta / "senha-do-painel.json").read_text())
        self.assertTrue((await self.pede("GET", "/tudo"))[1]["liberado"])
        await self.pede("POST", "/sair")
        self.assertEqual((await self.pede("DELETE", f"/musica/{self.id}"))[0], 401)

    # --- capa ---
    def com_busca(self, dados=b"\x89PNG\r\n\x1a\nimagem", codigo=200):
        async def pegar(url, parametros=None):
            self.pedidos.append((url, parametros))
            return codigo, dados
        self.pedidos, self.painel.busca = [], Busca(self.banco, self.canal, self.pasta / "capas", pegar)

    def capas(self):
        return sorted(a.name for a in (self.pasta / "capas").iterdir())

    async def test_trocar_a_capa_do_disco_e_desfazer(self):
        self.com_busca()
        outra = self.banco.criar_musica("Harbour", "The Slow Lanterns")       # ainda sem capa
        self.canal.tocar(self.banco.mensagem_musica(self.id), 1.0, 0.0)
        antes = self.retrato()
        url = "https://is1-ssl.mzstatic.com/a/400x400bb.jpg"
        codigo, r = await self.pede("POST", "/capa", musicas=[self.id, outra, 999], capa_url=url)
        novas = [self.banco.musica(i)["capa"] for i in (self.id, outra)]
        self.assertEqual((codigo, r["musicas"], self.pedidos[0][0]), (200, 2, url.replace("400x400", "1000x1000")))
        self.assertEqual(self.capas(), sorted(["1.jpg", *novas]))              # uma por música, e a antiga espera o prazo de desfazer
        self.assertEqual(self.canal.musica["capa"], f"/capas/{novas[0]}")
        self.assertTrue(all(VOLTA.fullmatch(f"capas/{n}") for n in novas))     # senão, ficaria fora do backup
        self.painel._varrer()
        self.assertTrue(set(novas) <= set(self.capas()))
        self.banco.completar(self.id, capa="auto.jpg")                         # a automática não troca a do dono
        self.assertEqual(self.banco.musica(self.id)["capa"], novas[0])
        (self.pasta / "capas" / "1.jpg").write_bytes(b"capa")
        self.assertEqual((await self.pede("POST", f"/desfazer/{r['desfazer']}"))[0], 200)
        self.assertEqual((self.retrato(), self.capas()), (antes, ["1.jpg"]))

    async def test_foto_da_capa(self):
        self.com_busca()
        jpg = base64.b64encode(b"\xff\xd8\xfffoto").decode()
        _, r = await self.pede("POST", "/capa", musicas=[self.id], foto=jpg)
        self.painel._vencer(r["desfazer"])
        nome = self.banco.musica(self.id)["capa"]
        self.assertEqual((self.capas(), (self.pasta / "capas" / nome).read_bytes(), self.pedidos), ([nome], b"\xff\xd8\xfffoto", []))
        self.assertEqual((await self.pede("POST", "/capa", musicas=[self.id], foto=base64.b64encode(b"<svg>").decode()))[0], 400)
        self.assertEqual((await self.pede("POST", "/capa", musicas=[self.id], foto="não é base64"))[0], 400)
        codigo, r = await self.pede("POST", "/capa", musicas=[self.id], foto="A" * 2_000_000)
        self.assertEqual((codigo, r["erro"]), (413, "O arquivo é grande demais."))
        self.assertEqual((await self.pede("POST", "/capa", musicas=[999], foto=jpg))[0], 404)
        self.assertEqual(self.capas(), [nome])

    async def test_capa_da_internet(self):
        self.com_busca(json.dumps({"results": [{"collectionName": "Disco", "artistName": "Banda", "releaseDate": "1974-01-01", "artworkUrl100": "https://a.mzstatic.com/100x100bb.jpg"}, {}]}).encode())
        _, r = await self.pede("POST", "/procurar_capa", termo="Banda Disco")
        self.assertEqual(r["achadas"], [{"disco": "Disco", "artista": "Banda", "ano": "1974", "capa_url": "https://a.mzstatic.com/400x400bb.jpg"}])
        self.assertEqual((await self.pede("POST", "/capa", musicas=[self.id], capa_url="https://outro.exemplo/a.jpg"))[0], 502)     # só do iTunes
        self.assertEqual((await self.pede("POST", "/capa", musicas=[self.id], capa_url="https://a.mzstatic.com/a.jpg"))[0], 502)     # não é imagem
        self.assertEqual(self.capas(), ["1.jpg"])

    # --- curiosidades ---
    async def test_apagar_curiosidade_e_desfazer(self):
        a, b = ({"texto": t, "fonte": "x.exemplo", "link": "https://x.exemplo/a", "prova": "p"} for t in ("Primeira", "Segunda"))
        self.assertIsNone((await self.pede("GET", f"/musica/{self.id}"))[1]["curiosidades"])
        self.banco.salvar_curiosidades(self.id, [a, b])
        self.canal.tocar(self.banco.mensagem_musica(self.id), 1.0, 0.0)
        antes, caminho = self.retrato(), f"/musica/{self.id}/curiosidade"
        codigo, r = await self.pede("DELETE", caminho, texto="Primeira")
        self.assertEqual((codigo, (await self.pede("GET", f"/musica/{self.id}"))[1]["curiosidades"]), (200, [b]))
        self.assertEqual([c["texto"] for c in self.canal.musica["curiosidades"]], ["Segunda"])          # some da tela na hora
        self.assertEqual((await self.pede("DELETE", caminho, texto="Primeira"))[0], 404)
        self.assertEqual((await self.pede("POST", f"/desfazer/{r['desfazer']}"))[0], 200)
        self.assertEqual(self.retrato(), antes)
        for t in ("Primeira", "Segunda"):
            _, r = await self.pede("DELETE", caminho, texto=t)
        self.assertEqual(self.banco.curiosidades(self.id), [])
        self.assertEqual(self.banco.sem_curiosidades(time.time() * 2), [])                              # apagou todas: não procura de novo
        self.banco.corrigir_nome(self.id, "Outra", "Banda", None, None)
        self.assertEqual((await self.pede("POST", f"/desfazer/{r['desfazer']}"))[0], 409)
        self.assertIsNone(self.banco.curiosidades(self.id))

    # --- apagar ---
    async def test_apagar_e_desfazer(self):
        self.painel.prazo = 0.3
        antes = self.retrato()
        codigo, r = await self.pede("DELETE", f"/musica/{self.id}")
        self.assertEqual((codigo, self.escuta.esquecidas), (200, [self.id]))
        d = self.retrato()
        self.assertEqual((d["musica"], d["verso"], len(d["impressao"]), len(d["historico"])), ([], [], 1, 1))      # só sobra o que é do som sem nome
        self.assertIsNone(self.banco.impressao(self.impressao))     # não pode virar um som sem nome
        self.assertEqual((await self.pede("POST", f"/desfazer/{r['desfazer']}"))[0], 200)
        self.assertEqual(self.retrato(), antes)
        await asyncio.sleep(0.4)
        self.assertTrue((self.pasta / "capas" / "1.jpg").exists())

    async def test_apagar_de_vez(self):
        self.painel.prazo = 0.3
        _, r = await self.pede("DELETE", f"/musica/{self.id}")
        _, s = await self.pede("DELETE", f"/sem_nome/{self.sem}")
        self.assertTrue(self.trecho.exists())
        await asyncio.sleep(0.5)
        self.assertFalse(self.trecho.exists() or (self.pasta / "capas" / "1.jpg").exists())
        self.assertEqual((await self.pede("POST", f"/desfazer/{r['desfazer']}"))[0], 410)
        self.assertFalse(any(self.retrato().values()))

    async def test_nao_apaga_a_que_esta_tocando(self):
        self.canal.tocar(self.banco.mensagem_musica(self.id), 1.0, 0.0)
        self.assertEqual((await self.pede("DELETE", f"/musica/{self.id}"))[0], 409)
        self.assertIsNotNone(self.banco.musica(self.id))

    async def test_ao_ligar_varre_o_que_sobrou(self):
        for nome in ("capas/77.jpg", "sem_nome/77-trecho.wav", "sem_nome/170000.wav"):
            (self.pasta / nome).write_bytes(b"x")
        Painel(self.banco, self.canal, self.pasta)
        self.assertEqual([(self.pasta / n).exists() for n in ("capas/77.jpg", "sem_nome/77-trecho.wav", "sem_nome/170000.wav", "capas/1.jpg")], [False, False, True, True])
        self.assertTrue(self.trecho.exists())

    # --- nomes ---
    async def test_remaster_nao_aparece(self):
        for nome, na_tela in {"Live Forever (Remaster)": "Live Forever", "Definitely Maybe (2014 Remaster)": "Definitely Maybe", "Heroes - 2017 Remaster": "Heroes",
                              "Money - Remastered 2011": "Money", "Harbor (Deluxe) [Remastered]": "Harbor (Deluxe)", "Alive (Live / Remastered)": "Alive",
                              "I Follow Rivers (The Magician Remix)": "I Follow Rivers (The Magician Remix)", "Master of Puppets": "Master of Puppets",
                              "Jay-Z - Remaster": "Jay-Z", "(Remaster)": "(Remaster)", None: None}.items():
            self.assertEqual(sem_remaster(nome), na_tela)
        id_ = self.banco.criar_musica("Tideline (Remaster)", "Banda", disco="Harbor (2014 Remaster)")
        for r in (self.banco.mensagem_musica(id_), (await self.pede("GET", f"/musica/{id_}"))[1],
                  next(m for m in (await self.pede("GET", "/tudo"))[1]["musicas"] if m["id"] == id_)):
            self.assertEqual((r["titulo"], r["disco"]), ("Tideline", "Harbor"))
        self.assertEqual(self.banco.musica(id_)["titulo"], "Tideline (Remaster)")       # no banco, inteiro: é por ele que a música é achada de novo

    async def test_corrigir_nome(self):
        self.assertEqual((await self.pede("POST", f"/musica/{self.id}/nome", titulo=" ", artista="B"))[0], 400)
        self.assertEqual((await self.pede("POST", f"/musica/{self.id}/nome", titulo="A", artista="B", ano="74"))[0], 400)
        _, r = await self.pede("POST", f"/musica/{self.id}/nome", titulo="Certa", artista="Banda", disco="Disco", ano="1974")
        m = self.banco.musica(self.id)
        self.assertEqual((m["titulo"], m["disco"], m["ano"], m["nome_origem"]), ("Certa", "Disco", 1974, "dono"))
        self.assertFalse(self.banco.renomear(self.id, "X", "Y", "auto"))
        await self.pede("POST", f"/desfazer/{r['desfazer']}")
        self.assertEqual(self.banco.musica(self.id)["titulo"], "Tideline")

    async def test_dar_nome_novo_e_desfazer(self):
        antes = self.retrato()
        _, r = await self.pede("POST", f"/sem_nome/{self.sem}/nome", titulo="Bug", artista="Banda", disco=None)
        self.assertEqual((self.banco.musica_da_impressao(self.solta), self.banco.musica(r["musica_id"])["nome_origem"]), (r["musica_id"], "dono"))
        h = self.banco.c.execute("SELECT quem FROM historico WHERE musica_id = ?", (r["musica_id"],)).fetchone()
        self.assertEqual((h["quem"], self.banco.sem_nome(self.sem)), ("dono", None))
        await self.pede("POST", f"/desfazer/{r['desfazer']}")
        self.assertEqual(self.retrato(), antes)
        self.assertTrue(self.trecho.exists())

    async def test_dar_nome_de_uma_que_ja_existe(self):
        antes = self.retrato()
        _, r = await self.pede("POST", f"/sem_nome/{self.sem}/nome", titulo="tideline", artista="the slow lanterns")
        self.assertEqual(r["musica_id"], self.id)       # não cria repetida
        await self.pede("POST", f"/desfazer/{r['desfazer']}")
        self.assertEqual(self.retrato(), antes)

    async def test_ponto_pela_letra(self):
        letra = [("the silver lamps are burning low tonight", 10), ("seven brothers crossed a frozen river", 15), ("nobody told the captain where to go", 20), ("under paper mountains we were sleeping", 25)]
        self.banco.salvar_letra(self.id, "ok", [dict(original=t, inicio=i, fim=i + 5) for t, i in letra], "dono")
        self.banco.mudar_sem_nome(self.sem, transcricao=json.dumps([[[i - 8, i - 3, t] for t, i in letra]]))
        await self.pede("POST", f"/sem_nome/{self.sem}/nome", musica_id=self.id)
        await asyncio.sleep(0.05)
        self.assertAlmostEqual(self.banco.impressao(self.solta)["inicio"], 8, delta=1)

    async def test_dois_pedacos_da_mesma_musica(self):
        """Uma parada de 1,5 s dividiu a música. Em qualquer ordem, o segundo pedaço fica 91,5 s depois do primeiro."""
        segundo = self.banco.criar_sem_nome(2091.5, 80, None, self.id)
        imp2 = self.banco.criar_impressao(80)
        self.banco.mudar_sem_nome(segundo, impressao_id=imp2, situacao="do_dono")
        antes = self.retrato()
        for ordem in ((self.sem, segundo), (segundo, self.sem)):
            _, r1 = await self.pede("POST", f"/sem_nome/{ordem[0]}/nome", titulo="Bug", artista="Banda")
            meio = self.retrato()
            _, r2 = await self.pede("POST", f"/sem_nome/{ordem[1]}/nome", musica_id=r1["musica_id"])
            self.assertEqual((r1["ponto"], r2["ponto"]), ("incerto", "certo"))
            self.assertEqual((self.banco.impressao(self.solta)["inicio"], self.banco.impressao(imp2)["inicio"]), (0, 91.5))
            await self.pede("POST", f"/desfazer/{r2['desfazer']}")
            self.assertEqual(self.retrato(), meio)
            await self.pede("POST", f"/desfazer/{r1['desfazer']}")
            self.assertEqual(self.retrato(), antes)

    async def test_sem_saber_o_ponto_nao_ensina_errado(self):
        antes = self.retrato()
        _, r = await self.pede("POST", f"/sem_nome/{self.sem}/nome", musica_id=self.id)       # ela já tem som aprendido, tocado em outra hora
        self.assertEqual((r["ponto"], self.banco.impressao(self.solta)), ("descartado", None))
        await self.pede("POST", f"/desfazer/{r['desfazer']}")
        self.assertEqual(self.retrato(), antes)

    async def test_quem_ainda_procura_nao_e_do_dono(self):
        self.banco.mudar_sem_nome(self.sem, situacao="procurando")
        self.assertEqual((await self.pede("DELETE", f"/sem_nome/{self.sem}"))[0], 409)

    # --- letra ---
    async def test_corrigir_verso_guarda_o_resto(self):
        self.banco.salvar_traducoes({c: "tradução" for c in self.banco.codigos(self.id)}, "auto")
        self.canal.tocar(self.banco.mensagem_musica(self.id), 1.0, 0.0)
        antes, v = self.retrato(), await self.versao()
        novos = [dict(x) for x in VERSOS]
        novos[1]["original"] = "And I am the only light"
        codigo, r = await self.pede("POST", f"/musica/{self.id}/letra", versao=v, situacao="ok", versos=novos)
        salvos = self.banco.versos(self.id)
        self.assertEqual((codigo, [x["fim"] for x in salvos], [x["traducao"] for x in salvos]), (200, [4, 7, 24], ["tradução", None, "tradução"]))
        self.assertEqual(self.canal.musica["letra"]["versos"][1]["original"], "And I am the only light")     # a tela recebe na hora
        self.assertFalse(self.banco.salvar_letra(self.id, "ok", VERSOS, "auto"))
        self.assertEqual((await self.pede("POST", f"/musica/{self.id}/letra", versao=v, situacao="ok", versos=VERSOS))[0], 409)     # outro aparelho, atrasado
        await self.pede("POST", f"/desfazer/{r['desfazer']}")
        self.assertEqual(self.retrato(), antes)

    async def test_traducao_que_chega_nao_atrapalha_a_letra(self):
        v = await self.versao()
        self.banco.salvar_traducoes({c: "tradução" for c in self.banco.codigos(self.id)}, "auto")
        self.assertEqual((await self.pede("POST", f"/musica/{self.id}/letra", versao=v, situacao="ok", versos=VERSOS))[0], 200)

    async def test_tempo_novo_calcula_o_fim(self):
        versos = [dict(original=o, inicio=i, fim=f) for o, i, f in (("a a a", 1.0, None), ("b b b", 3.0, 99), ("c c c", 25.0, 26.0))]
        await self.pede("POST", f"/musica/{self.id}/letra", versao=await self.versao(), situacao="ok", versos=versos)
        self.assertEqual([x["fim"] for x in self.banco.versos(self.id)], [3, 25, 26])

    async def test_letra_que_nao_serve(self):
        for versos in ([], [dict(original="a", inicio=None)], [dict(original="a", inicio=5), dict(original="b", inicio=2)], [dict(original="a", inicio=-1)], [dict(original="a", inicio="x")]):
            self.assertEqual((await self.pede("POST", f"/musica/{self.id}/letra", versao=await self.versao(), situacao="ok", versos=versos))[0], 400, versos)
        self.assertEqual(len(self.banco.versos(self.id)), 3)

    def test_letra_colada(self):
        velhos = [dict(v) for v in VERSOS]
        self.assertEqual(ler_colado("[Refrão]\n\n", velhos), ([], "vazio"))
        self.assertEqual(ler_colado("[Verso 1]\num\n\ndois", velhos)[1], "falta")
        v, como = ler_colado("um\ndois\n[Refrão]\ntrês", velhos)
        self.assertEqual((como, v[2]), ("mantido", {"original": "três", "inicio": 20.0, "fim": 24.0}))
        texto = "[ar:Banda]\n[00:01.00]um\n[00:03.00]\n[00:10.00][00:20.00]dois"
        self.assertEqual(ler_colado(texto, velhos), (ler_lrc(texto), "veio"))
        self.assertEqual([(x["inicio"], x["fim"]) for x in ler_lrc(texto)][:2], [(1, 3), (10, 20)])

    # --- tradução ---
    def test_lingua(self):
        self.assertTrue(e_portugues(["Eu não sei o que fazer", "Quando você vai embora"]))
        for outra in (["The harbour is asleep", "And I'm the only light"], ["Yo no sé lo que quiero", "Pero lo quiero ya"], ["Моя тоска"], ["Oh oh oh"]):
            self.assertFalse(e_portugues(outra), outra)

    async def test_traducao_por_arquivo(self):
        texto = await (await self.site.get(f"{API}/pedido")).text()
        codigos = list(self.banco.codigos(self.id))
        for c in codigos:
            self.assertIn(c, texto)
        _, r = await self.pede("POST", "/traducoes", texto=texto, salvar=True)
        self.assertEqual((r["pedido"], r["prontos"]), (True, 0))        # mandou o próprio pedido por engano
        resposta = f"Claro!\n```\n**{codigos[0]}** | O porto dorme |\n- {codigos[1][:-4]}0000 | errada\nM99V01-ABCD | de outra\n```"
        _, r = await self.pede("POST", "/traducoes", texto=resposta)
        self.assertEqual((r["prontos"], r["recusados"], r["ignoradas"], len(r["faltaram"]), r["desfazer"]), (1, 1, 1, 2, None))
        self.assertIsNone(self.banco.versos(self.id)[0]["traducao"])      # ainda não mandou salvar
        _, r = await self.pede("POST", "/traducoes", texto=resposta, salvar=True)
        self.assertEqual(self.banco.versos(self.id)[0]["traducao"], "O porto dorme")
        self.assertIn("contexto | The harbour is asleep = O porto dorme", await (await self.site.get(f"{API}/pedido")).text())
        await self.pede("POST", f"/desfazer/{r['desfazer']}")
        self.assertIsNone(self.banco.versos(self.id)[0]["traducao"])

    async def test_traducao_a_mao_e_do_dono(self):
        self.banco.salvar_traducoes({list(self.banco.codigos(self.id))[1]: "do automático"}, "auto")
        await self.pede("POST", f"/musica/{self.id}/traducao", versao=await self.versao(), traducoes={"1": "O porto dorme", "2": "do automático", "3": ""})
        self.assertEqual([(v["traducao"], v["traducao_origem"]) for v in self.banco.versos(self.id)], [("O porto dorme", "dono"), ("do automático", "auto"), (None, None)])
        self.assertEqual(self.banco.salvar_traducoes({list(self.banco.codigos(self.id))[0]: "outra"}, "auto")["do_dono"], 1)

    async def test_traducao_a_mao_nao_apaga_a_que_chegou(self):
        v = await self.versao()
        self.banco.salvar_traducoes({list(self.banco.codigos(self.id))[1]: "chegou agora"}, "auto")
        await self.pede("POST", f"/musica/{self.id}/traducao", versao=v, traducoes={"1": "O porto dorme"})
        self.assertEqual([x["traducao"] for x in self.banco.versos(self.id)], ["O porto dorme", "chegou agora", None])

    async def test_pagina(self):
        r = await self.site.get("/painel")
        self.assertEqual(r.status, 200)
        self.assertNotIn("innerHTML = r.", await r.text())


if __name__ == "__main__":
    unittest.main()
