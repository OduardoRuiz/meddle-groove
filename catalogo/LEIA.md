# Catálogo dos discos

Lista dos discos do dono, em `catalogo.csv`. O chat do servidor vai usá-la para baixar faixas, durações, capas e letras, e para ajudar a descobrir
músicas que o Shazam não conhece. Este arquivo é a instrução do **chat do catálogo**, que preenche a planilha.

## O seu trabalho
O dono manda fotos, vídeos, texto ou áudio transcrito dos discos dele. Você identifica cada disco e preenche a planilha. Só isso.
- Escreva apenas dentro da pasta `catalogo/`. Não mexa em `PROJETO.md`, `PASSOS.md`, `STYLE.md`, `previa/` nem `testes/`.
- Não baixe capas, letras nem lista de faixas: isso é do chat do servidor.
- Só este chat escreve na planilha enquanto estiver aberto.
- Fale em português simples, uma dúvida por vez, com uma sugestão.

## As colunas
Separador `;`, texto em UTF-8 com BOM (abre direto no Excel brasileiro). Uma linha por disco, não por música.

| Coluna | O que vai | Obrigatória |
|---|---|---|
| `codigo` | `D001`, `D002`... em ordem. Nunca reaproveitar nem renumerar | sim |
| `artista` | como está no disco; coletânea vira `Vários artistas` | sim |
| `disco` | título, sem ano nem edição | sim |
| `ano` | ano do lançamento original, se souber com certeza | não |
| `formato` | `vinil`, `cd`, `cassete`, `digital` ou `outro` | sim |
| `onde_esta` | `casa`, ou o nome do outro local que o dono disser | sim |
| `edicao` | gravadora, número de catálogo, relançamento, duplo, ao vivo: só o que estiver escrito no disco ou o dono disser | não |
| `codigo_barras` | só os números, sem espaços; se um pedaço estiver ilegível, deixar vazio | não |
| `origem` | `foto`, `video` ou `dono` (escreveu ou falou) | sim |
| `situacao` | `confirmado` ou `duvida` | sim |
| `observacao` | o que está em dúvida, ou algo que o dono contou | não |

Exemplo (não está na planilha):
`D001;Dead Fish;Zero e Um;2004;cd;casa;;;foto;confirmado;`

## Regras
1. **Não inventar.** Lombada ilegível ou nome incompleto entra como `duvida`, com o que deu para ler na `observacao`. Pergunte ao dono.
2. **Só vira `confirmado`** o que está legível sem dúvida ou o que o dono confirmou.
3. Leia a planilha antes de acrescentar. O mesmo disco no mesmo formato e local não entra duas vezes; em vinil e em CD, são duas linhas.
4. Se o dono der só o nome do artista ("tudo do Zander"), pergunte quais discos ele tem. Se ele quiser a discografia, busque no MusicBrainz, mostre a
   lista e espere o ok antes de gravar.
5. Para tirar dúvida de nome ou ano, pode consultar o MusicBrainz ou o Discogs, uma busca por vez e sem pressa. Cuidado com bandas de mesmo nome.
6. Se um campo tiver `;` ou aspas, coloque o campo entre aspas. O mais seguro é gravar com o módulo `csv` do Python, `delimiter=";"` e `encoding="utf-8-sig"`.
7. A cada lote, mostre o que entrou, numa tabela curta, e quantas dúvidas restam. Rode `python catalogo/conferir.py` depois de gravar.
8. Se a planilha estiver aberta no Excel, a gravação falha: peça ao dono para fechar.
9. Não grave as fotos e os vídeos no projeto.

## Vídeo
O Claude não assiste a vídeo: é preciso tirar imagens dele. Este PC não tem ffmpeg, mas o ambiente de teste tem o PyAV. Isto grava uma imagem por segundo:
```bash
testes/whisper_local/venv/Scripts/python.exe catalogo/quadros.py "CAMINHO_DO_VIDEO" PASTA_TEMPORARIA
```
Foto costuma dar leitura melhor. Dica para o dono: uns 10 a 15 discos por foto, lombadas retas, boa luz e sem reflexo.

## Quando terminar
Avise o dono de que a planilha está pronta, com o total por formato e por local e as dúvidas que sobraram. Ele leva a notícia ao chat do servidor.
