"""As páginas e o canal de avisos."""
import asyncio
import time
from pathlib import Path

from aiohttp import web

from .canal import em_sse

TELAS = Path(__file__).parent / "telas"
SINAL = web.AppKey("sinal", float)


def criar(banco, canal, servicos, pasta_capas, sinal=5.0, escuta=None, tarefas=(), ao_fechar=()):
    """tarefas: funções assíncronas que rodam enquanto o servidor estiver ligado."""
    pasta_capas = Path(pasta_capas)
    pasta_capas.mkdir(parents=True, exist_ok=True)
    ligado_em = time.time()

    async def inicio(_):
        return web.FileResponse(TELAS / "provisoria.html", headers={"Cache-Control": "no-cache"})

    async def eventos(pedido):
        resposta = web.StreamResponse(headers={"Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-store"})
        await resposta.prepare(pedido)
        assistindo = canal.assistir(pedido.app[SINAL])
        try:
            async for m in assistindo:
                await resposta.write(em_sse(m))
        except (ConnectionResetError, asyncio.CancelledError):
            pass  # a tela fechou
        finally:
            await assistindo.aclose()
        return resposta

    async def saude(_):
        return web.json_response({
            "ligado_ha": round(time.time() - ligado_em), "telas": canal.telas, "estado": canal.estado["estado"],
            "microfone": canal.estado["microfone"], "volume": escuta.volume() if escuta else None,
            "musicas": banco.c.execute("SELECT count(*) FROM musica").fetchone()[0], "servicos": servicos.saude()})

    async def ao_desligar(_):
        canal.fechar()

    async def trabalhar(_):
        rodando = [asyncio.create_task(t()) for t in tarefas]
        yield
        for t in rodando:
            t.cancel()
        await asyncio.gather(*rodando, return_exceptions=True)
        for fechar in (*ao_fechar, servicos.fechar):
            await fechar()

    app = web.Application()
    app[SINAL] = sinal
    app.add_routes([web.get("/", inicio), web.get("/eventos", eventos), web.get("/saude", saude), web.static("/capas", pasta_capas)])
    app.on_shutdown.append(ao_desligar)
    app.cleanup_ctx.append(trabalhar)
    return app
