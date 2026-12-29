"""A fila do servidor e o ajudante do PC, ligados de verdade. Só o agy é de mentira."""
import asyncio
import json
import re
import tempfile
import unittest
from pathlib import Path

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

from servidor import ajudante, assinatura, curioso, fila, no_pc
from servidor.ajudante import Ajudante, Registro, ler_cota
from servidor.banco import Banco
from servidor.busca import Busca
from servidor.canal import Canal
from servidor.capas import escolher
from servidor.descobridor import Adiar
from servidor.servicos import Servicos
from servidor.fila import CURIOSIDADES, TRADUCAO, Fila
from servidor.web import criar

INGLES = [{"original": o, "inicio": i * 4.0, "fim": i * 4.0 + 4} for i, o in enumerate(["The harbour is asleep", "And I'm the only light", "The harbour is asleep"])]
CODIGO = re.compile(r"^(M\d+V\d+-\w{4}) \| (.*)$", re.M)


class TesteAjudante(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta, self.hora = Path(t.name), 1000.0
        self.banco, self.canal = Banco(self.pasta / "m.db"), Canal()
        self.addCleanup(self.banco.fechar)
        self.fila = Fila(self.banco, self.canal, self.pasta, relogio=lambda: self.hora, olhar=0.02)
        self.site = TestServer(criar(self.banco, self.canal, Servicos([], []), self.pasta / "capas", fila=self.fila))
        await self.site.start_server()
        self.addAsyncCleanup(self.site.close)
        self.chave = assinatura.ler(self.pasta / "chave-do-ajudante.txt")
        self.pedidos, self.estraga = [], lambda versos: versos
        self.ajudante = Ajudante(str(self.site.make_url("")), self.chave, self.agy, Registro(self.pasta / "registro"), pausa=0.02)

    async def agy(self, texto, esquema):
        self.pedidos.append(texto)
        await asyncio.sleep(0.01)
        versos = self.estraga([{"id": c, "pt": f"{o} em português {n}"} for n, (c, o) in enumerate(CODIGO.findall(texto))])
        return json.dumps({"status": "SUCCESS", "structured_output": {"versos": versos}})

    def musica(self, nome, versos=INGLES, situacao="ok"):
        m = self.banco.criar_musica(nome, "Banda")
        self.banco.salvar_letra(m, situacao, versos, "auto")
        return m

    def traducoes(self, m):
        return [v["traducao"] for v in self.banco.versos(m)]

    async def ate(self, condicao):
        async with asyncio.timeout(10):
            while not condicao():
                await asyncio.sleep(0.01)

    async def ligar(self):
        t = asyncio.create_task(self.ajudante.rodar_sempre())

        async def parar():
            t.cancel()
            await asyncio.gather(t, return_exceptions=True)
        self.addAsyncCleanup(parar)

    async def test_cota_chega_e_envelhece(self):
        balde = {"remaining_fraction": 0.83, "reset_time": "2027-01-02T19:52:05Z"}
        texto = json.dumps({"command": {"data": {"groups": [{"name": "Gemini Models", "buckets": [balde | {"window": "weekly"}, {"window": "5h", "remaining_fraction": 1}]},
                                                            {"name": "Claude and GPT models", "buckets": [balde | {"window": "weekly", "remaining_fraction": 0}]}]}}})

        async def cota():
            return ler_cota(texto)
        self.ajudante.cota = cota
        self.assertIsNone(self.fila.saude()["cota"])
        await self.ligar()
        await self.ate(lambda: self.fila.saude()["cota"])
        self.assertEqual(self.fila.saude()["cota"], {"semana": {"resta": 0.83, "volta": 1798919525.0}, "cinco_horas": {"resta": 1.0, "volta": None}})
        self.hora += fila.COTA_VELHA + 1                  # o PC desligou: número velho não aparece
        self.assertIsNone(self.fila.saude()["cota"])
        async with aiohttp.ClientSession() as s:          # sem a chave, ninguém muda o número
            self.assertEqual((await s.post(self.site.make_url(fila.COTA), json={})).status, 403)

    # --- a capa que o iTunes não tem ---
    async def test_capa_do_spotify(self):
        baixadas, procuradas = [], []

        async def pegar(url, parametros=None):
            baixadas.append(url)
            return 200, b"\xff\xd8\xff uma foto"

        class Capas:
            def procurar(self, m):
                procuradas.append(m["titulo"])
                return {"Tem": "https://i.scdn.co/image/a", "Estranha": "https://outro.exemplo/a"}.get(m["titulo"])
        ids = {t: self.banco.criar_musica(t, "Banda", **r) for t, r in (("Tem", {}), ("Estranha", {}), ("Não tem", {}), ("Já tem", {"capa": "9.jpg"}), ("Do iTunes", {"capa_url": "https://a.mzstatic.com/a.jpg"}))}
        self.fila.busca, self.ajudante.capas = Busca(self.banco, self.canal, self.pasta / "capas", pegar=pegar), Capas()
        await self.ligar()
        await self.ate(lambda: self.banco.musica(ids["Tem"])["capa"])
        self.assertEqual(self.banco.musica(ids["Tem"])["capa"], f"{ids['Tem']}.jpg")
        self.assertTrue((self.pasta / "capas" / f"{ids['Tem']}.jpg").is_file())
        await asyncio.sleep(0.2)
        self.assertEqual((sorted(procuradas), baixadas), (["Estranha", "Não tem", "Tem"], ["https://i.scdn.co/image/a"]))      # uma vez cada
        self.hora += fila.COM_ELE + 1
        await self.ate(lambda: procuradas.count("Estranha") == 2)       # a que não baixou volta; a que não existe espera uma semana
        self.assertEqual(procuradas.count("Não tem"), 1)
        self.hora += fila.SEM_CAPA
        await self.ate(lambda: procuradas.count("Não tem") == 2)

    async def test_capa_nao_passa_por_cima_do_dono(self):
        m = self.banco.criar_musica("Tem", "Banda")
        self.fila.busca = Busca(self.banco, self.canal, self.pasta / "capas", pegar=None)

        laco = asyncio.get_running_loop()

        async def corrigir():
            self.banco.corrigir_nome(m, "Outro nome", "Banda", None, None)

        class Capas:
            def procurar(_, d):                  # roda em outro fio, e o banco é deste
                asyncio.run_coroutine_threadsafe(corrigir(), laco).result(5)
                return "https://i.scdn.co/image/a"
        self.ajudante.capas = Capas()
        async with aiohttp.ClientSession() as s:
            self.assertEqual(await self.ajudante.uma_capa(s), 0)
        self.assertIsNone(self.banco.musica(m)["capa"])

    async def test_spotify_recusa_e_o_resto_continua(self):
        class Capas:
            def procurar(self, m):
                raise OSError("espere 10 min")
        m = self.musica("Harbour")
        self.fila.busca, self.ajudante.capas = object(), Capas()
        async with aiohttp.ClientSession() as s:
            self.assertEqual(await self.ajudante.uma_capa(s), ajudante.SEM_SPOTIFY)
        await self.ligar()
        await self.ate(lambda: all(self.traducoes(m)))

    def test_escolhe_a_edicao_certa(self):
        def faixa(nome, artistas, disco, url, tipo="album"):
            return {"name": nome, "artists": [{"name": a} for a in artistas], "album": {"name": disco, "album_type": tipo, "images": [{"width": 64, "url": "p"}, {"width": 640, "url": url}]}}
        faixas = [faixa("Mar (Ao Vivo)", ["Banda"], "Show", "vivo"), faixa("Mar", ["Outra"], "Disco", "outra"), faixa("Mar", ["Banda"], "Coletânea", "coletanea", "compilation"),
                  faixa("Mar", ["Convidado", "Banda"], "Single", "single", "single"), faixa("Mar (feat. X)", ["Banda"], "Disco", "disco")]
        m = {"titulo": "Mar", "artista": "banda", "disco": "DISCO"}
        self.assertEqual([escolher(m, faixas), escolher(m | {"disco": None}, faixas[:4]), escolher(m, faixas[:2])], ["disco", "single", None])

    # --- o que a TV Box pede para achar o nome de uma música ---
    async def test_a_letra_e_ouvida_e_pesquisada_no_pc(self):
        class Ouvinte:
            async def transcrever(self, arquivos):
                return [[[0, 2.5, str(len(a.read_bytes()))]] for a in arquivos]
        som = self.pasta / "x.wav"
        som.write_bytes(b"um som" * 400_000)          # maior que o limite comum de uma mensagem
        ouvir, procurar = no_pc.Transcritor(self.fila), no_pc.Pesquisa(self.fila)
        with self.assertRaises(Adiar):                 # PC desligado: espera, sem contar falha
            await ouvir.transcrever([som])
        self.assertTrue(ouvir.esperando)
        self.ajudante.transcritor = Ouvinte()
        await self.ligar()
        await self.ate(self.fila.ligado)
        self.assertEqual(await ouvir.transcrever([som, som]), [[[0.0, 2.5, "2400000"]]] * 2)

        async def agy(texto, esquema):
            self.pedidos.append(texto)
            return json.dumps({"status": "SUCCESS", "structured_output": self.achado})
        self.ajudante.rodar, self.achado = agy, {"artista": "Banda", "musica": "Canção"}
        self.assertEqual(await procurar.procurar("a letra ouvida"), ("Canção", "Banda"))
        self.achado = {"artista": "", "musica": ""}
        self.assertIsNone(await procurar.procurar("outra"))
        self.assertIn("a letra ouvida", next((self.pasta / "registro").iterdir()).read_text("utf8"))      # fica no registro do dono
        self.assertEqual(self.fila._pedidos, {})

    async def test_defeito_no_pc_conta_como_falha(self):
        await self.ligar()
        await self.ate(self.fila.ligado)
        som = self.pasta / "x.wav"
        som.write_bytes(b"x")
        with self.assertRaisesRegex(OSError, "sem o Whisper"):
            await no_pc.Transcritor(self.fila).transcrever([som])

    async def test_pc_que_some_no_meio_adia(self):
        self.fila._visto = self.hora
        antes, no_pc.DEMORA[no_pc.PROCURAR] = no_pc.DEMORA[no_pc.PROCURAR], 0.05
        self.addCleanup(no_pc.DEMORA.update, {no_pc.PROCURAR: antes})
        with self.assertRaises(Adiar):
            await no_pc.Pesquisa(self.fila).procurar("x")
        self.assertEqual(self.fila._pedidos, {})

    async def test_pc_desligado_ou_religado_no_meio(self):
        self.fila._visto = self.hora
        t = asyncio.create_task(no_pc.Pesquisa(self.fila).procurar("x"))
        await asyncio.sleep(0.05)
        async with aiohttp.ClientSession() as s:
            um = await self.ajudante._falar(s, "GET", "/ajudante/descobrir")          # levou e religou
            self.assertEqual(await self.ajudante._falar(s, "GET", "/ajudante/descobrir"), um)
        self.hora += fila.ESPERA * 2                                                  # agora desligou de vez
        with self.assertRaises(Adiar):
            await asyncio.wait_for(t, 5)

    async def test_musica_nova_e_traduzida_e_chega_na_tela(self):
        await self.ligar()
        await self.ate(lambda: self.fila.saude()["ligado"])
        m = self.musica("Tideline")                       # entrou com o ajudante já esperando
        self.canal.tocar(self.banco.mensagem_musica(m), 1.0, 0.0)
        await self.ate(lambda: all(self.traducoes(m)))
        a, _, c = self.traducoes(m)
        self.assertEqual(a, c)                            # verso repetido, mesma tradução
        self.assertEqual([v["traducao"] for v in self.canal.musica["letra"]["versos"]], self.traducoes(m))
        self.assertEqual((len(self.pedidos), self.fila.saude()["sem_traducao"]), (1, 0))

    async def test_so_vai_o_que_precisa(self):
        self.musica("Rascunho", situacao="rascunho")
        self.musica("Nossa", [{"original": o, "inicio": 1.0, "fim": 2.0} for o in ("Eu não sei o que você quer de mim", "Mas a gente ainda vai se ver por aí")])
        m = self.musica("Tideline")
        c = list(self.banco.codigos(m))
        self.banco.salvar_traducoes({c[0]: "O porto dorme"}, "dono")
        await self.ligar()
        await self.ate(lambda: all(self.traducoes(m)))
        self.assertEqual((len(self.pedidos), self.traducoes(m)[0]), (1, "O porto dorme"))
        self.assertIn("contexto | The harbour is asleep = O porto dorme", self.pedidos[0])
        self.assertNotIn(c[0], self.pedidos[0])

    async def test_resposta_incompleta_ou_inventada(self):
        m = self.musica("Tideline")
        self.estraga = lambda versos: [versos[0], {"id": "M999V01-AAAA", "pt": "x"}, {"id": versos[1]["id"], "pt": " "}]
        await self.ligar()
        await self.ate(lambda: self.traducoes(m)[0])
        await asyncio.sleep(0.1)
        self.assertEqual((self.traducoes(m)[1:], len(self.pedidos)), ([None, None], 1))      # não insiste na hora
        self.estraga = lambda versos: versos
        self.hora += 61
        await self.ate(lambda: all(self.traducoes(m)))
        self.assertEqual(len(self.pedidos), 2)

    async def test_agy_com_defeito_nao_gasta_cota(self):
        self.musica("Tideline")

        def quebra(_):
            raise OSError("sem cota")
        self.estraga = quebra
        await self.ligar()
        await self.ate(lambda: self.fila._falhas)
        for passou, total in ((59, 1), (2, 2), (300, 2), (301, 3)):
            self.hora += passou
            await asyncio.sleep(0.25)
            self.assertEqual(len(self.pedidos), total)

    async def test_ajudante_que_sumiu_devolve_a_musica(self):
        m = self.musica("Tideline")
        async with aiohttp.ClientSession() as s:
            self.assertEqual((await self.ajudante._falar(s, "GET", "/ajudante/pedido"))["musica"], m)      # levou e nunca respondeu
        self.assertIsNone(self.fila._proxima())
        self.hora += fila.COM_ELE
        self.assertEqual(self.fila._proxima()[1]["id"], m)

    async def test_a_que_toca_vai_primeiro(self):
        a, b, c = (self.musica(n) for n in "ABC")
        self.assertEqual(self.fila._proxima()[1]["id"], c)
        self.canal.tocar(self.banco.mensagem_musica(a), 1.0, 0.0)
        self.assertEqual(self.fila._proxima()[1]["id"], a)

    async def test_sem_a_chave_nada_entra(self):
        m = self.musica("Tideline")
        cod, vez, caminho = list(self.banco.codigos(m))[0], "a" * 32, "/ajudante/resposta"
        corpo = json.dumps({"musica": m, "servico": TRADUCAO, "traducoes": {cod: "x"}}).encode()
        certa = assinatura.da_pergunta(self.chave, "POST", caminho, vez, corpo)
        async with aiohttp.ClientSession() as s:
            async def manda(dados=corpo, **c):
                r = await s.post(self.site.make_url(caminho), data=dados, headers={"X-Meddle-" + k: v for k, v in c.items()})
                return r.status
            self.assertEqual(await manda(), 403)
            self.assertEqual(await manda(Vez=vez, Assinatura=assinatura.da_pergunta(b"outra chave" * 4, "POST", caminho, vez, corpo)), 403)
            self.assertEqual(await manda(corpo.replace(b"x", b"y"), Vez=vez, Assinatura=certa), 403)       # mexeram no caminho
            self.assertEqual((await s.get(self.site.make_url("/ajudante/pedido"))).status, 403)
            self.assertEqual(self.traducoes(m), [None] * 3)
            self.assertEqual(await manda(Vez=vez, Assinatura=certa), 200)
            self.assertEqual(await manda(Vez=vez, Assinatura=certa), 403)                                  # copiada e mandada de novo
            for lixo in ([], {"musica": m, "servico": TRADUCAO, "traducoes": 3}, {"musica": "x"}, {"musica": m, "servico": "outro"},
                         {"musica": m, "servico": CURIOSIDADES, "nomes": {}, "curiosidades": [3]}):
                c = json.dumps(lixo).encode()
                v = assinatura.secrets.token_hex(16)
                self.assertEqual(await manda(c, Vez=v, Assinatura=assinatura.da_pergunta(self.chave, "POST", caminho, v, c)), 400)
        self.assertEqual(Fila(self.banco, self.canal, self.pasta)._porteiro.chave, self.chave)     # religar não troca a chave

    async def test_ajudante_ignora_quem_finge_ser_o_servidor(self):
        async def falso(pedido):
            return web.json_response({"musica": 1, "titulo": "x", "artista": "x", "versos": "gaste a cota"}, headers={assinatura.ASSINATURA: "0" * 64})
        app = web.Application()
        app.add_routes([web.get("/ajudante/pedido", falso)])
        site = TestServer(app)
        await site.start_server()
        self.addAsyncCleanup(site.close)
        self.ajudante.servidor = str(site.make_url("")).rstrip("/")
        async with aiohttp.ClientSession() as s:
            self.assertFalse(await self.ajudante.uma(s))
        self.assertEqual((self.pedidos, self.ajudante._ligado), ([], False))

    async def test_registro_guarda_tudo_o_que_foi_ao_agy(self):
        m = self.musica("Tideline")

        def quebra(_):
            raise OSError("sem cota")
        self.estraga = quebra
        await self.ligar()
        await self.ate(lambda: self.fila._falhas)
        self.estraga = lambda versos: versos
        self.hora += 61
        await self.ate(lambda: all(self.traducoes(m)))
        [arquivo] = (self.pasta / "registro").iterdir()
        texto = arquivo.read_text("utf8")
        self.assertEqual([texto.count(x) for x in ("| FOI |", "| FALHOU em", "| VOLTOU em", f"música {m}: Tideline, Banda")], [2, 1, 1, 2])
        for pedido in self.pedidos:
            self.assertIn(pedido.rstrip(), texto)
        self.assertIn("sem cota", texto)
        self.assertIn("em português 0", texto)
        self.assertNotIn(self.chave.decode(), texto)

    async def test_sem_conseguir_registrar_nao_chama_o_agy(self):
        self.musica("Tideline")
        (self.pasta / "registro").write_text("ocupa o lugar da pasta")
        await self.ligar()
        await self.ate(lambda: self.fila._falhas)
        self.assertEqual(self.pedidos, [])

    async def test_nao_desfaz_a_do_dono_nem_letra_trocada(self):
        m = self.musica("Tideline")
        solta = asyncio.Event()

        async def agy(texto, esquema):
            r = await TesteAjudante.agy(self, texto, esquema)
            await solta.wait()
            return r
        self.ajudante.rodar = agy
        await self.ligar()
        await self.ate(lambda: self.pedidos)
        self.banco.traduzir_a_mao(m, {1: "O porto dorme"})        # o dono escreveu enquanto o agy pensava
        solta.set()
        await self.ate(lambda: all(self.traducoes(m)))
        self.assertEqual(self.traducoes(m)[0], "O porto dorme")

    async def test_servidor_volta_depois_de_cair(self):
        m, certo = self.musica("Tideline"), self.ajudante.servidor
        self.ajudante.servidor = "http://127.0.0.1:9"
        await self.ligar()
        await self.ate(lambda: self.ajudante._ligado is False)
        self.ajudante.servidor = certo
        await self.ate(lambda: all(self.traducoes(m)))

    # --- curiosidades ---
    PAGINA = "\n".join(["Tideline is the closing track of Harbour, the second album by the band Banda.",
                        "The singer wrote it on a ferry during a storm, using the back of a ticket as paper.", "Reviews were kind and the tour was long, said the drummer years later."])

    def preparar_curiosidades(self, escritas, valem=(1,), paginas=None):
        self.hora = fila.NADA * 2.0
        self.abertos = []

        async def abrir(links):
            self.abertos += links
            return [("https://revista.exemplo/tideline", self.PAGINA)] if paginas is None else paginas

        async def agy(texto, esquema):
            self.pedidos.append(texto)
            if esquema is None:
                return json.dumps({"status": "SUCCESS", "response": "1. [Revista](https://busca.exemplo/abc==)\nhttps://busca.exemplo/def."})
            campo = {"curiosidades": escritas} if "curiosidades" in json.loads(esquema)["properties"] else {"valem": list(valem)}
            return json.dumps({"status": "SUCCESS", "structured_output": campo})
        self.ajudante.rodar, self.ajudante.abrir = agy, abrir

    def procurada(self, m):
        return lambda: self.banco.musica(m)["curiosidades_em"]

    async def test_curiosidade_com_fonte_chega_na_tela(self):
        boa = {"texto": "O cantor escreveu a música numa balsa, no meio de uma tempestade.", "pagina": 1, "prova": "The singer wrote it on a ferry during a storm"}
        self.preparar_curiosidades([boa, boa | {"prova": "The singer wrote it on a train in the summer"}, boa | {"pagina": 7}], valem=(1, 2, 3))
        m = self.musica("Tideline", [], "sem_letra")
        self.canal.tocar(self.banco.mensagem_musica(m), 1.0, 0.0)
        await self.ligar()
        await self.ate(self.procurada(m))
        self.assertEqual(self.abertos, ["https://busca.exemplo/abc==", "https://busca.exemplo/def"])
        self.assertEqual(self.canal.musica["curiosidades"], [{"texto": boa["texto"], "fonte": "revista.exemplo", "link": "https://revista.exemplo/tideline"}])
        self.assertIn("ferry", json.loads(self.banco.musica(m)["curiosidades"])[0]["prova"])
        self.assertEqual((len(self.pedidos), (self.pasta / "registro").exists()), (3, True))

    async def test_curiosidade_que_diz_mais_do_que_a_prova(self):
        self.preparar_curiosidades([{"texto": "O cantor ganhou um prêmio por esta música.", "pagina": 1, "prova": "The singer wrote it on a ferry during a storm"}], valem=())
        m = self.musica("Tideline", [], "sem_letra")
        await self.ligar()
        await self.ate(self.procurada(m))
        self.assertIsNone(self.banco.musica(m)["curiosidades"])
        n = len(self.pedidos)
        await asyncio.sleep(0.1)
        self.assertEqual(len(self.pedidos), n)                       # não achou: só procura de novo no mês que vem
        self.assertEqual(self.banco.sem_curiosidades(self.banco.musica(m)["curiosidades_em"] + 1)[0]["id"], m)

    async def test_banda_de_mesmo_nome_nao_serve(self):
        self.preparar_curiosidades([], paginas=[("https://x.exemplo/a", "Banda is a folk duo from Oslo known for a song called Winter Light.")])
        m = self.musica("Tideline", [], "sem_letra")
        await self.ligar()
        await self.ate(self.procurada(m))
        self.assertEqual(len(self.pedidos), 1)                       # nem chegou a escrever

    async def test_nome_corrigido_no_meio_da_busca(self):
        self.preparar_curiosidades([{"texto": "O cantor escreveu a música numa balsa.", "pagina": 1, "prova": "The singer wrote it on a ferry during a storm"}])
        m = self.musica("Tideline", [], "sem_letra")
        d = {"musica": m, "servico": CURIOSIDADES, "nomes": fila._nomes(self.banco.musica(m)), "curiosidades": [dict(texto="x" * 30, fonte="a", link="https://a.b/c", prova="p")]}
        self.banco.corrigir_nome(m, "Outra", "Banda", None, None)
        self.assertEqual(self.fila._achou(m, d), (0, ""))
        self.assertIsNone(self.banco.musica(m)["curiosidades_em"])
        d["nomes"] = fila._nomes(self.banco.musica(m))
        self.assertEqual(self.fila._achou(m, d)[0], 1)
        self.banco.corrigir_nome(m, "Mais uma", "Banda", None, None)
        self.assertEqual(self.banco.mensagem_musica(m)["curiosidades"], [])

    async def test_traducao_nunca_espera_curiosidade(self):
        self.hora = fila.NADA * 2.0
        a, b = self.musica("A"), self.musica("B", [], "sem_letra")
        self.assertEqual([x[:1] + (x[1]["id"],) for x in (self.fila._proxima(), self.fila._proxima(True))], [(TRADUCAO, a)] * 2)
        self.fila._fora[TRADUCAO, a] = self.hora + 9
        self.assertEqual((self.fila._proxima()[0], self.fila._proxima()[1]["id"], self.fila._proxima(True)), (CURIOSIDADES, b, None))


class TestePaginas(unittest.IsolatedAsyncioTestCase):
    async def test_link_nao_entra_na_rede_de_casa(self):
        for u in ("http://127.0.0.1:8770/painel", "http://192.0.2.1/a", "http://[::1]/a", "file:///c:/x", "http://roteador/a", "https://a.exemplo:8443/a", "https://u:s@a.exemplo/a"):
            self.assertFalse(curioso._serve(u), u)
        self.assertTrue(curioso._serve("https://revista.exemplo/a"))
        self.assertEqual(await curioso.abrir_todas(["http://localhost.localdomain/a", "http://localtest.me/a"]), [])
        with self.assertRaises(OSError):
            await curioso._SoInternet().resolve("localhost", 80)

    async def test_wikipedia_so_com_contato(self):
        with self.assertRaisesRegex(OSError, "contato"):
            await curioso.abrir(None, "https://en.wikipedia.org/wiki/Tideline")

    def test_nome_sem_o_enfeite_das_lojas(self):
        for nome, limpo in {
                "Live Forever (Remaster)": "Live Forever", "Definitely Maybe (2014 Remaster)": "Definitely Maybe", "Gone Girl - Single": "Gone Girl",
                "A Modern Job - EP": "A Modern Job", "Promise Everything (Deluxe)": "Promise Everything", "Heroes - 2017 Remaster": "Heroes",
                "I Follow Rivers (The Magician Remix)": "I Follow Rivers", "Alive (Live at the Moore)": "Alive", "Alive [Live]": "Alive",
                "(What's the Story) Morning Glory? [Remastered]": "(What's the Story) Morning Glory?", "(I Just) Died in Your Arms": "(I Just) Died in Your Arms",
                "Live and Let Die": "Live and Let Die", "Long Live (The King)": "Long Live (The King)", "(Remix)": "(Remix)", "Anti-Hero": "Anti-Hero"}.items():
            self.assertEqual(curioso.nome_limpo(nome), limpo)

    async def test_remaster_acha_as_paginas_da_musica(self):
        pedidos = []

        async def rodar(texto, esquema):
            pedidos.append(texto)
            if esquema is None:
                return json.dumps({"status": "SUCCESS", "response": "https://x.exemplo/a"})
            campo = {"curiosidades": []}
            return json.dumps({"status": "SUCCESS", "structured_output": campo})

        async def abrir_todas(links):
            return [(links[0], "The Slow Lanterns gravaram Tideline numa noite só, com a janela aberta.")]
        await curioso.curiosidades(rodar, {"titulo": "Tideline (Remaster)", "artista": "The Slow Lanterns", "disco": "Harbor (2014 Remaster)", "ano": 1994}, abrir_todas)
        self.assertEqual(len(pedidos), 2)          # a página passou no filtro e chegou à escrita
        self.assertNotIn("Remaster", "".join(pedidos))

    async def test_contato_so_vai_para_a_wikipedia(self):
        mandados = []

        class Resposta:
            def __init__(self, url):
                self.status, self.headers = (200, {}) if "tideline" in url else (302, {"Location": DEPOIS[url]})
                self.content_type, self.charset, self.content = "text/html", "utf8", self

            def raise_for_status(self):
                pass

            async def iter_chunked(self, _):
                yield b"<p>x</p>"

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                pass

        class Sessao:
            def get(self, url, allow_redirects, headers):
                mandados.append((url, headers["User-Agent"]))
                return Resposta(url)
        DEPOIS = {"https://busca.exemplo/a": "https://en.wikipedia.org/wiki/b", "https://en.wikipedia.org/wiki/b": "https://xwikipedia.org/tideline"}
        await curioso.abrir(Sessao(), "https://busca.exemplo/a", "https://dono.exemplo")
        self.assertEqual([("dono.exemplo" in quem) for _, quem in mandados], [False, True, False])

    def test_texto_da_pagina(self):
        html = """<html><head><style>p{}</style><script>var a = "isto é programa e não pode aparecer na leitura";</script></head><body><nav><a>um menu comprido que
            não interessa a ninguém nesta página</a></nav><p>The singer wrote <b>it</b> on a ferry[12] during a &quot;storm&quot; in 1998.</p><p>curto</p></body></html>"""
        self.assertEqual(curioso.texto_da_pagina(html), 'The singer wrote it on a ferry during a "storm" in 1998.')

    def test_comparacao_ignora_acento_aspas_e_caixa(self):
        self.assertIn(curioso.palavras("it’s “Cabeçalho”"), curioso.palavras("Yes, it's CABECALHO!"))
        m = {"titulo": "Freak", "artista": "Silverchair", "disco": "Freak Show", "ano": 1997}
        self.assertFalse(curioso.fala_dela("Silverchair is a band. Freaky things happen.", m))
        self.assertTrue(curioso.fala_dela("SILVERCHAIR released ‘Freak’ in 1997.", m))

    def test_material_longo_cabe_e_guarda_o_que_importa(self):
        texto = "\n".join(["Uma linha qualquer sem nada de interessante para nós aqui."] * 900 + ["Silverchair wrote Freak in a garage, their parents say today."] + ["Mais uma linha qualquer."] * 900)
        saida = curioso.o_que_interessa(texto, {"titulo": "Freak", "artista": "Silverchair", "disco": None})
        self.assertIn("garage", saida)
        self.assertLessEqual(len(saida), curioso.POR_PAGINA)
