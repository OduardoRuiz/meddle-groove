"""As páginas e o canal de avisos."""
import asyncio
import time
from pathlib import Path

from aiohttp import web

from .canal import em_sse
from .celular import CABECALHO

TELAS = Path(__file__).parent / "telas"
SINAL = web.AppKey("sinal", float)


def criar(banco, canal, servicos, pasta_capas, sinal=5.0, escuta=None, tarefas=(), ao_fechar=(), descobridor=None, celular=None, painel=None, fila=None, busca=None, aparelho=None, copias=None, tv=None, fone=None):
    """aparelho: função que mede o aparelho (servidor/aparelho.py). tarefas: funções assíncronas que rodam enquanto o servidor estiver ligado."""
    pasta_capas = Path(pasta_capas)
    pasta_capas.mkdir(parents=True, exist_ok=True)
    ligado_em = time.time()

    async def inicio(_):
        return web.FileResponse(TELAS / "index.html", headers={"Cache-Control": "no-cache"})

    async def pagina_do_painel(_):
        return web.FileResponse(TELAS / "painel.html", headers={"Cache-Control": "no-cache"})

    async def eventos(pedido):
        return await avisar(pedido, canal)

    async def eventos_do_fone(pedido):
        if "painel" in pedido.query:
            return await avisar(pedido, fone.canal)
        fone.entrou(pedido.remote)
        try:
            return await avisar(pedido, fone.canal)
        finally:
            fone.saiu(pedido.remote)

    async def avisar(pedido, canal):
        resposta = web.StreamResponse(headers={"Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-store"})
        await resposta.prepare(pedido)
        assistindo = canal.assistir(pedido.app[SINAL], painel="painel" in pedido.query)
        try:
            async for m in assistindo:
                await resposta.write(em_sse(m))
        except (ConnectionResetError, asyncio.CancelledError):
            pass  # a tela fechou
        finally:
            await assistindo.aclose()
        return resposta

    async def saude(_):
        lista = servicos.saude()
        if descobridor:      # "letra" não está em Servicos: ela leva minutos e trabalha em segundo plano
            lista = [descobridor.saude() | {"ordem": s["ordem"]} if s["nome"] == "letra" else s for s in lista]
        conta = dict(banco.c.execute("SELECT situacao, count(*) FROM sem_nome GROUP BY situacao").fetchall())
        return web.json_response({
            "ligado_ha": round(time.time() - ligado_em), "telas": canal.telas, "estado": canal.estado["estado"],
            "microfone": canal.estado["microfone"], "volume": escuta.volume() if escuta else None,
            "corte": round(escuta.volume_minimo) if escuta else None,
            "som_vem_de": escuta.ouvido.fonte if escuta and canal.estado["microfone"] else None,
            "musicas": banco.c.execute("SELECT count(*) FROM musica").fetchone()[0], "sem_nome": {"procurando": conta.get("procurando", 0), "esperando_o_dono": conta.get("do_dono", 0)}, "servicos": lista,
            "ajudante": fila.saude() if fila else None, "sites": busca.saude() if busca else [], "backup": copias.saude() if copias else None, "agora": time.time(), "desligados": sorted(painel.chaves.desligados) if painel else [],
            "aparelho": await asyncio.to_thread(aparelho) if aparelho else None}, headers={"Cache-Control": "no-store"})

    async def ouvir(pedido):
        """O botão da tela do celular. Não pede senha: só faz o servidor perguntar de novo."""
        if CABECALHO not in pedido.headers:        # um site aberto no mesmo navegador não consegue mandar este cabeçalho
            raise web.HTTPForbidden()
        return web.Response(status=204 if escuta and escuta.ouvir_de_novo() else 409)

    async def nao_e(pedido):
        """O botão "não é essa" da tela do celular. Sem senha, como o de ouvir de novo: só mexe na vez que está tocando."""
        if CABECALHO not in pedido.headers:
            raise web.HTTPForbidden()
        try:
            id_ = int((await pedido.json())["musica"])
        except (KeyError, TypeError, ValueError):
            raise web.HTTPBadRequest() from None
        return web.Response(status=204 if escuta and escuta.nao_e(id_) else 409)

    async def na_tv(pedido):
        """O botão "TV" da tela do celular. Sem senha: só abre, na TV da casa, a tela deste servidor."""
        if CABECALHO not in pedido.headers:
            raise web.HTTPForbidden()
        return web.json_response({"tv": await tv.abrir()}, headers={"Cache-Control": "no-store"})

    async def ao_desligar(_):
        canal.fechar()
        if fone:                  # a página aberta seguraria o desligamento
            fone.canal.fechar()
        if celular:
            await celular.fechar()

    async def trabalhar(_):
        rodando = [asyncio.create_task(t()) for t in tarefas]
        yield
        for t in rodando:
            t.cancel()
        await asyncio.gather(*rodando, return_exceptions=True)
        for fechar in (*ao_fechar, servicos.fechar):
            await fechar()

    app = web.Application(middlewares=[painel.porteiro] if painel else [])
    app[SINAL] = sinal
    app.add_routes([web.get("/", inicio), web.get("/eventos", eventos), web.get("/saude", saude), web.post("/ouvir", ouvir), web.post("/nao_e", nao_e),
                    web.static("/capas", pasta_capas), web.static("/tela", TELAS)])
    if celular:
        app.add_routes([web.post("/som", celular.receber)])
    if tv:
        app.add_routes([web.post("/tv", na_tv)])
        ao_fechar = (tv.fechar, *ao_fechar)
    if fila:
        app.add_routes(fila.rotas())
    if fone:
        app.add_routes([web.get("/fone/eventos", eventos_do_fone), *fone.rotas()])
        tarefas, ao_fechar = (*tarefas, fone.rodar, fone.procurar_sempre), (fone.fechar, *ao_fechar)
    if painel:
        app.add_routes([web.get("/painel", pagina_do_painel), *painel.rotas()])
        ao_fechar = (painel.fechar, *ao_fechar)
    app.on_shutdown.append(ao_desligar)
    app.cleanup_ctx.append(trabalhar)
    return app
