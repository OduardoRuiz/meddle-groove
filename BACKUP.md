# Backup do Meddle Groove

Guia para incluir este servidor no backup geral da casa.

## Em uma frase
O servidor já faz as próprias cópias. O backup da casa só precisa levar os `.zip` da pasta **`dados/backups/`**, uma vez por dia, **depois das 04:30**.

## Com o servidor numa TV Box
O servidor faz as cópias dele na caixa. O PC que ajuda (`utilidades/copiar_backups.py`, ligado por `utilidades/ligar.py ajudante backups`) olha a cada 3 horas e guarda:

| Pasta no PC | O que tem | Quantos ficam |
|---|---|---|
| `dados/backups-da-caixa/` | os `.zip` da caixa: tudo da tabela "Os arquivos", menos os documentos e a chave do app, que não moram nela | 14 de cada tipo |
| `dados/backups-do-pc/` | `*-documentos.zip`: os documentos fora do Git e a chave que assina o app, quando algo muda | 14 |

**Nesse caso, o backup da casa leva os `.zip` dessas duas pastas**, e não os de `dados/backups/`, que param no dia da mudança.

O `sons` sai uma vez por semana: se o cartão da caixa estragar, os sons aprendidos depois do último precisam ser tocados de novo.

## O que copiar
| | |
|---|---|
| **De onde** | `dados/backups/` dentro da pasta do projeto (ou na pasta escrita em `[servidor] dados`, no `configuracao.toml`) |
| **O quê** | só `*.zip` |
| **Ignorar** | `*.parcial` e pastas `meio-*`: são cópias ainda sendo feitas |
| **Quando** | todo dia, às 05:00 é uma boa hora |
| **Como** | cópia comum de arquivos. O `.zip` só aparece com esse nome quando está completo, então pode copiar com o servidor ligado |

**Não copie `dados/meddle.db` nem `dados/impressoes/` direto com o servidor ligado.** São bancos em uso, e a cópia pode sair estragada.

## Os arquivos
O nome diz a data, a hora e o tipo: `2026-12-27_04-00-12-auto.zip`.

| Tipo | Quando é feito | Quantos ficam | O que tem |
|---|---|---|---|
| `auto` | todo dia às 04:00. Se o aparelho estava desligado, uns 2 minutos depois de ligar | 7 | nomes, letras, traduções, curiosidades, histórico, capas, músicas sem nome, documentos fora do Git, a ordem da playlist e a chave que assina o app |
| `manual` | botão "Fazer backup agora" | 5 | o mesmo |
| `antes` | sozinho, antes de cada restauração | 5 | o mesmo |
| `sons` | uma vez por semana, junto com o das 04:00 | 2 | só o som aprendido das músicas |

- O servidor apaga os mais velhos. Se o backup da casa **espelhar** a pasta (apagar lá o que sumiu aqui), ele guarda só esses. Para ter um
  histórico maior, copie sem apagar e limpe por conta própria.
- **Tamanho em 27/12/2026, com 64 músicas:** 25 MB cada um, e o de sons 4 MB. Cresce com as capas e com as músicas sem nome.
- **Guarde em lugar privado:** os `.zip` não têm senha, e dentro vão os documentos da casa e a chave que assina o app do celular.

**Ficam de fora:** a senha do painel e a chave do ajudante (cada aparelho cria as suas), o registro das chamadas ao Gemini (`dados/registro-agy/`), o
código (está no GitHub) e os programas compilados (`ferramentas/`, refeitos por `servidor/olaf/compilar.sh`).

## Conferir se está em dia
`GET /saude` no servidor (porta 8770) responde em JSON, sem senha. Em `backup`:
- `copias`: da mais nova para a mais velha, com `nome`, `tipo`, `tamanho` em bytes e `em` (segundos desde 1970);
- `erro`: vazio se o último backup deu certo.

Vale avisar quando `erro` não estiver vazio, ou quando a cópia `auto` mais nova tiver mais de 2 dias.
De outro aparelho, só funciona se o servidor atender a rede de casa (`[servidor] endereco`). Senão, confira a data do `.zip` mais novo.

## Se o servidor puder escrever no lugar do backup
Em vez de alguém vir buscar, ele mesmo leva uma segunda cópia. No `configuracao.toml`:
```toml
[backup]
outra_pasta = "D:/Backup Meddle"
```
Pode ser outro disco ou uma pasta de rede que já apareça como pasta no aparelho. Se o lugar estiver fora do ar, as cópias seguem quando ele voltar.

## Restaurar
O passo a passo para caixa, PC ou celular novo está em `REINSTALAR.md`.

**No mesmo aparelho:** painel, Saúde, Backup, **Restaurar**. O servidor guarda antes uma cópia do momento, para alguns segundos e volta sozinho.
Se o arquivo estiver estragado, nada muda.

**Em um aparelho novo:**
1. Instale o projeto e ligue o servidor uma vez.
2. Ponha em `dados/backups/`, **sem mudar o nome**, o `auto` (ou `manual`) mais novo e o `sons` mais novo.
3. No painel, crie a senha (só dá no próprio aparelho; numa caixa sem tela, veja `REINSTALAR.md`), abra Saúde e aperte **Restaurar**. Os sons voltam junto, porque o aparelho novo ainda não tem nenhum.
   Faça isso antes de tocar música nele: se já houver sons aprendidos ali, os do backup não entram.
4. Do `.zip`, tire à mão o que o Restaurar não mexe: `documentos/` vai para a pasta do projeto, e `app/` para `dados/app/`.
5. Copie de novo a chave do ajudante para o PC que traduz.

**Leve também o `sons`.** Sem ele, nomes, letras e histórico voltam, mas o som precisa ser aprendido de novo:
- música que o Shazam conhece: volta a ser aprendida conforme toca;
- música que só a biblioteca conhecia, como as que você nomeou: aparece como "Sem nome" até você dizer qual é.
