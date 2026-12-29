# Meddle Groove

Um aparelho para a sala que escuta a música tocando no ambiente (vitrola, CD, caixa Bluetooth) e mostra capa, artista e a letra no tempo certo,
verso a verso, com tradução.

> **Em construção.** O servidor, o app do celular, a tela e o painel já funcionam, com o servidor numa TV Box, música de vinil e a tela aberta na TV LG por um botão. Falta a prova de uso longo.

## A ideia
1. Um microfone ouve uns 10 segundos.
2. O servidor procura numa **biblioteca própria**, que funciona sem internet e aprende com o uso.
3. Se não achar, pergunta ao **Shazam** e, por último, **transcreve o canto** e procura pela letra.
4. As telas da casa mostram a mesma música, no mesmo verso.

Roda numa TV Box antiga reaproveitada: processador ARM de 32 bits, 1 GB de memória e um cartão como disco.

## O que os testes mostraram
| Teste | Resultado |
|---|---|
| Biblioteca própria (Olaf), simulação com 10 s de som, ruído e velocidade fora | 92 a 98% com cadastro pelo microfone, nenhuma resposta errada |
| Biblioteca com 290 horas artificiais na TV Box | 3,3 a 4,8 s por consulta; 86% na simulação mais difícil |
| Shazam, 20 músicas com eco e ruído | 16 reconhecidas, nenhuma errada |
| Transcrição do canto (Whisper) com busca | 11 de 20: serve de reserva |

São amostras pequenas. Com um vinil de verdade, 7 faixas seguidas foram reconhecidas, com o disco girando até 6,8% mais rápido que o normal. Para chegar à velocidade da TV Box foi preciso adaptar o Olaf a 32 bits e à
leitura lenta do cartão: ver `testes/olaf_caixa`.

## Rodar o que já existe
Por enquanto o servidor ouve pelo microfone do computador ou do celular, reconhece pelo Shazam, busca a capa e a letra ([LRCLIB](https://lrclib.net)) e
acende o verso certo na tela do celular. O que toca é aprendido e, na segunda vez, reconhecido sem internet.
Precisa de Python 3.12 ou mais novo. O áudio nunca sai do computador: para o Shazam vai só uma impressão dele.
Normalmente ele fica só na memória; a exceção é a música que ninguém reconhece, logo abaixo.

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requisitos.txt      # no Linux: .venv/bin/python
.venv/Scripts/python -m servidor                           # abra http://127.0.0.1:8770
.venv/Scripts/python -m unittest discover -s testes/servidor -t .
```

**Painel**, em `http://127.0.0.1:8770/painel`: mostra o que tocou e deixa corrigir nomes, letras e o tempo dos versos, dar nome ao que ninguém reconheceu,
traduzir e apagar. Ver é livre; para alterar, ele pede uma senha, criada na primeira vez. Toda alteração pode ser desfeita na hora.
`python -m servidor.ajudante` traduz sozinho as letras em outra língua e procura curiosidades, com o Gemini (pelo `agy`). Cada curiosidade tem a
fonte: o programa abre a página e só aceita se o trecho que a prova estiver lá. Roda no computador que tem o `agy`, que pode ser
outro: ele se liga ao servidor, espera música nova e devolve a tradução. Ver `[ajudante]` em `configuracao.exemplo.toml`.

**Modo fone:** o botão do fone, na tela, troca só aquele aparelho para a letra do que o Spotify toca no computador, sem mexer na TV nem no microfone.
O ajudante pergunta ao Windows o que está tocando, sem senha nem conta do Spotify. Precisa do Windows e do app do Spotify.

**Capas:** vêm do iTunes. A que ele não tem, o ajudante procura no Spotify, se o PC tiver o acesso criado por `utilidades/playlists.py entrar`.

A biblioteca que aprende precisa do programa `meddle_olaf`, compilado por `servidor/olaf/compilar.sh`. Sem ele, o reconhecimento pelo Shazam continua, mas nada é aprendido
nem guardado.

**Música que ninguém reconhece:** se tocar por mais de 1 minuto e não for claramente conversa, o som é guardado em disco enquanto o servidor tenta descobrir
o nome. O Whisper transcreve trechos, o Gemini (pelo `agy`) procura a letra na internet, e o nome só é aceito se a letra bater. Para o Google vai
só o texto. No fim o som é apagado; sem nome, sobra um trecho de 20 segundos para ouvir. O Whisper e o `agy` são opcionais: ver `[letra]` em
`configuracao.exemplo.toml`.

## Pastas
| Pasta | O que tem |
|---|---|
| `servidor/` | o servidor, em Python: banco, avisos às telas e formato dos reconhecedores |
| `app/` | o app do celular (Android 8 ou mais novo): ouve, manda o som ao servidor e mostra a tela dele. Montado por `app/montar.sh`, sem Gradle |
| `previa/` | desenho das telas (`index.html`) e do painel (`painel.html`), com músicas inventadas. Abra no navegador |
| `testes/` | os testes de viabilidade e, em `testes/servidor`, os testes do servidor. `testes/tela/simula.py` mostra as telas sem música tocando |
| `catalogo/` | ferramentas para catalogar os discos |
| `utilidades/` | `playlists.py` monta, no Spotify, uma playlist com os discos do catálogo, para tocar perto do microfone e a biblioteca aprender. `ligar.py` mantém o servidor e o ajudante ligados no PC. `copiar_backups.py` guarda no PC os backups da TV Box. `caixa.sh` instala ou atualiza o servidor numa TV Box com Debian |
| `STYLE.md` | guia visual e o formato das mensagens entre servidor e telas |
| `BACKUP.md` | o que o backup automático guarda, como levar as cópias para outro lugar e como restaurar |
| `REINSTALAR.md` | o passo a passo para quando a caixa, o PC ou o celular quebrar |

## Créditos e licença
Reconhecimento de som com o [Olaf](https://github.com/JorenSix/Olaf), de Joren Six (AGPL-3.0). Fontes Fredoka e IBM Plex, com licença em
`previa/fontes`. Este projeto usa a licença [AGPL-3.0](LICENSE).

Nenhuma música, letra ou capa faz parte do repositório.
