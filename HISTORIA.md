# A história do Meddle Groove

Tudo começou com uma vontade simples: pôr um disco para tocar e ver, numa tela da sala, a letra acompanhando a música. Sem abrir aplicativo, sem digitar
nome, sem depender de onde o som vem. Vitrola, CD ou caixa Bluetooth, tanto faz: o aparelho escuta e se vira.

O primeiro commit é de 26 de dezembro de 2026, às 22:08. Na noite do dia seguinte, o servidor já morava numa TV Box antiga e tinha uma biblioteca com mais
de 80 músicas. Esta é a história do que aconteceu no meio, com os tropeços incluídos.

## 1. A ideia

O sonho original era um ESP32 com tela, fazendo tudo sozinho. Antes de comprar qualquer coisa, veio a pergunta certa: o que já existe em casa? Um Redmi
Note 8 para ouvir, uma TV Box para pensar e uma TV LG para mostrar.

As primeiras decisões seguraram o projeto até o fim:

- **A letra é o principal.** Capa, artista, tradução e curiosidades vêm em volta dela.
- **Quem ouve e quem mostra são separados.** O celular ouve, o servidor pensa, e todas as telas mostram o mesmo verso.
- **O aparelho aprende.** O que toca uma vez é reconhecido depois, sem internet.
- **O que o dono escreve, a máquina não troca.**
- **Na dúvida, não inventa.** É melhor dizer "não conheço essa" do que mostrar o nome errado.

## 2. Provar antes de construir

Nada do servidor foi escrito antes de três perguntas terem resposta.

**Dá para reconhecer música por conta própria?** O escolhido foi o Olaf, um programa livre de impressão digital de som. Com ruído, eco e velocidade fora do
normal, ele acertou de 92 a 98% com 10 segundos de som, sem dar nenhum nome errado. A primeira prova real foi "Bug", do Fontaines D.C., tocada no notebook e
gravada no Redmi com o ventilador ligado em cima: 33 pedaços reconhecidos em 33.

**O Shazam aguenta?** No primeiro teste, bloqueou. O culpado era a biblioteca usada, que repetia a pergunta até 20 vezes quando era recusada. Com uma
pergunta a cada 30 segundos e sem repetição, foram 16 acertos em 20 e nenhum bloqueio.

**E o que o Shazam não conhece?** A saída foi transcrever o canto com o Whisper e procurar a letra na internet. Achou 11 de 20. Pouco para ser o caminho
principal, bom para ser a reserva. Um susto ajudou: a busca errou uma música dizendo ter certeza "alta". Daí nasceu a regra de só aceitar o nome quando a
letra bate com o que foi cantado.

### A TV Box de 32 bits
A caixa é modesta: processador ARM de 32 bits, 1 GB de memória e um cartão como disco. O Olaf não tinha versão para ela e precisou de três consertos para
funcionar em 32 bits.

Funcionou, mas devagar: uns 20 segundos por consulta numa biblioteca de 290 horas. O Linux lia 128 KB do cartão para usar 4. Com essa leitura desligada e uma
busca mais enxuta, caiu para **3,3 a 4,8 segundos**. Foi aí que a TV Box ganhou o emprego.

## 3. A primeira noite

Em menos de duas horas, o projeto saiu da base do servidor para uma biblioteca que aprendia sozinha.

"Mimesis" foi a primeira reconhecida ao vivo pelo microfone do notebook, com os versos acendendo na hora certa. Depois, com a internet desligada, "Tongue"
apareceu só pela biblioteca. Mas levou 43 segundos: ela não reconheceu a introdução e esperava meio minuto para tentar de novo. Passou a insistir a cada
5 segundos.

Também foi a noite dos fantasmas:

- **A música que não ia embora.** "Demolition" ficou 25 minutos na tela depois de acabar, segurada por barulhinhos da sala.
- **A música partida em dois.** "Cabeçalho", da Fullheart, tem uma parada de 1,5 segundo no meio, e o sistema achou que eram duas.
- **O Whisper criativo.** Quando não entendia o canto, inventava frases como "Thank you". Frases curtas demais deixaram de valer.

## 4. O celular vira ouvido

O app do Redmi tem 25 KB. Ele abre, começa a ouvir e continua ouvindo com a tela apagada. Se o Wi-Fi engasga, guarda os últimos segundos e manda de novo,
sem a música sumir da tela.

O maior adversário foi o **ventilador**. Ele fazia tanto barulho quanto a parte calma de uma música, então nenhum corte fixo de volume servia. A solução foi
o servidor medir o momento mais quieto dos últimos 10 minutos e se ajustar à sala.

O modo escuro do Android também resolveu pintar a tela por conta própria. Foi desligado.

## 5. As telas

O visual veio dos equipamentos de áudio dos anos 70. A prévia foi aprovada na TV e no celular, em pé e deitado, antes de receber dados de verdade.

- **No celular:** a capa e a letra. As curiosidades aparecem nas partes sem canto ou com um toque.
- **Na TV:** tudo junto, para ler do sofá.

A TV não abriu a página na primeira tentativa: era o firewall do Windows bloqueando a rede. E o navegador dela é antigo, então a página inteira precisou ser
escrita só com o que ele entende.

## 6. A novela de "Cabeçalho"

Se o projeto tem uma protagonista, é ela. Uma música que o Shazam não conhecia e que não tinha letra publicada na fonte usada. Passou por tudo:

1. Foi guardada sem nome, em dois pedaços.
2. Ganhou nome pelo painel, mas foi aprendida tão baixinho, no volume do ventilador, que não era reconhecida quase nunca.
3. Pior: como constava como aprendida, o sistema não tentava aprender de novo.
4. Nasceu o botão **"Começou agora"**: o dono aperta junto com o play, e o som bom entra no lugar do ruim.
5. O dono marcou os 17 versos à mão, no tempo da música.
6. O tempo não batia com o do player, e o Claude "corrigiu" o que estava certo. Foi desfeito: o que vale é a letra bater com o som.

Às 13:35 do dia 27, ela apareceu sozinha, no segundo 4,5, com a letra certa. Essa novela rendeu mais uma regra: registro fraco passou a ser trocado sozinho
quando a música toca de novo com som melhor.

## 7. Tradução e curiosidades, sem pagar API

O plano era usar uma API paga. O dono decidiu que não. O PC da casa já tinha acesso ao Gemini, mas o programa dele não roda na TV Box.

A saída foi inverter a ligação: **a caixa pede e o PC responde**. O PC se liga a ela, traduz e devolve tudo assinado com uma chave que nunca viaja pela rede.
Com o PC desligado, a música espera na fila.

As curiosidades deram mais trabalho, porque inteligência artificial inventa. Então cada uma precisa trazer a página de onde saiu e o trecho que a prova.
O programa abre a página, confere se o trecho está lá e ainda faz uma segunda conferência. Uma nota 92 que era de outro disco foi pega assim.

Dois ajustes vieram do uso:
- O "(Remaster)" no nome das músicas impedia a busca. O Oasis ficou sem nenhuma curiosidade até isso ser tirado.
- As curiosidades chegaram a esperar a madrugada, para poupar a cota. O dono sentiu falta delas e liberou: hoje saem logo depois da tradução, uma música por
  vez.

## 8. Ensinar 227 discos

A coleção virou uma planilha com 227 discos, feita a partir de fotos, vídeos e texto. Dela nasceu uma playlist de 2.403 músicas, umas 130 horas, com os menos
famosos primeiro, para tocar perto do celular e a biblioteca aprender.

A primeira versão dividia tudo em 21 playlists. O dono quis uma só, e as 21 foram embora. No fim dela entrou o resto da discografia dos Beatles.

A ordem da playlist ainda virou pista: se o sistema conhece a música de antes e a de depois, e a duração bate, ele deduz o nome da que ficou no meio.
Foi assim que "22 Verões", da Fullheart, ganhou nome, e que o pedaço que faltava de "180 Km" foi reconhecido.

## 9. A mudança para a TV Box

No teste de carga máxima, a caixa **não passou**: chegou a 85 °C em menos de três minutos. A decisão foi instalar mesmo assim, usando só metade do
processador. No trabalho de verdade, ficou em 78 °C, com pico de 80.

O reconhecedor do Shazam também não tinha a versão usual para 32 bits. Uma versão mais antiga resolveu, sem precisar compilar nada.

O PC passou de servidor a ajudante: traduz, procura curiosidades e guarda cópia dos backups. Na estreia, a caixa reconheceu as músicas que tocavam na sala. Meia
hora depois, "One for the Road" voltou a tocar e foi reconhecida pela própria biblioteca da caixa, sem o Shazam.

## 10. A prova do vinil

Faltava o motivo de tudo: a vitrola. Era também o maior medo do projeto, porque um toca-discos fora da velocidade poderia confundir o reconhecedor.

O disco foi "AM", do Arctic Monkeys. Sete faixas foram reconhecidas, e com o toca-discos aprontando de verdade: "Arabella" e "Mad Sounds" giraram quase
7% mais rápido que o normal, mais que o dobro do que os testes tinham imaginado. A caixa mediu a diferença e acertou o passo da letra por ela.

No fim de "Do I Wanna Know?", o Shazam jurou que era outra música. O dono tocou em "Não é essa", e o nome certo voltou.
Na mesma noite, o botão TV abriu a tela na televisão da sala pela primeira vez.

## 11. O que ele faz

**Reconhecer**
- Ouve sozinho, sem apertar nada, e descansa quando a sala está em silêncio.
- Procura na biblioteca própria, depois no Shazam e, por último, pela letra cantada.
- Aprende tudo o que toca e troca sozinho os registros fracos.
- Descobre nomes pela ordem da playlist e pelo **cadastro de discos**: faixas vizinhas, durações, código de barras ou foto da capa.
- Funciona sem internet para o que já aprendeu.

**Mostrar**
- Letra em karaokê, verso a verso, no mesmo ponto em todas as telas.
- Tradução embaixo do verso ou ao lado.
- Capa, artista, disco, ano e curiosidades com fonte.
- **Rascunho da letra**, transcrito do canto e marcado como rascunho, quando ela não existe em lugar nenhum.
- **Botão TV:** um toque no celular abre a tela na TV da sala.

**Corrigir**
- "Ouvir de novo" e "Não é essa" na tela do celular.
- Painel com discos, histórico, letras, traduções e músicas sem nome, com um trecho de 20 segundos para ouvir.
- Marcar ou ajustar o tempo dos versos, trocar a capa, apagar e desfazer.

**Cuidar**
- Tela de Saúde com temperatura, memória, cota do Gemini e o estado de cada serviço, que pode ser ligado, desligado ou testado.
- Backup automático todo dia, com cópia em outro aparelho e restauração em qualquer máquina.
- Instalação com um comando, e volta sozinho se a energia cair.
- Senha para alterar, leitura livre, e tudo só dentro da rede de casa.
- Um cartão no painel da casa com a música de agora.

## 12. Os percalços, em resumo

| O que deu errado | O que resolveu |
|---|---|
| Shazam bloqueando | Uma pergunta a cada 30 segundos, sem repetição |
| Reconhecedor sem versão de 32 bits | Três consertos no código |
| 20 segundos por consulta na caixa | Leitura do cartão ajustada e busca mais enxuta |
| Música parada na tela por 25 minutos | Barulho solto deixou de contar como música |
| Ventilador confundido com música | O corte de volume se ajusta à sala |
| Música aprendida com som ruim | "Começou agora" e troca automática |
| Gemini errando com certeza "alta" | Só vale com a letra conferida ou a fonte aberta |
| Vinil até 6,8% mais rápido | O reconhecedor aguenta, e a letra segue a velocidade medida |
| Caixa a 85 °C | Metade do processador |
| Letra que não existe na LRCLIB | Rascunho pelo canto, ou letra colada no painel |

## 13. Como foi feito

O dono decidiu, tocou os discos, testou e disse o que incomodava. O Claude construiu. O Gemini traduziu, pesquisou e deu segunda opinião. Quase toda melhoria boa
nasceu de alguém ouvindo música de verdade e estranhando alguma coisa.

Entre as ferramentas livres que tornaram isso possível estão o Olaf, de Joren Six, a LRCLIB, o ShazamIO e o Whisper.

## 14. O fim, e o próximo sonho

O Meddle Groove ficou pronto do jeito que foi imaginado: a agulha desce, a capa aparece, e a letra acompanha.

O ESP32 do começo continua na gaveta, sem pressa. Quando sair de lá, já vai encontrar o caminho pronto, porque o servidor não liga para quem está ouvindo.
Basta mandar o som.
