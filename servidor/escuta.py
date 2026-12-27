"""Decide quando perguntar que música é, e o que as telas mostram.

passo() é chamado a cada segundo. As horas vêm do próprio som, não do relógio, e por isso os testes passam uma música em instantes."""
import asyncio
import logging

from .ouvido import BLOCO, MUDO, TAXA, presenca, variacao, volume

log = logging.getLogger(__name__)
JANELA = 12          # segundos de som para reconhecer
PAUSA = 1.5          # silêncio que separa duas faixas
SILENCIO = 10        # silêncio que encerra a música
VARIACAO = 1.8       # abaixo disso é ruído parado, como ventilador
PRESENCA = 0.6       # parte dos 12 s que precisa ter som, para não perguntar por uma porta batendo
SALTO = 2.0          # diferença de posição que só vale depois de confirmada
PERDEU = 3           # escutas seguidas sem resposta para desistir da música que estava na tela
DESCONHECIDA = 2     # respostas "não sei" de todos os serviços para mostrar UNKNOWN TRACK
CONFERIR = 30        # de quanto em quanto tempo conferir a posição
ESPERA_MAXIMA = 300  # som que ninguém conhece: as consultas vão rareando até este intervalo


class Escuta:
    def __init__(self, ouvido, servicos, banco, canal, volume_minimo=-45.0, microfone=lambda: True, busca=None):
        self.ouvido, self.servicos, self.banco, self.canal = ouvido, servicos, banco, canal
        self.volume_minimo, self.microfone, self.busca = volume_minimo, microfone, busca
        self._visto = None         # hora até onde o som já foi olhado
        self._som_desde = None     # começo do som atual, depois da última pausa
        self._calado_desde = None
        self._proxima = 0.0        # hora da próxima pergunta
        self._esquecer()

    def _esquecer(self):
        self.tocando = None        # {id, posicao, medida_em, velocidade, historico, inicio}
        self._perdidas = self._nao_sei = 0
        self._salto = None

    # --- som e silêncio ---
    def _olhar(self):
        """Mede o volume do que chegou desde a última vez, em pedaços de 0,1 s."""
        agora = self.ouvido.agora
        novo = agora - self._visto if self._visto is not None else 0.0
        if self._visto is None or novo < 0 or novo > 20:  # começou agora ou houve falha no som
            self._som_desde, self._calado_desde, novo = None, None, min(1.0, len(self.ouvido.ultimos(1).amostras) / TAXA)
        som = self.ouvido.ultimos(round(novo * TAXA / BLOCO) * BLOCO / TAXA) if novo >= 0.1 else None
        self._visto = agora if som else self._visto
        for i in range(0, len(som.amostras) if som else 0, BLOCO):
            hora = som.comeco + i / TAXA
            if volume(som.amostras[i:i + BLOCO]) < self.volume_minimo:
                self._calado_desde = hora if self._calado_desde is None else self._calado_desde
                continue
            if self._som_desde is None or (self._calado_desde is not None and hora - self._calado_desde >= PAUSA):
                self._som_desde = hora       # faixa nova, ou a mesma depois de uma parada
                self._proxima = 0.0
                self._nao_sei = 0
                if self.tocando:
                    self._perdidas = PERDEU - 1   # pode ser outra faixa: basta um "não sei" para tirar a letra da tela
            self._calado_desde = None
        return agora

    async def passo(self):
        ligado = self.microfone() and self.ouvido.agora is not None
        if not ligado:
            self._parar("espera", microfone=False)
            return
        agora = self._olhar()
        calado = agora - self._calado_desde if self._calado_desde is not None else 0
        if self._som_desde is None or calado >= SILENCIO:
            self._parar("espera", microfone=True)
            self._som_desde = None
            return
        if self.tocando:
            self.banco.tocou_ate(self.tocando["historico"], self._calado_desde or agora)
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
        quando, faixa = agora, self._som_desde
        r = await self.servicos.reconhecer(som)
        if self._som_desde != faixa:
            return  # o som mudou enquanto a resposta vinha
        self._proxima = quando + CONFERIR
        if r:
            self._achou(r, som)
        elif self.servicos.todos_responderam:
            self._ninguem_sabe(quando)

    # --- respostas ---
    def _achou(self, r, som):
        self._nao_sei = self._perdidas = 0
        id_ = r.musica_id or self.banco.achar_ou_criar(r)
        t = self.tocando
        if t and t["id"] == id_:
            esperada = t["posicao"] + (som.comeco - t["medida_em"]) * t["velocidade"]
            if abs(r.posicao - esperada) > SALTO:
                # refrão repetido engana: só acredita se a escuta seguinte concordar com o salto
                antes, self._salto = self._salto, (r.posicao, som.comeco, r.velocidade)
                if antes is None or abs(antes[0] + (som.comeco - antes[1]) * antes[2] - r.posicao) > SALTO:
                    return
            self._salto = None
            t.update(posicao=r.posicao, medida_em=som.comeco, velocidade=r.velocidade)
            self.canal.mover(r.posicao, som.comeco, r.velocidade, self.banco.musica(id_)["ajuste"])
            self._completar(id_, r)
            return
        self._esquecer()
        self.tocando = dict(id=id_, posicao=r.posicao, medida_em=som.comeco, velocidade=r.velocidade,
                            historico=self.banco.tocou(id_, self._som_desde, 0, r.quem))
        mensagem = self.banco.mensagem_musica(id_)
        self.canal.tocar(mensagem, r.posicao, som.comeco, r.velocidade, self.banco.musica(id_)["ajuste"])
        log.info("%s: %s, %s, em %.1f s", r.quem, mensagem["titulo"], mensagem["artista"], r.posicao)
        self._completar(id_, r)

    def _completar(self, id_, r):
        if self.busca:
            self.busca.pedir(id_, r)

    def _ninguem_sabe(self, quando):
        if self.tocando:
            self._perdidas += 1
            if self._perdidas < PERDEU:
                return
            self._esquecer()
            self.canal.mudar_estado("procurando")
            return
        self._nao_sei += 1
        self._proxima = quando + min(CONFERIR * 2 ** (self._nao_sei - 1), ESPERA_MAXIMA)
        if self._nao_sei >= DESCONHECIDA and self.canal.estado["estado"] != "desconhecida":
            self.canal.mudar_estado("desconhecida")

    def _parar(self, estado, microfone):
        if self.tocando or self.canal.estado["estado"] != estado or self.canal.estado["microfone"] != microfone:
            self._esquecer()
            self.canal.mudar_estado(estado, microfone=microfone)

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
