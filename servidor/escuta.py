"""Decide quando perguntar que música é, e o que as telas mostram.

passo() é chamado a cada segundo. As horas vêm do próprio som, não do relógio, e por isso os testes passam uma música em instantes."""
import asyncio
import logging
import time
from collections import deque

from .aprendiz import Trecho
from .ouvido import BLOCO, MUDO, TAXA, presenca, variacao, volume

log = logging.getLogger(__name__)
JANELA = 12          # segundos de som para reconhecer
PAUSA = 1.5          # silêncio que separa duas faixas
SILENCIO = 10        # silêncio que encerra a música
QUIETO = 0.15        # com menos som que isso nos últimos 10 s é silêncio, mesmo com um barulhinho no meio
VARIACAO = 1.8       # abaixo disso é ruído parado, como ventilador
PRESENCA = 0.6       # parte dos 12 s que precisa ter som, para não perguntar por uma porta batendo
SALTO = 2.0          # diferença de posição que só vale depois de confirmada
PERDEU = 3           # escutas seguidas sem resposta para desistir da música que estava na tela
DESCONHECIDA = 2     # respostas "não sei" de todos os serviços para mostrar UNKNOWN TRACK
INSISTIR = 5         # a biblioteca é nossa: se não reconheceu este pedaço, tenta logo o seguinte
INSISTENCIAS = 6     # quantas vezes, em cada som novo
CONFERIR = 30        # de quanto em quanto tempo conferir a posição
TRECHO_MAXIMO = 600  # música muito longa é aprendida em partes, antes de o som sair da memória
ACABOU = 10          # segundos além da duração conhecida para tirar a música da tela
ESPERA_MAXIMA = 300  # som que ninguém conhece: as consultas vão rareando até este intervalo
MISTERIO = 60        # segundos que um som desconhecido precisa tocar para ser guardado sem nome
PAUSA_MISTERIO = 2.5 # silêncio que separa dois sons desconhecidos: música também tem parada de 1,5 s no meio
CHAO = 600           # segundos em que se procura o momento mais quieto: é o ruído da sala, como o do ventilador
ACIMA_DO_CHAO = 3    # em dB. Mais alto que isso acima do ruído da sala já é som
PARADO = 1.5         # som baixo que varia menos que isso, em dB, por 16 s é ruído da sala. A parte calma de uma música oscila mais
CORTE_MENOR = -45.0  # numa sala muito quieta, não descer mais que isso
PERTO = 3            # o dono avisa que a música começou: som que começou até tantos segundos antes ou depois é ela
AVISO = 20           # o aviso do dono vale por tantos segundos, se nada tocar
FALSO = 8            # som mais curto que isso, logo depois do aviso, não era a música
FALHAS = 2           # vezes, na mesma execução, em que a biblioteca não reconheceu um pedaço que já devia saber: o que ela tem não presta
BOM = 5              # em dB acima do corte. Só um som assim entra no lugar do antigo
DE_NOVO = 10         # segundos entre dois pedidos do dono para ouvir de novo, para não cansar o Shazam
ANTERIOR = 900       # a música anterior só é pista se tocou há menos que isso


class Escuta:
    def __init__(self, ouvido, servicos, banco, canal, volume_minimo=-45.0, microfone=lambda: True, busca=None, aprendiz=None, descobridor=None, volume_celular=None):
        self.ouvido, self.servicos, self.banco, self.canal = ouvido, servicos, banco, canal
        self.microfone, self.busca = microfone, busca
        self._minimos = {"computador": volume_minimo, "celular": volume_minimo if volume_celular is None else volume_celular}
        self.aprendiz, self.descobridor = aprendiz, descobridor
        self._misterio = None      # som ainda sem dono: desde (hora), perguntas (sem resposta), shazam (se ele respondeu) e guardado
        self._anterior = (None, 0.0)   # última música reconhecida e até quando tocou
        self._quietos, self._de_quem = deque(), None   # (hora, volume) de cada 2 s, e de que microfone
        self._visto = None         # hora até onde o som já foi olhado
        self._som_desde = None     # começo do som atual, depois da última pausa
        self._calado_desde = None
        self._proxima = 0.0        # hora da próxima pergunta
        self._insistiu = 0
        self._pedido, self._pedido_em = 0, 0.0     # o dono pediu para ouvir de novo: quantas vezes, e a hora da última
        self._retomar = None       # (música, histórico, começo do som) do que estava na tela quando ele pediu
        self._aviso = None         # (música, hora): o dono disse que ela começou agora
        self._esquecer()

    def _esquecer(self):
        self.tocando = None        # id, historico, marcas [(hora, posição, velocidade)] do trecho contínuo, desde (hora) e pausa (hora)
        self._perdidas = self._nao_sei = 0
        self._salto = None

    def _agora(self):
        """A hora do som. O celular pode ter acabado de religar, e aí vale a última que se viu."""
        return self.ouvido.agora or self._visto or 0.0

    # --- som e silêncio ---
    @property
    def volume_minimo(self):
        """O corte entre silêncio e som. Desce sozinho quando a sala fica mais quieta, e nunca passa do que está na configuração,
        para uma hora de música sem pausa não ser confundida com ruído da sala."""
        teto = self._teto()
        if not self._quietos or self._de_quem != self.ouvido.fonte:
            return teto
        return min(teto, max(CORTE_MENOR, min(v for _, v in self._quietos) + ACIMA_DO_CHAO))

    def _teto(self):
        return self._minimos.get(self.ouvido.fonte, self._minimos["computador"])

    def _medir_a_sala(self, agora):
        if self._de_quem != self.ouvido.fonte or (self._quietos and agora < self._quietos[-1][0]):
            self._quietos.clear()
            self._de_quem = self.ouvido.fonte
        if not self._quietos or agora - self._quietos[-1][0] >= 1.9:
            som = self.ouvido.ultimos(2).amostras
            if len(som) == 2 * TAXA:
                self._quietos.append((agora, volume(som)))
                ultimos = [v for _, v in self._quietos][-8:]
                if len(ultimos) == 8 and max(ultimos) - min(ultimos) <= PARADO and max(ultimos) < self._teto():
                    while len(self._quietos) > 8:      # ligaram o ventilador: o silêncio de antes não vale mais
                        self._quietos.popleft()
        while self._quietos and agora - self._quietos[0][0] > CHAO:
            self._quietos.popleft()

    def _olhar(self):
        """Mede o volume do que chegou desde a última vez, em pedaços de 0,1 s."""
        agora = self.ouvido.agora
        self._medir_a_sala(agora)
        novo = agora - self._visto if self._visto is not None else 0.0
        if self._visto is None or novo < 0 or novo > 20:  # começou agora ou houve falha no som
            self._fechar_misterio(self._visto or 0.0)
            self._som_desde, self._calado_desde, novo = None, None, min(1.0, len(self.ouvido.ultimos(1).amostras) / TAXA)
        som = self.ouvido.ultimos(round(novo * TAXA / BLOCO) * BLOCO / TAXA) if novo >= 0.1 else None
        visto, self._visto = self._visto, agora if som else self._visto
        for i in range(0, len(som.amostras) if som else 0, BLOCO):
            hora = som.comeco + i / TAXA
            if volume(som.amostras[i:i + BLOCO]) < self.volume_minimo:
                self._calado_desde = hora if self._calado_desde is None else self._calado_desde
                continue
            if self._som_desde is None or (self._calado_desde is not None and hora - self._calado_desde >= PAUSA):
                self._pausa_no_misterio(self._calado_desde, hora)
                parou = self._calado_desde if self._calado_desde is not None else min(visto or hora, hora)     # sem silêncio antes: houve falha no som
                self._som_desde = hora       # faixa nova, ou a mesma depois de uma parada
                self._proxima = 0.0
                self._nao_sei = self._insistiu = 0
                if self._recem_avisada(parou) and hora - parou >= PAUSA_MISTERIO:
                    self._recomecar(hora)             # o som de antes não era ela: a música começa aqui
                elif self.tocando and self.tocando["dono"] and hora - parou < PAUSA_MISTERIO:
                    self.tocando["pausa"] = None      # parada no meio da música, que só o dono sabe qual é
                elif self.tocando:
                    if self.tocando["dono"]:          # acabou: o que foi ouvido até a pausa ainda é dela
                        self.tocando["dono"] = False
                        self.tocando["pausa"] = parou
                        self._marcar(parou - JANELA)
                    self._perdidas = PERDEU - 1   # pode ser outra faixa: basta um "não sei" para tirar a letra da tela
            self._calado_desde = None
            if not self.tocando and self._misterio is None:
                self._comecar_misterio(hora)
        if self.tocando and not self.tocando["pausa"] and self._calado_desde is not None and agora - self._calado_desde >= PAUSA:
            self.tocando["pausa"] = self._calado_desde
        return agora

    async def passo(self):
        ligado = self.microfone() and self.ouvido.agora is not None
        if not ligado:
            self._aviso = None
            self._fechar_misterio(self._visto or 0.0)
            self._parar("espera", microfone=False)
            return
        agora = self._olhar()
        calado = agora - self._calado_desde if self._calado_desde is not None else 0
        if self._aviso and agora - self._aviso[1] >= 1:
            self._atender_o_dono(agora, calado)
        if self._som_desde is None or calado >= SILENCIO:
            self._fechar_misterio(self._calado_desde or agora)
            self._calou(agora)
            self._som_desde = None
            return
        novinha = self.tocando and self.tocando["dono"] and agora - self.tocando["desde"] < SILENCIO     # os últimos 10 s ainda têm o silêncio de antes
        if not novinha and presenca(self.ouvido.ultimos(SILENCIO).amostras, self.volume_minimo) < QUIETO:
            self._fechar_misterio(agora - SILENCIO)
            self._calou(agora)
            return
        if self._misterio and agora - self._misterio["desde"] >= TRECHO_MAXIMO and not self._misterio["guardado"]:
            recusadas = self._misterio["recusadas"]
            self._fechar_misterio(agora)              # antes de o som sair da memória. O resto deste som não é guardado
            self._comecar_misterio(agora, guardado=True, recusadas=recusadas)
        if self.tocando:
            self.banco.tocou_ate(self.tocando["historico"], self._calado_desde or agora)
            duracao = self.banco.musica(self.tocando["id"])["duracao"]
            if duracao and self._esperada(agora) > duracao + ACABOU:
                self._largar("procurando")
                self._proxima = 0.0
        elif self.canal.estado["estado"] == "espera":
            self.canal.mudar_estado("ouvindo", microfone=True)
        if calado >= PAUSA or agora - self._som_desde < JANELA or agora < self._proxima:
            return
        if not self.servicos.pronto():
            return
        som = self.ouvido.ultimos(JANELA)
        if len(som.amostras) < JANELA * TAXA or presenca(som.amostras, self.volume_minimo) < PRESENCA or variacao(som.amostras) < VARIACAO:
            return
        if not self.tocando and self.canal.estado["estado"] == "ouvindo":
            self.canal.mudar_estado("procurando", microfone=True)
        quando, faixa, relogio, pedido = agora, self._som_desde, time.monotonic(), self._pedido
        r = await self.servicos.reconhecer(som, self._recusa)
        demorou = time.monotonic() - relogio
        if self._som_desde != faixa:
            return  # o som mudou enquanto a resposta vinha
        if pedido != self._pedido and (not r or self._recusa(r)):
            return  # o dono pediu para ouvir de novo, ou recusou esta, nesse meio tempo: pergunta outra vez já no próximo passo
        self._proxima = quando + CONFERIR
        if not r and self._misterio:
            self._misterio["perguntas"] += 1
            self._misterio["shazam"] |= "shazam" in self.servicos.nao_sabem
        if r:
            self._achou(r, som)
        elif self.servicos.volta_em is not None:
            self._proxima = min(self._proxima, self.servicos.volta_em)   # falta ouvir quem estava no intervalo entre consultas
        elif self.servicos.todos_responderam or self._devia_saber(som):
            self._ninguem_sabe(quando)
        if not r and not self.tocando and "biblioteca" in self.servicos.nao_sabem and self._insistiu < INSISTENCIAS:
            self._insistiu += 1
            self._proxima = min(self._proxima, quando + INSISTIR + 2 * demorou)   # em máquina lenta, com mais folga

    # --- respostas ---
    def _achou(self, r, som):
        self._nao_sei = self._perdidas = 0
        nova = not r.musica_id and self.banco.achar(r) is None
        id_, vezes, impressoes = r.musica_id or self.banco.achar_ou_criar(r), [], {r.impressao} - {None}
        if self.descobridor and self.servicos.pista:
            if s := self.banco.sem_nome_da_impressao(self.servicos.pista[0]):
                vezes, impressoes = self.banco.vezes_sem_nome(s["id"]), {self.servicos.pista[0]}
            self.descobridor.apareceu(self.servicos.pista, id_, r)      # já tinha tocado aqui, sem nome
        t, marca = self.tocando, (som.comeco, r.posicao, r.velocidade)
        falhou = not r.musica_id and "biblioteca" in self.servicos.nao_sabem and not self.banco.falta_aprender(id_, r.posicao, r.posicao + JANELA)
        if t and t["id"] == id_:
            t["impressoes"] |= impressoes
            t["vezes"] += vezes
            if abs(r.posicao - self._esperada(som.comeco)) > SALTO:
                # refrão repetido engana: só acredita se a escuta seguinte concordar com o salto
                antes, self._salto = self._salto, marca
                if antes is None or abs(antes[1] + (som.comeco - antes[0]) * antes[2] - r.posicao) > SALTO:
                    return
                zero, ultima = antes[0] - antes[1] / antes[2], t["marcas"][-1][0]
                acabou = self._fechar_trecho(zero)
                # se a música recomeçou, o som desde o começo é dela. Se pulou para o meio, só se sabe que já tinha pulado na primeira escuta
                t.update(marcas=[antes], desde=acabou if zero > ultima else max(acabou, antes[0]))
            self._salto, t["pausa"] = None, None
            t["falhas"] += falhou
            if r.musica_id:
                t["refazer"], t["serve"] = False, True      # a biblioteca conhece: o que foi aprendido antes presta
            if som.comeco > t["marcas"][-1][0]:
                t["marcas"].append(marca)
            if som.comeco - max(t["desde"], t["marcas"][0][0]) > TRECHO_MAXIMO:
                self._fechar_trecho()
                t.update(marcas=[marca], desde=som.comeco)
            self.canal.mover(r.posicao, som.comeco, r.velocidade, self.banco.musica(id_)["ajuste"])
            self._completar(id_, r)
            return
        zero = som.comeco - r.posicao / r.velocidade
        comecou = max(self._som_desde, zero)
        recusadas = self._misterio["recusadas"] if self._misterio and zero <= self._misterio["desde"] + PERTO else []
        if self._misterio and zero <= self._misterio["desde"]:
            self._misterio = None       # o que parecia desconhecido era o começo desta música
        self._fechar_misterio(comecou)
        acabou = self._fechar_trecho(comecou)
        self._esquecer()
        comecou = max(comecou, acabou)
        antes, self._retomar = self._retomar, None
        mesma = antes and antes[0]["id"] == id_ and antes[1] == self._som_desde      # o dono pediu para ouvir de novo, e era ela mesma
        self.tocando = dict(id=id_, marcas=[marca], desde=comecou, pausa=None, dono=False, refazer=False, falhas=int(falhou), serve=bool(r.musica_id),
                            comecou=comecou, nova=nova, impressoes=impressoes, vezes=vezes, trechos=[], recusadas=recusadas,
                            historico=antes[0]["historico"] if mesma else self.banco.tocou(id_, comecou, 0, r.quem))
        if mesma:       # se o dono ainda disser que não é, o que veio antes também sai
            self.tocando.update({k: antes[0][k] for k in ("comecou", "nova", "trechos")}, impressoes=antes[0]["impressoes"] | impressoes, vezes=antes[0]["vezes"] + vezes)
        mensagem = self.banco.mensagem_musica(id_)
        self.canal.tocar(mensagem, r.posicao, som.comeco, r.velocidade, self.banco.musica(id_)["ajuste"])
        log.info("%s: %s, %s, em %.1f s", r.quem, mensagem["titulo"], mensagem["artista"], r.posicao)
        self._completar(id_, r)

    # --- o dono pede ---
    def ouvir_de_novo(self):
        """Esquece o que está na tela e pergunta outra vez, já. Nada é apagado do banco, e o que estava na tela não é aprendido: pode estar errado."""
        if not self.microfone() or self.ouvido.agora is None:
            return False
        agora = self.ouvido.agora
        if 0 <= agora - self._pedido_em < DE_NOVO:
            return True
        self._pedido, self._pedido_em, self._aviso = self._pedido + 1, agora, None
        if t := self.tocando:
            self._retomar = t, self._som_desde
            self._comecar_misterio(t["desde"], recusadas=t["recusadas"])
        self._perguntar_ja()
        return True

    def _perguntar_ja(self):
        self._esquecer()
        self._proxima, self._insistiu = 0.0, 0
        self.servicos.adiantar()
        if self._som_desde is not None:
            self.canal.mudar_estado("procurando", microfone=True)

    def nao_e(self, id_):
        """O dono disse que não é esta que está tocando: ela perde esta vez e o som que a fez aparecer, e não volta enquanto este som durar.
        A procura recomeça já. Se ninguém souber, o som vai para "Sem nome", que também lembra da recusa. False se já é outra na tela."""
        t = self.tocando
        if not t or t["id"] != id_:
            return False
        recusadas = t["recusadas"] + [self.banco.recusar(id_)]
        impressoes, agora = set(t["impressoes"]), self._agora()
        for trecho in t["trechos"]:
            trecho.vale = False
            impressoes.update(trecho.feitas)
        log.info("o dono disse que não é: %s, %s", recusadas[-1]["titulo"], recusadas[-1]["artista"])
        if self.banco.tirar_vez(id_, [t["historico"], *t["vezes"]], impressoes, t["nova"]):
            if self.busca:
                self.busca.desistir(id_)
        self.esquecer_musica(id_)
        self._pedido, self._aviso, self._retomar = self._pedido + 1, None, None
        self._comecar_misterio(max(t["comecou"], agora - TRECHO_MAXIMO / 2), recusadas=recusadas)     # com folga, para caber em "Sem nome"
        self._perguntar_ja()
        return True

    def _recusa(self, r):
        """Vale o que o dono recusou neste som e, se ele já tinha tocado sem nome, o que recusou naquela vez."""
        recusadas = (self._misterio or self.tocando or {"recusadas": []})["recusadas"]
        if self.servicos.pista and (s := self.banco.sem_nome_da_impressao(self.servicos.pista[0])):
            recusadas = recusadas + self.banco.recusadas(s["id"])
        return self.banco.recusada(r, recusadas)

    # --- o dono diz qual é ---
    def comecou(self, id_):
        """O dono apertou o botão junto com o começo da música. Vale mesmo que ninguém a reconheça. O som pode chegar um pouco depois do aviso."""
        if not self.microfone() or self.ouvido.agora is None:
            return False
        self._aviso = (id_, self.ouvido.agora)
        return True

    def _atender_o_dono(self, agora, calado):
        id_, hora = self._aviso
        if self._som_desde is None or calado >= PAUSA:
            if agora - hora > AVISO:
                self._aviso = None
            return
        comecou = self._som_desde if self._som_desde > hora - PERTO else hora
        self._aviso = None
        if self._misterio and self._misterio["desde"] >= comecou - PERTO:
            self._misterio = None
        self._fechar_misterio(comecou)
        self._fechar_trecho(comecou)
        self._esquecer()
        self.tocando = dict(id=id_, marcas=[(comecou, 0.0, 1.0)], desde=comecou, pausa=None, dono=True, refazer=True, falhas=0, serve=False,
                            comecou=comecou, nova=False, impressoes=set(), vezes=[], trechos=[], recusadas=[],
                            historico=self.banco.tocou(id_, comecou, 0, "dono"))
        self._proxima = max(self._proxima, comecou + JANELA)      # antes disso, a pergunta ainda levaria o som da música anterior
        m = self.banco.mensagem_musica(id_)
        self.canal.tocar(m, 0.0, comecou, 1.0, self.banco.musica(id_)["ajuste"])
        log.info("o dono disse: %s, %s", m["titulo"], m["artista"])

    def _recem_avisada(self, hora):
        """O dono acabou de avisar, e o som parou logo em seguida: podia ser um clique ou o resto do que tocava antes."""
        t = self.tocando
        return bool(t and t["dono"] and len(t["marcas"]) == 1 and hora - t["desde"] < FALSO)

    def _calou(self, agora):
        if self._recem_avisada(self._calado_desde or agora):
            self._aviso = (self.tocando["id"], self.tocando["desde"])      # foi só um barulho antes do play: o aviso ainda vale
        self._parar("espera", microfone=True)

    def _recomecar(self, hora):
        self.tocando.update(marcas=[(hora, 0.0, 1.0)], desde=hora, pausa=None)
        self.banco.mudar_inicio(self.tocando["historico"], hora)
        self.canal.mover(0.0, hora, 1.0, self.banco.musica(self.tocando["id"])["ajuste"])

    def _marcar(self, hora):
        """Confirma a posição sem ninguém ter reconhecido, porque o dono disse que música é."""
        antes = self.tocando["marcas"][-1]
        if hora > antes[0]:
            self.tocando["marcas"].append((hora, antes[1] + (hora - antes[0]) * antes[2], antes[2]))

    def esquecer_musica(self, id_):
        """O dono apagou: ela não pode mais ser citada como a que tocou antes."""
        if self._anterior[0] == id_:
            self._anterior = (None, 0.0)
        if self._aviso and self._aviso[0] == id_:
            self._aviso = None

    def _completar(self, id_, r):
        if self.busca:
            self.busca.pedir(id_, r)

    def _ninguem_sabe(self, quando):
        if self.tocando and self.tocando["dono"]:
            self._proxima = quando + CONFERIR             # ninguém conhece, mas o dono disse qual é
            return
        if self.tocando:
            self._perdidas += 1
            if self._perdidas < PERDEU:
                self._proxima = quando + CONFERIR / 3     # algo mudou: tira a dúvida logo
                return
            self._largar("procurando", certo=False)
            return
        self._nao_sei += 1
        self._proxima = quando + min(CONFERIR * 2 ** (self._nao_sei - 1), ESPERA_MAXIMA)
        if self._nao_sei >= DESCONHECIDA and self.canal.estado["estado"] != "desconhecida":
            self.canal.mudar_estado("desconhecida")

    def _parar(self, estado, microfone):
        if self.tocando or self.canal.estado["estado"] != estado or self.canal.estado["microfone"] != microfone:
            self._largar(estado, microfone)

    def _largar(self, estado, microfone=None, certo=True):
        if t := self.tocando:
            fim, pausa, duracao = self._fechar_trecho(certo=certo), t["pausa"], self.banco.musica(t["id"])["duracao"]
            previsto = t["marcas"][-1][0] + (duracao - t["marcas"][-1][1]) / t["marcas"][-1][2] if duracao else 0.0
            self._anterior = (t["id"], fim)
            if estado == "procurando":       # o que vem agora é de outra música
                self._comecar_misterio(max(fim, self._som_desde or fim) if pausa else previsto if fim < previsto < self._agora() else fim)
                self._misterio["perguntas"] = int(not certo)
                self._misterio["shazam"] = "shazam" in self.servicos.nao_sabem
        self._esquecer()
        self.canal.mudar_estado(estado, microfone=microfone)

    # --- som sem nome ---
    def _comecar_misterio(self, desde, guardado=False, recusadas=()):
        self._misterio = dict(desde=desde, perguntas=0, shazam=False, guardado=guardado, recusadas=list(recusadas))

    def _pausa_no_misterio(self, calado_desde, voltou):
        """Uma pausa separa faixas, mas só depois de 1 minuto: antes disso pode ser uma parada no meio da música."""
        if self._misterio and calado_desde and voltou - calado_desde >= PAUSA_MISTERIO and calado_desde - self._misterio["desde"] >= MISTERIO:
            self._fechar_misterio(calado_desde)

    def _fechar_misterio(self, fim):
        """O som desconhecido acabou: se tocou o bastante e alguém foi consultado, vai para o descobridor."""
        m, self._misterio = self._misterio, None
        if not m or not self.descobridor or m["guardado"] or not m["perguntas"] or fim - m["desde"] < MISTERIO:
            return
        amostras, hora = self.ouvido.trecho(m["desde"], fim)
        if amostras is not None and len(amostras) >= MISTERIO * TAXA * 0.9:
            anterior = self._anterior[0] if hora - self._anterior[1] < ANTERIOR else None
            self.descobridor.guardar(amostras, hora, anterior, not m["shazam"], m["recusadas"])

    async def fechar(self):
        """Ao desligar: o que estava tocando também é guardado."""
        if self.ouvido.agora is not None:
            self._fechar_misterio(self._calado_desde or self.ouvido.agora)

    # --- posição e aprendizado ---
    def _esperada(self, hora):
        """Em que ponto a música deve estar nessa hora."""
        medida_em, posicao, velocidade = self.tocando["marcas"][-1]
        return posicao + (hora - medida_em) * velocidade

    def _devia_saber(self, som):
        """Sem internet, só a biblioteca responde. O "não sei" dela só diz algo se este pedaço da música já foi aprendido."""
        if not self.tocando or "biblioteca" not in self.servicos.nao_sabem:
            return False
        if self._perdidas:
            return True     # já havia suspeita, por um "não sei" num pedaço conhecido ou por uma pausa
        p = self._esperada(som.comeco)
        return not self.banco.falta_aprender(self.tocando["id"], p, p + JANELA)

    def _fechar_trecho(self, seguinte=None, certo=True):
        """Manda aprender o pedaço contínuo que acabou de tocar. seguinte: hora em que começou o que veio depois.
        certo=False: não se sabe quando parou, então só vale até a última escuta que confirmou.
        Devolve a hora em que o pedaço terminou."""
        if not self.tocando:
            return 0.0
        t, marcas = self.tocando, self.tocando["marcas"]
        if t["dono"]:
            self._marcar((t["pausa"] or seguinte or self._agora()) - JANELA)
        (hora1, pos1, vel), (hora2, pos2, _) = marcas[0], marcas[-1]
        if hora2 > hora1:
            media = (pos2 - pos1) / (hora2 - hora1)    # a média do trecho é mais certa que cada medida
            vel = media if 0.8 < media < 1.25 else vel      # duas medidas quase juntas podem dar um absurdo, até zero
        comeco = hora1 - pos1 / vel
        fins = [t["pausa"]] if t["pausa"] else []
        if seguinte and seguinte > hora2:
            fins.append(seguinte)
        elif seguinte or not certo:                    # a agulha pulou para o meio de alguma coisa
            fins.append(hora2 + JANELA)
        if duracao := self.banco.musica(t["id"])["duracao"]:
            fins.append(max(hora2, comeco + duracao / vel))
        fim = min(fins) if fins else hora2 + JANELA
        if self.aprendiz and len(marcas) > 1:          # uma escuta só não basta para confiar
            amostras, hora = self.ouvido.trecho(max(comeco, t["desde"]), fim)
            if amostras is not None:
                fraco = t["falhas"] >= FALHAS and not t["serve"] and volume(amostras / 32768) >= self._teto() + BOM
                t["trechos"].append(Trecho(t["id"], amostras, pos1 + (hora - hora1) * vel, vel, refazer=t["refazer"] or fraco))
                self.aprendiz.aprender(t["trechos"][-1])
        return fim

    # --- no servidor ---
    async def rodar(self):
        while True:
            try:
                await self.passo()
            except Exception:
                log.exception("erro na escuta")
            await asyncio.sleep(1)

    def volume(self):
        return round(volume(self.ouvido.ultimos(1).amostras)) if self.ouvido.agora else round(MUDO)
