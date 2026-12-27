"""Tradução por arquivo (STYLE.md, seção 9): o pedido que vai para a IA e a leitura do que ela devolve.
Só letra confirmada e em outra língua é traduzida. Cada verso volta pelo seu código.

Dois caminhos: o arquivo .md, pelo painel, e a fila automática, que o ajudante do PC esvazia (servidor/ajudante.py)."""
import asyncio
import json
import logging
import re
import time
from pathlib import Path

from aiohttp import web

from . import assinatura
from .versos import codigo

log = logging.getLogger(__name__)
ESPERA = 25          # segundos que o pedido do ajudante fica aberto quando não há nada para traduzir
COM_ELE = 180        # segundos para o ajudante responder. Depois disso, a música volta para a fila
TENTAR_DE_NOVO = (60, 600, 3600, 6 * 3600, 24 * 3600)     # segundos, a cada falha da mesma música
TAMANHO = 500        # letras, no máximo, por verso traduzido
TITULO = "# Pedido de tradução de letras"
REGRAS = """- Leia a música inteira antes de começar e mantenha o sentido e o tom dela.
- Traduza o sentido, não palavra por palavra. Use português falado no Brasil.
- Seja curto: a tradução deve ter mais ou menos o tamanho do verso.
- Mantenha gírias e palavrões no mesmo peso. Não suavize.
- Verso repetido recebe sempre a mesma tradução.
- Nomes próprios e sons como "oh oh" ficam como estão.
- Uma tradução por verso. Não junte, não separe, não pule e não mude a ordem.
- Os versos marcados como "contexto" já estão traduzidos. Use só para entender a música e não os devolva."""
LINHA = re.compile(r"^[\s|>*`\-]*(M\d+V\d+-[0-9A-F]{4})[*`]*\s*[|:]?\s*(.*)$", re.I)


def faltam(banco):
    """[(música, versos)] das que ainda têm verso sem tradução."""
    saida = []
    for m in banco.c.execute("SELECT * FROM musica WHERE letra IN ('ok', 'sem_tempo') AND NOT coalesce(portugues, 0) "
                         "AND id IN (SELECT musica_id FROM verso WHERE traducao IS NULL) ORDER BY id").fetchall():
        versos = banco.versos(m["id"])
        if any(not v["traducao"] for v in versos):
            saida.append((m, versos))
    return saida


def _versos_do_pedido(m, versos):
    return "\n".join([f"### {m['titulo']}, {m['artista']}", "", *(
        f"contexto | {v['original']} = {v['traducao']}" if v["traducao"] else f"{codigo(m['id'], v['numero'], v['original'])} | {v['original']}" for v in versos), ""])


def pedido(banco, lote):
    """O arquivo .md completo: como traduzir, como responder e os versos. Vazio se não falta nada."""
    musicas = faltam(banco)
    if not musicas:
        return ""
    n = sum(not v["traducao"] for _, versos in musicas for v in versos)
    return f"""{TITULO}

Você vai traduzir letras de música para o português do Brasil. A tradução aparece embaixo de cada verso, numa tela de karaokê.

## Como traduzir

{REGRAS}

## Como responder

Devolva **um arquivo Markdown** chamado `traducao-{lote}.md`. Se não puder criar arquivo, responda com o mesmo conteúdo em texto.

O arquivo tem só isto, sem comentários antes ou depois:

```
---
formato: meddle-groove-traducao
versao: 1
lote: {lote}
---

## Nome da música
CÓDIGO | tradução do verso
CÓDIGO | tradução do verso
```

Copie cada código exatamente como está, inclusive a parte depois do traço. São **{n} {'verso' if n == 1 else 'versos'}** em \
{len(musicas)} {'música' if len(musicas) == 1 else 'músicas'}: confira se devolveu todos.

## Versos para traduzir

""" + "\n".join(_versos_do_pedido(m, versos) for m, versos in musicas)


def ler_resposta(banco, texto):
    """{código: tradução} do que serve, e a conta do resto. Quem chama decide se salva."""
    if re.search("^" + re.escape(TITULO), texto, re.M):
        return {}, dict(pedido=True, faltaram=[], recusados=0, ignoradas=0)
    esperados = {codigo(m["id"], v["numero"], v["original"]): v["original"] for m, versos in faltam(banco) for v in versos if not v["traducao"]}
    lugares = {c.split("-")[0] for c in esperados}
    tem, recusados, ignoradas = {}, 0, 0
    for linha in texto.splitlines():
        if not (achou := LINHA.match(linha)):
            continue
        cod, dito = achou[1].upper(), re.sub(r"[\s|]+$", "", achou[2])
        if cod in esperados:
            if dito:
                tem[cod] = dito
        elif cod.split("-")[0] in lugares:
            recusados += 1
        else:
            ignoradas += 1
    musicas = {c.split("V")[0] for c in tem}      # o que falta das músicas que não vieram não é erro desta resposta
    faltaram = [dict(codigo=c.split("-")[0], original=o) for c, o in esperados.items() if c not in tem and c.split("V")[0] in musicas]
    return tem, dict(pedido=False, faltaram=faltaram, recusados=recusados, ignoradas=ignoradas)


# --- automática: a fila que o ajudante esvazia (servidor/ajudante.py) ---
class Fila:
    """O ajudante pede e fica esperando; assim que entra letra nova, a resposta sai por essa ligação."""

    def __init__(self, banco, canal, pasta, relogio=time.time, olhar=2.0):
        self.banco, self.canal, self.relogio, self.olhar = banco, canal, relogio, olhar
        self._fora = {}            # {música: hora em que pode ser entregue de novo}: já está com um ajudante, ou falhou há pouco
        self._falhas, self._visto = {}, 0.0
        self._porteiro = assinatura.Porteiro(assinatura.criar_ou_ler(Path(pasta) / "chave-do-ajudante.txt"))

    def saude(self):
        return {"ligado": self.relogio() - self._visto < ESPERA * 2, "na_fila": len(faltam(self.banco))}

    async def _porta(self, pedido):
        if not self._porteiro.deixa(pedido.method, pedido.path, pedido.headers, await pedido.read()):
            log.warning("recusei em %s quem não tem a chave do ajudante: %s", pedido.path, pedido.remote)
            raise web.HTTPForbidden()
        self._visto = self.relogio()

    def _responder(self, pedido, dados=None):
        corpo, situacao = (json.dumps(dados).encode(), 200) if dados is not None else (b"", 204)
        assinada = assinatura.da_resposta(self._porteiro.chave, pedido.path, pedido.headers[assinatura.VEZ], situacao, corpo)
        return web.Response(status=situacao, body=corpo, content_type="application/json", headers={assinatura.ASSINATURA: assinada})

    def _proxima(self):
        """Primeiro a que está tocando, depois a mais nova."""
        agora, na_tela = self.relogio(), self.canal.musica and int(self.canal.musica["id"])
        prontas = [(m, versos) for m, versos in faltam(self.banco) if self._fora.get(m["id"], 0) <= agora]
        return max(prontas, key=lambda x: (x[0]["id"] == na_tela, x[0]["id"]), default=None)

    async def entregar(self, pedido):
        await self._porta(pedido)
        fim = time.monotonic() + ESPERA
        while time.monotonic() < fim and pedido.transport and not pedido.transport.is_closing():    # quem desistiu não leva a música
            if achou := self._proxima():
                m, versos = achou
                self._fora[m["id"]] = self.relogio() + COM_ELE
                return self._responder(pedido, {"musica": m["id"], "titulo": m["titulo"], "artista": m["artista"], "versos": _versos_do_pedido(m, versos)})
            await asyncio.sleep(self.olhar)
        return self._responder(pedido)

    async def receber(self, pedido):
        await self._porta(pedido)
        try:
            d = await pedido.json()
            id_, traducoes = int(d["musica"]), {str(c).strip().upper(): str(t).strip()[:TAMANHO] for c, t in d.get("traducoes", {}).items()}
        except (AttributeError, KeyError, TypeError, ValueError):
            raise web.HTTPBadRequest() from None
        salvos = self._salvar(id_, traducoes)
        if any(m["id"] == id_ for m, _ in faltam(self.banco)):
            n = self._falhas[id_] = self._falhas.get(id_, 0) + 1
            self._fora[id_] = self.relogio() + TENTAR_DE_NOVO[min(n, len(TENTAR_DE_NOVO)) - 1]
            log.warning("a tradução da música %s não veio inteira (%s). Tento de novo mais tarde", id_, str(d.get("erro") or f"{salvos} versos")[:200])
        else:
            self._falhas.pop(id_, None)
            self._fora.pop(id_, None)
        return self._responder(pedido, {"salvos": salvos})

    def _salvar(self, id_, traducoes):
        codigos = {codigo(id_, v["numero"], v["original"]): v["original"] for v in self.banco.versos(id_) if not v["traducao"]}
        novas, iguais = {}, {}
        for cod, original in codigos.items():       # verso repetido, mesma tradução
            if traducoes.get(cod):
                novas[cod] = iguais.setdefault(original, traducoes[cod])
        salvos = self.banco.salvar_traducoes(novas, "auto")["salvos"] if novas else 0
        if salvos:
            self.canal.atualizar_musica(self.banco.mensagem_musica(id_))
            log.info("tradução: música %s, %d versos", id_, salvos)
        return salvos
