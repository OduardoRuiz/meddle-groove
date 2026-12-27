"""Tradução por arquivo (STYLE.md, seção 9): o pedido que vai para a IA e a leitura do que ela devolve.
Só letra confirmada e em outra língua é traduzida. Cada verso volta pelo seu código.

Dois caminhos: o arquivo .md, pelo painel, e a fila automática, que o ajudante do PC esvazia (servidor/fila.py e servidor/ajudante.py)."""
import re

from .versos import codigo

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


def versos_do_pedido(m, versos):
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

""" + "\n".join(versos_do_pedido(m, versos) for m, versos in musicas)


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
