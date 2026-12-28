# Estilo visual do Meddle Groove

Equipamento de áudio de 1970 com tela de osciloscópio: azul-petróleo fundo, letra creme, luz âmbar, alumínio e baquelite.
Origem: HTML "AKOUO-1, Caminho 1: Sistema de Cores", trazido pelo dono em 26/12/2026.

**[Referência]** = veio do HTML. **[Proposta]** = adaptação do Claude para as nossas telas, a validar com o dono vendo a tela pronta.
**[Decidido]** = o dono viu na prévia e escolheu. **A prévia é o modelo:** `previa/index.html` para as telas e `previa/painel.html` para o painel.
Onde ela diferir deste arquivo, vale ela.
**Vistas em aparelho de verdade em 26/12/2026:** telas na TV LG e no celular do dono, em pé e deitado. Aprovadas.

## 1. Princípios
1. **A letra manda.** Todo o resto é moldura e nunca disputa atenção com o verso atual.
2. **Lê-se de longe:** do sofá na TV e com o celular apoiado perto da vitrola.
3. **Retrô no material, moderno na leitura.** Textura e grade são discretas e nunca passam por trás da letra com força.
4. **A cor tem significado.** Âmbar é "achei/agora", turquesa é "ouvindo", vermelho é erro. Não usar como enfeite.

## 2. Cores [Referência]
```css
:root {
  /* Tela */
  --crt-bg: #081C21;       /* fundo principal */
  --crt-bg-mid: #0D2C33;   /* centro do gradiente */
  --crt-grid: #1E4D57;     /* grade e divisórias, nunca texto */
  --text-main: #F0E8D5;    /* nome da faixa e verso atual */
  --text-muted: #8FB1B8;   /* metadados e rótulos */
  --ping-teal: #43B8AC;    /* ouvindo, onda, ping */

  /* Estado e destaque */
  --amber-led: #E89238;    /* música encontrada, ano, LED */
  --terracotta: #C85A32;   /* pico do VU, detalhes grandes */
  --status-ok: #6E9E75;    /* microfone e conexão ok */
  --status-err: #A83B32;   /* fundo ou borda de erro, nunca texto */

  /* Materiais */
  --chassis-blue: #1B3B48; /* moldura da tela, cartões */
  --front-alu: #C2C0B8;    /* painel de alumínio */
  --vu-paper: #E6D3A3;     /* mostrador do VU */
  --bakelite: #1F1E1C;     /* fundo externo, botões, texto sobre claro */

  /* Acrescentadas [Proposta] */
  --text-dim: #959D94;     /* versos que não estão tocando */
  --err-text: #E0776B;     /* texto de erro */
}
```
**Proporção 70 / 20 / 10:** 70% base (azul-petróleo e alumínio), 20% leitura (creme e azul-acinzentado), 10% destaque (âmbar e terracota).

### Contraste medido sobre a tela
Mínimo para texto comum: 4,5. Para texto grande: 3. Cada cor tem dois valores: sobre `--crt-bg` e sobre `--crt-bg-mid`.

| Cor | Contraste | Pode ser texto? |
|---|---|---|
| `--text-main` | 14,4 / 12,1 | sim |
| `--vu-paper` | 11,9 / 10,0 | sim |
| `--text-muted` | 7,6 / 6,4 | sim |
| `--ping-teal`, `--amber-led` | 7,3 / 6,0 | sim |
| `--status-ok` | 5,7 / 4,8 | sim |
| `--err-text` | 5,9 / 4,9 | sim |
| `--terracotta` | 4,1 / 3,5 | só grande |
| `--status-err` | 2,8 / 2,3 | **não**: usar `--err-text` |
| `--crt-grid` | 1,9 / 1,6 | não |

Sobre alumínio e papel do VU, o texto é sempre `--bakelite`.

## 3. Letras (fontes)
| Uso | Fonte |
|---|---|
| Nome da música, artista e estados grandes | **Fredoka** 700 (artista 500), espaçamento 0.03em no título [Decidido 26/12/2026] |
| Rótulos, estados e números das telas (no painel, ver seção 9) | IBM Plex Mono 400 e 600, rótulos em maiúsculas com 0.08 a 0.16em [Referência] |
| **Letra da música, tradução e curiosidades** | **IBM Plex Sans** 400 e 600 [Proposta] |

A fonte Mono ocupa muita largura: verso longo quebraria demais, sobretudo lado a lado. A Plex Sans é da mesma família e mantém o clima.
As fontes ficam **no nosso servidor**, não no Google Fonts: a tela precisa abrir sem internet.

## 4. Karaokê [Proposta]
| Elemento | Estilo |
|---|---|
| Verso atual | `--text-main`, peso 600, maior, com barra âmbar à esquerda |
| Tradução do verso atual | `--vu-paper`, peso 400, uns 70% do tamanho do original |
| Outros versos e traduções | `--text-dim`, peso 400 |
| Verso repetido ou refrão | igual aos outros |
| Parte sem letra | onda turquesa discreta, ou curiosidade |

- O verso atual fica sempre na mesma altura, um pouco acima do meio. A letra é que sobe, em 300 ms, sem pulos.
- Mudar de verso não pode mudar a quebra de linha: aumentar com `transform`, não com `font-size`.
- **Embaixo:** tradução logo sob o verso, colada nele, com espaço maior até o próximo par.
- **Lado a lado:** duas colunas iguais e cada par alinhado pelo topo.
- Sem tempo dos versos: texto parado, original em `--text-main` e tradução em `--vu-paper`, peso 400, com o aviso "NOT SYNCED" [Decidido 26/12/2026]:
  - **TV:** a letra inteira numa tela só, mesmo miúda, em 1 a 4 colunas, com a maior letra que couber. Mínimo de 0.8vw (15px em 1920); abaixo
    disso, divide em páginas. Na prévia, 48 versos com tradução embaixo couberam numa tela; lado a lado, foram duas páginas.
  - **Celular:** rola com o dedo.
- Rascunho do Whisper: etiqueta "DRAFT" em âmbar no topo da letra, só com a letra original, sem tradução nem botão [Decidido 26/12/2026].
- **Lado a lado usa letra menor** [Decidido 26/12/2026]: no celular, uns 20px no verso atual; na TV, 2.75vw.

## 5. Tela do celular [Decidido 26/12/2026]
```
┌──────────────────────────┐
│ ● LISTENING   MIC ACTIVE │  estado
│ [capa] ECHOES            │  capa pequena, música
│        PINK FLOYD · 1971 │  artista, ano em âmbar
│──────────────────────────│
│        verso anterior    │
│ ▌ VERSO ATUAL            │
│ ▌ tradução               │
│        próximo verso     │
│──────────────────────────│
│ [⇅ LYRICS]    [▭ TV]     │  botões de 48px ou mais
└──────────────────────────┘
```
- Verso atual: 26 a 30px (uns 20px lado a lado). Outros: 19 a 21px. Rótulos: 12px ou mais.
- O botão de tradução oferece os dois formatos também no celular [Decidido 26/12/2026].
- **Capa grande com o nome da música** (antes e depois da letra, ou música sem letra): tocar em qualquer lugar mostra as curiosidades, uma por toque. Depois
  da última, ou 15 segundos sem tocar, volta o nome [Decidido 27/12/2026]. Na TV, o clique continua sendo a tela cheia.
- Com a letra passando, tocar na capa abre as curiosidades. Outro toque, ou 15 segundos, e a letra volta. Nas partes sem letra, a capa cresce e elas aparecem embaixo dela. Não há faixa fixa como na TV [Decidido 26/12/2026].
- A moldura do chassi some ou fica bem fina: a largura é da letra.
- **Ouvir de novo** [Decidido 27/12/2026]: só a setinha ↻, de 20px, com área de toque de 48px. Em pé, no canto de baixo à direita; deitado, no rodapé,
  logo depois de MIC ACTIVE, com 16px (solto no meio quebrava o desenho).
  Esquece o que está na tela e pergunta na hora (`POST /ouvir`, sem senha). Não apaga nada. Não existe na TV e some em NO SIGNAL.
- **TV** [Decidido 27/12/2026]: uma telinha, do mesmo tamanho, ao lado do ↻ e antes do ⊘. Fica em todas as fases, menos NO SIGNAL, e não existe na tela da TV. Um toque abre a tela na TV
  (`POST /tv`, sem senha). A resposta aparece ao lado dele, com o ⊘ escondido: ACCEPT ON YOUR TV (âmbar, até alguém responder), e por 5 segundos ON YOUR TV (turquesa), NOT ALLOWED ON TV
  ou TV DID NOT OPEN (âmbar). Não achou a TV: só o desenho fica âmbar por 5 segundos, sem texto (pedido do dono).
- **Modo fone** [Decidido 28/12/2026]: um fonezinho, do mesmo tamanho, entre a TV e o ⊘. Um toque e **só esta tela** passa a mostrar o Spotify do computador
  (`/fone/eventos`); o desenho fica aceso em âmbar, no mesmo lugar, e os outros três somem, porque mexem na sala. Outro toque volta. Vale até fechar a página.
  No rodapé, MIC ACTIVE vira HEADPHONES e ANALOG CAPTURE vira SPOTIFY. Parado: NOTHING PLAYING ON SPOTIFY, ou SPOTIFY NOT FOUND ON YOUR PC.
  Se este celular for o que ouve a sala, o microfone dele fica em pausa enquanto o fone estiver ligado.
  No computador, que usa o desenho da TV, é o único botão, no canto do rodapé. Na TV de verdade ele não existe.
- Em pé, o rodapé fica à esquerda e só com a duração, sem o número da faixa, para os quatro botões caberem [28/12/2026].
- **Não é essa** [Decidido 26/12/2026, feito 27/12/2026]: o sinal ⊘, do mesmo tamanho, ao lado do ↻, só com música na tela. O primeiro toque pergunta
  NOT THIS SONG? em âmbar por 4 segundos (em pé, no lugar do rodapé); o segundo confirma (`POST /nao_e`, sem senha).

### Celular deitado [Decidido 26/12/2026]
- Desenho próprio, não o de pé esticado: capa, música e artista à esquerda; a letra ocupa o resto, até a margem direita. Muda sozinho ao girar.
- A medida sai da altura, que é pouca: num celular comum, a barra do navegador deixa uns 285px.
- Verso atual com uns 34px, tradução com uns 22px. Verso comprido sobe ou diminui até caber inteiro, sempre com folga acima do botão de tradução.
- Tela com menos de 500px de altura é tratada como celular, mesmo mais larga que alta. Senão, abriria a tela da TV.

## 6. Tela da TV [Decidido 26/12/2026]
```
┌───────────────────────────────────────────────┐
│ MEDDLE GROOVE                     SYS: ACTIVE │
│ ┌─────────┐                                   │
│ │  CAPA   │      verso anterior               │
│ └─────────┘   ▌  VERSO ATUAL                  │
│ ECHOES        ▌  tradução                     │
│ PINK FLOYD       próximo verso                │
│ MEDDLE (1971)                                 │
│ curiosidade em até 3 linhas      [TRANSLATION]│
│ ~~~~~~~~~~~~~~~~ onda turquesa ~~~~~~~~~~~~~~ │
└───────────────────────────────────────────────┘
```
- Esquerda, um terço: capa, música, artista, disco e ano. Direita, dois terços: letra e tradução.
- **Curiosidades** [Decidido 26/12/2026]: numa faixa embaixo da capa e da letra, em Plex Sans 1.4vw `--text-muted`, com até 3 linhas. Trocam a cada 40 segundos.
  Texto maior termina em reticências. Na parte sem letra, aparece a seguinte, em letra grande.
- Tamanhos relativos à largura da tela: verso atual 3.2vw, outros 2vw, tradução 2.2vw, rótulos no mínimo 1.1vw.
- Margem de 5% em toda a volta, porque algumas TVs cortam a borda.
- Sem moldura e sem VU meter: vale a seção 11.
- Nada clicável é obrigatório: a TV só mostra.
- **Tela cheia:** clicar no fundo ou apertar OK. O navegador da LG deixa uma faixa clara no topo, fora da nossa página, e isso deve escondê-la.
  O navegador só aceita depois de um clique. **A confirmar na TV:** o dono desligou antes de testar.
- Contra marca na tela: deslocar tudo 1 ou 2px a cada 5 minutos e escurecer quando não houver música.

## 7. Estados
| Estado | Texto | Cor |
|---|---|---|
| Ouvindo, sem música ainda | LISTENING | `--ping-teal`, ponto pulsando em 1,8 s |
| Procurando | SEARCHING | `--ping-teal`, onda em movimento |
| Encontrou | NOW PLAYING e o nome da música | LED `--amber-led` acende |
| Não conhece | UNKNOWN TRACK | `--text-muted`: não é erro, a faixa será aprendida |
| Silêncio | STANDBY | `--text-muted`, tela escurece |
| Microfone ok | MIC ACTIVE | `--status-ok` |
| Sem servidor ou sem rede | NO SIGNAL | texto `--err-text`, borda `--status-err` |

**Sem capa para mostrar** (LISTENING, SEARCHING, UNKNOWN TRACK, STANDBY e NO SIGNAL): um disco de vinil no lugar dela, girando devagar [Decidido 26/12/2026].
Em SEARCHING, um arco turquesa corre pela borda; em STANDBY e NO SIGNAL, o disco para.

**Rótulos em inglês**, como na imagem de referência (decidido pelo dono em 26/12/2026). Estado nunca é só cor: sempre tem palavra junto.
Curiosidades, tradução e painel web continuam em português.

## 8. Peças [Referência]
- **Tela:** gradiente radial de `--crt-bg-mid` no centro para `--crt-bg`, grade de 32px em `rgba(30,77,87,.35)`, borda de 8px em
  `--chassis-blue`, cantos de 10px. Sob a letra, baixar a grade para no máximo .15 [Proposta].
- **Etiqueta:** borda de 1px na cor do texto, cantos de 3px, 10px de altura de letra no original; nas nossas telas, 12px ou mais.
- **Ponto de escuta:** 7px, brilho turquesa, pulsando.
- **Painel de alumínio:** `--front-alu` com riscos verticais finos. Sem uso hoje: nem nas telas, nem no painel web [Decidido 26/12/2026].
- **VU meter:** papel `--vu-paper`, moldura `--bakelite`, faixa final em `--terracotta`.
- **LED:** virou o ponto colorido ao lado do estado. **Botão giratório:** sem uso hoje; se voltar, só como enfeite, nunca como controle no toque.
- **Grão de filme:** 4% de opacidade. Usar imagem PNG pequena repetida, não filtro SVG, que pesa no celular e na TV.

## 9. Painel web [Decidido 26/12/2026]
Modelo: `previa/painel.html`, com dados inventados. Onde ele diferir deste arquivo, vale ele. Dono aprovou no PC; o painel ainda não foi visto num celular de verdade.
Feito para o computador e adaptado ao celular. Não é para a TV. Tudo em português.

### Visual
O mesmo das telas, sem o fundo marrom nem o alumínio da proposta antiga.
- **Fundo** `#050F14` com luz azul-petróleo em dois cantos. **Blocos de destaque** em `--crt-bg-mid`, cantos de 12px. O resto são linhas finas, não cartões.
- **Fredoka** nos títulos e números grandes, sem maiúsculas (só o nome da música tocando agora). **IBM Plex Sans** no texto e nos botões.
  **IBM Plex Mono** só em hora, duração, contagem e código.
- **Âmbar:** botão principal (texto `--bakelite`), item atual do menu e o que espera pelo dono. **Turquesa:** link, chave ligada e barra de progresso.
  **`--err-text`:** só para problema. Serviço que volta sozinho fica em âmbar, não em vermelho.
- Um botão âmbar por tarefa; os outros só têm borda. Alvo de toque de 44px. Estado sempre com palavra, nunca só cor.
- **Computador:** menu na lateral esquerda. **Celular (até 760px):** menu embaixo, com Início, Discos, Letras, Sem nome e Mais (Tradução, Saúde e a entrada
  para alterar). Uma coluna; tabela vira linha com o que importa.

### Regras de uso
- Abre **só para leitura**. "Entrar para alterar" pede a senha e libera os botões. O servidor confere a permissão em cada alteração, não só a tela.
- Salvar mostra **Desfazer** por 10 segundos. Restaurar backup não tem Desfazer: pede confirmação, em `--status-err` com texto creme.
- O que o dono escreve nunca é trocado pelo automático.
- Toda tela tem a versão vazia, que explica o que vai aparecer ali.
- O número no menu conta só o que o dono pode resolver. Fila que anda sozinha não conta.

### Telas
| Tela | O que tem |
|---|---|
| **Início** | tocando agora, na sala ou no fone (com os dois, a sala no cartão e o fone numa linha embaixo), o que espera pelo dono, o que tocou hoje, resumo da saúde |
| **Discos** | busca por disco, banda ou música; embaixo dela, "Álbuns" (capas em grade) ou "Artistas" (lista em ordem alfabética, com quantos álbuns e músicas; quem tem mais de um álbum abre a página dele). O aparelho lembra a escolha |
| **Disco aberto** | faixas por lado: duração, letra, tradução e quanto do som foi guardado |
| **Histórico** | por dia e hora, com quem reconheceu; filtro "Só sem nome" |
| **Música** | letra com tempo e tradução, curiosidades com fonte, anterior e próxima |
| **Letras** | três listas: para aprovar, sem tempo, sem letra |
| **Sem nome** | músicas não reconhecidas e discos para confirmar |
| **Tradução** | gasto e limite do mês, fila, o que falhou, tradução por arquivo |
| **Saúde e backup** | aparelhos, medidas da caixa, serviços com ordem e chave, backups |

**Letras:** revisar o rascunho verso a verso, com os duvidosos em âmbar; trocar a letra colando texto, com ou sem o tempo; adiantar ou atrasar tudo; marcar
cada verso com a música tocando (botão ou barra de espaço); marcar como instrumental. Letra colada com o mesmo número de versos mantém o tempo antigo.

**Sem nome:** ouvir o trecho de 20 segundos, ver as pistas, aceitar o palpite, procurar pelo nome, escrever à mão, enviar foto da capa ou do código de barras, ou
apagar. O trecho some quando a música ganha nome ou quando o dono apaga. Confirmar um disco dá nome às faixas desconhecidas dele.

**Saúde:** cada serviço diz o que acontece enquanto está fora. A Biblioteca é sempre a primeira e não desliga.

### O que o servidor entrega ao painel [Proposta]
Nomes a fechar no passo 4. A música tocando agora vem pelas mesmas mensagens da seção 12.

| Para | Dados |
|---|---|
| **Discos** | id, nome, banda, ano, capa; por faixa: lado, número, nome, duração, situação da letra e da tradução, porcentagem do som ouvida |
| **Situação da letra** | `ok`, `rascunho`, `sem_tempo`, `sem_letra`, `instrumental` |
| **Situação da tradução** | `ok`, `fila`, `incompleta` (falhou duas vezes), `nao_precisa` (em português), `espera_letra` (rascunho) |
| **Versos** | os da seção 12, mais `duvida` (o Whisper entendeu mal) e se o texto ou a tradução foi escrito pelo dono |
| **Histórico** | data e hora, música ou item sem nome, quanto tocou, quem reconheceu (Biblioteca, Shazam, pela letra, pelo dono) |
| **Sem nome** | dia e hora, quanto tocou, música anterior, o que o Whisper entendeu, endereço do trecho de 20 s, palpite com o motivo |
| **Disco para confirmar** | disco sugerido e, por faixa, duração no disco, duração ouvida e se foi reconhecida |
| **Tradução** | gasto e limite do mês, se está ligada, fila em ordem e qual está sendo traduzida |
| **Aparelhos** | celular (ouvindo, bateria), caixa (temperatura e máxima do dia, memória, cartão, desde quando está ligada), PC (ligado, pedidos esperando) |
| **Serviços** | nome, ordem, ligado, estado (`ok`, `pausa`, `falha`) e desde quando |
| **Backups** | data e hora, tamanho, onde está (caixa, PC) |

**O que o painel pede ao servidor:** salvar letra, tempo, tradução ou curiosidade; aprovar rascunho; marcar instrumental; dar nome; confirmar ou recusar disco;
buscar no MusicBrainz; receber foto; apagar trecho; baixar pedido e receber tradução; mudar limite; ligar, desligar, ordenar e testar serviço; fazer e restaurar
backup; desfazer a última alteração. Se dois aparelhos alterarem a mesma letra, o segundo é avisado em vez de apagar o trabalho do primeiro.

**Backup** [Proposta]: todo dia às 04:00, na caixa e no PC. Com o PC desligado, fica na caixa e segue quando ele ligar; após 3 dias só na caixa, o painel avisa.
Antes de restaurar, o servidor guarda um backup do momento. A chave da API não entra no backup.
**Alerta de temperatura e memória:** limites a definir no teste de carga (passo 6). Os 86 °C da prévia são só exemplo.

### O painel ligado (passo 8, 27/12/2026)
O de verdade é `servidor/telas/painel.html`; o que o servidor entrega está em `servidor/painel.py`. A prévia continua como modelo do que falta.
- [x] Dados do servidor e senha de verdade. A senha é criada na primeira vez que alguém entra, no aparelho do servidor.
- [x] Avisar antes de sair com alteração não salva.
- [x] Marcar o tempo com a posição real da música, pelas mensagens da seção 12.
- [x] A mais que na prévia: corrigir nome, banda, disco e ano de uma música, e apagar música, com confirmação e Desfazer.
- [x] Saúde: aparelhos, medidas, cota do Gemini e serviços, relidos a cada 5 segundos. Cada serviço tem uma chave (a Biblioteca diz "Sempre ligada"), e "Testar serviços"
  mostra a resposta de cada um na própria linha por 1 minuto. Desligado pelo dono não conta como aviso. A ordem só muda na configuração.
- [x] Trocar capa: botão no disco e na música. Vale para o disco todo ou só para uma, pelo iTunes ou por foto, com a capa escolhida à vista antes de salvar.
- [x] Backup em Saúde: fazer, baixar e restaurar com confirmação. Sem "Enviar backup": o arquivo vai na pasta `dados/backups` (ver `BACKUP.md`).
- [x] Saúde diz a rotina da madrugada embaixo da cota: o horário, a regra do dia e o que saiu na última noite. Na fila da tradução, "De madrugada, faltam N músicas" (luz boa); a das curiosidades não espera a noite; "Parado, cota baixa" (luz de atenção).
- [x] Palpite pela ordem da playlist em "Sem nome": mesmo desenho do palpite pela letra, com o motivo escrito. No histórico: "Pela playlist".
- [ ] Ainda não aparecem: gasto da API, disco para confirmar e foto em "Sem nome".
- [x] Curiosidades na página da música: texto, link da fonte, "Ver o trecho da página" fechado e Apagar, sem confirmação porque há Desfazer.

### Tradução por arquivo: o pedido pronto [Decidido 26/12/2026]
O botão de baixar (ou copiar) não entrega só as letras. Entrega um **pedido completo para a IA**, em Markdown: como traduzir, como devolver e os versos.
O dono leva o pedido à IA que quiser, recebe de volta um `.md` e envia no painel. O sistema encaixa cada verso sozinho, sem edição à mão.

1. **Baixar pedido (.md)** ou **Copiar pedido.** Nome do arquivo: `pedido-AAAA-MM-DD-NN.md`, em que `NN` é o número do lote no dia.
2. **A IA devolve** `traducao-AAAA-MM-DD-NN.md`, no formato abaixo.
3. **Enviar arquivo.** O que veio certo é salvo na hora, com Desfazer. O que faltou é listado e continua na fila.
   Quem preferir cola o texto; nesse caso, um botão confirma antes de salvar [Proposta].

**O pedido tem, nesta ordem:**
- **Como traduzir:** português falado no Brasil, pelo sentido e não palavra por palavra, com tamanho parecido com o do verso; gírias e palavrões no mesmo
  peso; verso repetido com a mesma tradução; uma tradução por verso, sem juntar, separar, pular ou mudar a ordem.
- **Como responder:** o nome do arquivo, o modelo exato e quantos versos têm de voltar.
- **Os versos,** por música, com título e banda. Numa música traduzida em parte, os versos já prontos vão como `contexto`, só para dar sentido.

**Modelo da resposta da IA:**
```
---
formato: meddle-groove-traducao
versao: 1
lote: 2026-12-26-01
---

## Radio Kitchen
M5V01-7F3A | Tem uma chaleira cantando a duas portas daqui
M5V02-19C4 | E o último ônibus esqueceu esta cidade
```

**Código do verso:** `M` música, `V` verso e, depois do traço, uma marca de 4 letras ou números tirada do verso original. Se a letra for corrigida
depois de baixar o pedido, a marca não bate e o verso é recusado, em vez de receber a tradução errada.

**Ao receber, o servidor:**
- acha as linhas pelo código e ignora o resto, porque a IA às vezes põe comentário, negrito ou bloco de código em volta;
- salva só código conhecido, com marca certa e tradução preenchida;
- lista os versos que faltaram, os recusados e quantas linhas ignorou;
- se nada servir, ou se for enviado o próprio pedido por engano, não salva nada e explica o motivo;
- trata tudo como texto puro, nunca como HTML ou comando;
- não troca tradução que o dono escreveu à mão.

O modelo completo do pedido está na prévia: `previa/painel.html`, função `lote()`. A API do dia a dia deve usar as mesmas regras e os mesmos códigos.

## 10. Limites técnicos
- **A TV do dono é webOS 4.10** (ela mesma respondeu, em 27/12/2026), mais velha do que se pensava: pela tabela da LG, Chromium 53. **Escrever para o 53**: sem `async`, grid ou o que está abaixo.
  Fonte: https://webostv.developer.lge.com/develop/specifications/web-api-and-web-engine
  Até conferir na TV, evitar ou dar alternativa para `inset`,
  `gap` em flex, `clamp()`, `aspect-ratio`, `?.` e `??`. O HTML de referência usa vários deles.
- Animar só `transform` e `opacity`. Respeitar `prefers-reduced-motion`. O Windows do dono pede menos movimento: no PC a página fica parada;
  na prévia, `?anima=1` liga.
- Nada de sombra ou desfoque grande na letra: borra na TV e gasta no celular.

## 11. Conceito da tela "tocando agora" [Referência]
Imagem trazida pelo dono em 26/12/2026: *Echoes*, do Pink Floyd, em tela larga (16:9). **Onde ela difere das seções anteriores, vale a imagem.**
O dono preferiu o resultado da prévia e decidiu mantê-lo, sem nova comparação com a imagem (26/12/2026).

```
 AKOUO-1                                          SYS: ACTIVE

      ┌───────────────┐
      │               │      (● NOW PLAYING)
      │     CAPA      │      ECHOES
      │   moldura     │      PINK FLOYD
      │    creme      │      MEDDLE (1971)
      └───────────────┘

 ~~~~~~~~~~~~~~~~~~~ onda turquesa ~~~~~~~~~~~~~~~~~~~~~~~~~~
        TRACK 06 · 23:31 · ANALOG CAPTURE   ● MIC ACTIVE
```

**A ideia:** muito espaço vazio, a capa como peça principal e poucas informações, todas fáceis de ler. Calmo como um disco tocando.

| Elemento | Como é | Medida aproximada na imagem |
|---|---|---|
| Fundo | quase preto azulado, com brilhos de azul-petróleo no canto superior esquerdo e no inferior direito. **Sem grade e sem moldura de chassi** | tela toda |
| Capa | grande, quadrada, com moldura creme (`--text-main`), cantos arredondados e sombra suave | 32% da largura, a 12,5% da borda, centrada na altura |
| Bloco de texto | alinhado à esquerda, centrado na altura junto com a capa | começa em 50% da largura |
| Etiqueta "NOW PLAYING" | Mono âmbar, ponto âmbar, borda e fundo âmbar translúcidos, brilho leve | logo acima do título |
| Música | maiúsculas, creme, fonte **arredondada** e muito pesada | letra de uns 6,5vw |
| Artista | maiúsculas, creme, mesma família arredondada, peso médio | uns 2,7vw |
| Disco e ano | Mono, âmbar: `MEDDLE (1971)` | uns 1,8vw |
| Cantos do topo | Mono pequena em turquesa apagado: `MEDDLE GROOVE` [Decidido 26/12/2026], no lugar de `AKOUO-1`, e `SYS: ACTIVE` | uns 0,9vw |
| Onda | linha turquesa fina, com brilho, de ponta a ponta, em movimento lento | a 94% da altura |
| Rodapé | Mono pequena, centrada: faixa, duração, origem do som e microfone | a 97% da altura |

**Fonte dos títulos:** Fredoka [Decidido 26/12/2026], escolhida contra Baloo 2 e M PLUS Rounded.

### Quando a letra começa (decidido pelo dono em 26/12/2026)
**A capa encolhe:** capa e dados diminuem à esquerda, e o karaokê ocupa a direita.

```
 AKOUO-1                                          SYS: ACTIVE

  ┌─────────┐          verso anterior
  │  CAPA   │
  └─────────┘       ▌  VERSO ATUAL
  ECHOES            ▌  tradução
  PINK FLOYD
  MEDDLE (1971)        próximo verso

 ~~~~~~~~~~~~~~~~~~~ onda turquesa ~~~~~~~~~~~~~~~~~~~~~~~~~~
```

Detalhes [Proposta]:
- A capa vai de 32% para uns 20% da largura; música, artista e disco descem para baixo dela. A etiqueta "NOW PLAYING" some.
- A mudança leva **1 segundo** na TV e no celular [Decidido 26/12/2026], suave, e começa uns 2 segundos antes do primeiro verso, para a letra já estar no lugar.
- Volta à capa grande em parte sem letra com mais de 15 segundos. Pausas menores não mexem na tela.
- Sem letra nenhuma, ou instrumental: fica na capa grande a música toda.
- O fundo, a onda e os cantos não se mexem. A letra segue a seção 4.

### A conferir quando a tela for montada
- **Celular:** a imagem é de tela larga. [Proposta]: em pé, a capa em cima e o texto embaixo, com a mesma onda no rodapé. Feito assim na prévia.
- **Textos pequenos:** os dos cantos e do rodapé são apagados e difíceis de ler do sofá. Servem de enfeite; aviso importante segue a seção 7.
- **Bordas:** o rodapé fica a 3% da borda, e algumas TVs cortam até 5%.

## 12. O que a tela espera do servidor [Proposta]
Levantado da prévia em 26/12/2026 e **ligado em 27/12/2026**: a tela de verdade é `servidor/telas/index.html`, feita a partir da prévia, que continua
sendo o modelo do visual. Para ver as cenas sem música: `python testes/tela/simula.py`.

### Quem faz o quê
| Servidor | Tela |
|---|---|
| Diz o estado, a música e em que ponto ela está | Avança sozinha entre um aviso e outro e escolhe o verso |
| Entrega letra, tradução e curiosidades prontas | Quebra linhas, escolhe tamanhos e colunas |
| Informa o fim de cada verso | Decide quando a capa encolhe ou cresce |
| Avisa todas as telas ao mesmo tempo | Lembra o formato da tradução em cada aparelho |

O servidor nunca manda tamanho, cor, quebra de linha nem HTML. Texto é sempre texto puro, em UTF-8.

### Mensagens
Três tipos, do servidor para a tela. Ao abrir ou reconectar, a tela recebe os três, para não ficar vazia no meio de uma música.
Tempos sempre em segundos, com decimais.

**1. `estado`**: quando muda.
```json
{ "tipo": "estado", "estado": "tocando", "microfone": true, "musica_id": "a1b2" }
```
| `estado` | O que aparece |
|---|---|
| `ouvindo` | LISTENING |
| `procurando` | SEARCHING |
| `tocando` | NOW PLAYING, letra e curiosidades; exige `musica_id` |
| `desconhecida` | UNKNOWN TRACK |
| `espera` | STANDBY |

`NO SIGNAL` não vem do servidor: a própria tela mostra quando perde a ligação. `microfone: false` tira o "MIC ACTIVE" do rodapé.

**2. `musica`**: ao reconhecer, e de novo inteira se algo mudar (tradução pronta, letra corrigida).
```json
{
  "tipo": "musica",
  "id": "a1b2",
  "titulo": "Tideline",
  "artista": "The Slow Lanterns",
  "disco": "Salt & Static",
  "ano": 1974,
  "faixa": 3,
  "duracao": 98.0,
  "capa": "/capas/a1b2.jpg",
  "letra": {
    "situacao": "sincronizada",
    "versos": [
      { "id": "V01", "inicio": 20.0, "fim": 24.0, "original": "The harbor lights are humming low", "traducao": "As luzes do porto zumbem baixinho" },
      { "id": "V02", "inicio": 24.0, "fim": 28.0, "original": "I left my name beneath the snow", "traducao": null }
    ]
  },
  "curiosidades": [
    { "texto": "A banda gravou este disco num farol desativado.", "fonte": "Wikipedia", "link": "https://exemplo.org/pagina" }
  ]
}
```
| Campo | Obrigatório | Se faltar (`null` ou lista vazia) |
|---|---|---|
| `id`, `titulo`, `artista` | sim | não mandar `tocando` |
| `disco`, `ano`, `faixa`, `duracao` | não | a tela esconde só aquele pedaço |
| `capa` | não | disco de vinil no lugar |
| `letra` | não | capa grande a música toda |
| `traducao` | não | mostra só o original; em português, vem `null` em todos os versos |
| `curiosidades` | não | a faixa some, e a parte sem letra mostra só a capa grande e os dados |

- **`capa`:** quadrada, uns 1000px, servida pelo nosso servidor, para abrir sem internet.
- **`curiosidades`:** as mais interessantes primeiro, em português, cada uma com fonte conferida. Até uns 240 caracteres para caber nas 3 linhas da
  TV; o que passar é cortado com reticências. Três ou mais evitam repetição.
- **Versos:** em ordem de tempo, sem linhas vazias. A linha vazia do arquivo da LRCLIB serve para achar o `fim` do verso anterior.

| `letra.situacao` | Exige `inicio` e `fim` | O que aparece |
|---|---|---|
| `sincronizada` | sim | karaokê |
| `sem_tempo` | não, vêm `null` | texto parado, NOT SYNCED |
| `rascunho` | sim | karaokê com DRAFT; `traducao` sempre `null` |

**`fim` é importante:** é por ele que a tela percebe um solo (mais de 15 s até o próximo verso), cresce a capa e mostra a curiosidade. A LRCLIB só dá
o início dos versos. O servidor usa a linha vazia seguinte ou, sem ela, o início do próximo verso. Se o próximo demorar muito e não houver linha
vazia, o servidor estima o fim pelo ritmo da própria letra.

**3. `posicao`**: a cada escuta que confirma o ponto da música, e ao pular a agulha.
```json
{ "tipo": "posicao", "musica_id": "a1b2", "posicao": 47.32, "medida_em": 1798325820.10, "enviada_em": 1798325820.45, "velocidade": 1.004, "ajuste": 0.0 }
```
- `posicao` é o ponto da música no instante `medida_em`. `velocidade` 1.0 é o normal; a vitrola pode variar.
- `medida_em` e `enviada_em` são do relógio **do servidor**. A tela só usa a diferença entre os dois, porque o relógio da TV pode estar errado:
  `agora = posicao + (enviada_em - medida_em + tempo desde que chegou) x velocidade + ajuste`.
- O atraso entre ouvir e reconhecer já sai descontado em `medida_em`.
- `ajuste` é o acerto manual de adiantar (positivo) ou atrasar (negativo) a letra.
- Um salto grande só deve ser enviado depois de confirmado por outra escuta (ver o teste 1 no `PROJETO.md`).

### Ligação
- **Decidido no passo 4:** a página abre um canal de avisos do servidor (Server-Sent Events, `EventSource`). É só de ida, reconecta sozinho e funciona no
  Chromium 68. O endereço é `/eventos`.
- O servidor manda um sinal de vida a cada 5 s: a mensagem `{ "tipo": "vivo" }`. Sem nada por 15 s, a tela mostra NO SIGNAL e continua tentando. Tempos a testar.
- Página, fontes, capas e dados saem do **mesmo endereço e porta**, sem depender de nada da internet.
- Mensagem com `musica_id` diferente da música na tela é ignorada até chegar a `musica` dela.

### Como a tela trata o que falta (27/12/2026)
- Sem capa: o disco de vinil fica no lugar dela, também em miniatura. A capa entra quando chegar.
- Sem disco, ano, faixa ou duração: some só aquele pedaço. Nome comprido de disco é cortado, o ano nunca.
- Nenhum verso com tradução: some o botão. Só alguns com: os outros aparecem sozinhos, sem buraco.
- Sem curiosidades: some a faixa, o solo mostra a capa grande e tocar na capa não faz nada.
- NOT SYNCED: a capa encolhe 6 s depois de a música aparecer. Na TV, as páginas seguem a duração; sem ela, trocam a cada 30 s.
- Correção de até 1 s para trás só segura o verso, para ele não ir e voltar.
- 15 s sem notícia: NO SIGNAL, e a página refaz a ligação. Também refaz ao voltar para a frente.
- Ao religar, a página confere se há versão nova no servidor (`ETag`) e, se houver, se carrega de novo. O app fica aberto por dias.
- O modo escuro do Android mudava as cores (a moldura creme ficava cinza). A página avisa que já é escura, e o app desliga esse efeito.
- Pendente: mostrar a `fonte` na faixa da TV, se o dono quiser. Letras fora do alfabeto latino usam a fonte do aparelho; russo conferido no PC.
