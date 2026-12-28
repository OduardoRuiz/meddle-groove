# Reinstalar o Meddle Groove

Guia curto para quando a caixa, o PC ou o celular quebrar. Troque `IP-DA-CAIXA` pelo endereço dela na rede de casa.
Os comandos são para o Git Bash, dentro da pasta do projeto no PC.

## O que guardar fora daqui
Sem estes arquivos não há o que recuperar. Eles ficam no PC; leve cópias para outro lugar (ver `BACKUP.md`).

| O quê | Onde | Para que serve |
|---|---|---|
| o `auto` ou `manual` mais novo | `dados/backups-da-caixa/` | nomes, letras, traduções, capas, histórico |
| o `sons` mais novo | `dados/backups-da-caixa/` | o som que ele aprendeu |
| o `documentos` mais novo | `dados/backups-do-pc/` | decisões, configuração, catálogo, ordem da playlist e a chave do app |

Fora das cópias, porque se refaz: a senha do painel, a permissão da TV, o acesso ao Spotify, os programas de `ferramentas/` e o Whisper.

## 1. A caixa quebrou
Precisa de uma caixa ARM de 32 bits com Debian 13 (ou Armbian dele), 1 GB de memória, relógio no fuso certo e a chave SSH do PC aceita pelo `root`.
**Desligue a antiga**, se ela ainda ligar: nunca duas aprendendo ao mesmo tempo.

1. No PC, confira se existe `ferramentas/meddle_olaf_arm`. Se não, veja "O PC quebrou", passo 4.
2. Instale o programa. No fim ele diz "Falta levar os dados":
   ```bash
   bash utilidades/caixa.sh IP-DA-CAIXA
   ```
3. Leve as duas cópias, **sem mudar os nomes**:
   ```bash
   ssh root@IP-DA-CAIXA 'mkdir -p /opt/meddle-groove/dados/backups'
   scp dados/backups-da-caixa/DATA-manual.zip dados/backups-da-caixa/DATA-sons.zip root@IP-DA-CAIXA:/opt/meddle-groove/dados/backups/
   ```
4. A senha do painel só pode ser criada no próprio aparelho, e a caixa não tem tela. Por isso, ligue primeiro só para ela mesma:
   ```bash
   ssh root@IP-DA-CAIXA 'cd /opt/meddle-groove && chown -R meddle:meddle dados && sed -i "s/^endereco = .*/endereco = \"127.0.0.1\"/" configuracao.toml && systemctl enable --now meddle-groove'
   ssh -L 8770:127.0.0.1:8770 root@IP-DA-CAIXA
   ```
   Deixe essa janela aberta. Se disser que a porta 8770 está ocupada, há um servidor ligado no PC: desligue-o antes.
5. No PC, abra `http://127.0.0.1:8770/painel`, crie a senha, vá em **Saúde** e aperte **Restaurar** no `manual` (ou `auto`).
   Os sons voltam junto. **Faça isso antes de tocar música.**
6. Feche a janela do passo 4 e devolva a caixa à rede de casa:
   ```bash
   ssh root@IP-DA-CAIXA 'cd /opt/meddle-groove && sed -i "s/^endereco = .*/endereco = \"IP-DA-CAIXA\"/" configuracao.toml && systemctl restart meddle-groove'
   ```
   A configuração antiga da caixa está em `documentos/configuracao.toml`, dentro do `manual`. Copie de lá o `[celular] volume_minimo`.
7. Leve a ordem da playlist e traga a chave do ajudante, que é nova:
   ```bash
   scp dados/playlist.json root@IP-DA-CAIXA:/opt/meddle-groove/dados/
   scp root@IP-DA-CAIXA:/opt/meddle-groove/dados/chave-do-ajudante.txt dados/
   ssh root@IP-DA-CAIXA 'chown meddle:meddle /opt/meddle-groove/dados/playlist.json && systemctl restart meddle-groove'
   ```
8. **Se o endereço mudou:** no PC, `[ajudante] servidor` no `configuracao.toml`; no celular, o botão "Servidor" do aviso do app; nos favoritos, o painel.
9. Reinicie o PC, para o ajudante ligar com a chave nova. Na TV, aperte o botão "TV" e aceite a permissão.

## 2. O PC quebrou
A caixa continua ouvindo e reconhecendo. Param as traduções, as curiosidades, a busca pela letra e a ida dos backups para o PC.

1. Instale o Git e o Python 3.12 ou mais novo, baixe o projeto e instale o que ele usa:
   ```bash
   git clone https://github.com/OduardoRuiz/meddle-groove.git Meddle_Groove && cd Meddle_Groove
   python -m venv .venv && .venv/Scripts/python -m pip install -r requisitos.txt
   ```
2. Do `documentos` mais novo, ponha o que está em `documentos/` na pasta do projeto, e `app/` em `dados/app/`.
3. Crie uma chave SSH nova e autorize na caixa. Depois traga a chave do ajudante (passo 7 da caixa, segunda linha).
4. Para atualizar a caixa ou o app, refaça `ferramentas/`: o começo de `servidor/olaf/compilar.sh` e o de `app/montar.sh` dizem o que baixar.
5. Instale o `agy` e entre na conta. Sem ele não há tradução nem curiosidade.
6. Para descobrir música pela letra: um Python com `faster-whisper` em `testes/whisper_local/venv` e o modelo `large-v3-turbo` em `testes/whisper_local/turbo`.
7. Ponha na pasta Inicializar do Windows (Win+R, `shell:startup`) um atalho para `.venv/Scripts/pythonw.exe utilidades/ligar.py ajudante backups`, iniciando na pasta do projeto.

## 3. O celular quebrou
1. Android 8 ou mais novo. Instale `ferramentas/android/meddle-groove.apk` (se não existir, `bash app/montar.sh`, com a chave de `dados/app/`).
2. Abra, aceite o microfone e escreva o endereço da caixa.
3. Tire a economia de bateria só deste app e deixe o celular na tomada.
4. Toque uma música e veja o volume em Saúde. Outro celular pode precisar de outro `[celular] volume_minimo`.

## Conferir no fim
- [ ] `http://IP-DA-CAIXA:8770/saude` responde, e `musicas` é o número que você esperava.
- [ ] Um disco conhecido aparece com capa e letra. No Histórico, quem reconheceu foi a **Biblioteca**: os sons voltaram.
- [ ] Em Saúde, o "PC do Gemini" está ligado e o backup não tem erro.
- [ ] Desligue e ligue a caixa: tudo volta sozinho.

## O que já foi provado
Em 27/12/2026, no PC, numa pasta vazia com o código do GitHub: a restauração levou 5 segundos e trouxe 140 músicas, 4.612 versos, 201 linhas de histórico
e os sons. Os 13 trechos guardados foram reconhecidos pela biblioteca que voltou. Criar a senha por um túnel também funcionou.
**Ainda não foi provado:** o guia inteiro numa caixa nova, num PC novo e num celular novo.
