"""Avisa todas as telas ao mesmo tempo. Quem chega ou volta recebe na hora o que está acontecendo.

O sinal de vida é uma mensagem de verdade, {"tipo": "vivo"}: o navegador esconde da página os comentários do SSE,
e a tela precisa vê-lo para saber que perdeu a ligação."""
import asyncio
import json
import time

ESTADOS = ("ouvindo", "procurando", "tocando", "desconhecida", "espera")
VIVO = {"tipo": "vivo"}


class Canal:
    def __init__(self):
        self.estado = {"tipo": "estado", "estado": "espera", "microfone": False, "musica_id": None}
        self.musica = self.posicao = None
        self._telas, self._paineis = set(), set()
        self.irmaos = []      # canais que também recebem letra, capa e tradução novas (servidor/fone.py)

    # --- quem publica ---
    def mudar_estado(self, estado, microfone=None):
        """Para 'tocando', use tocar()."""
        if estado not in ESTADOS or estado == "tocando":
            raise ValueError(estado)
        self.musica = self.posicao = None
        self._novo_estado(estado, microfone, None)

    def tocar(self, musica, posicao, medida_em, velocidade=1.0, ajuste=0.0):
        """Música reconhecida: manda a música antes, para a tela nunca ficar em 'tocando' sem saber o quê."""
        self.musica = musica
        self._manda(musica)
        self.mover(posicao, medida_em, velocidade, ajuste)
        self._novo_estado("tocando", None, musica["id"])

    def atualizar_musica(self, musica):
        """Letra corrigida ou tradução pronta. Ignora se a música já não é a que está tocando."""
        for c in self.irmaos:
            c.atualizar_musica(musica)
        if self.musica and self.musica["id"] == musica["id"]:
            self.musica = musica
            self._manda(musica)

    def mover(self, posicao, medida_em, velocidade=1.0, ajuste=0.0):
        self.posicao = {"tipo": "posicao", "musica_id": self.musica["id"], "posicao": posicao, "medida_em": medida_em,
                        "velocidade": velocidade, "ajuste": ajuste}
        self._manda(self.posicao)

    def _novo_estado(self, estado, microfone, musica_id):
        novo = {"tipo": "estado", "estado": estado, "microfone": self.estado["microfone"] if microfone is None else microfone, "musica_id": musica_id}
        if novo != self.estado:
            self.estado = novo
            self._manda(novo)

    def _manda(self, mensagem):
        for fila in list(self._telas):
            try:
                fila.put_nowait(mensagem)
            except asyncio.QueueFull:  # tela travada: cai, reconecta e recebe tudo de novo
                self._telas.discard(fila)
                while not fila.empty():
                    fila.get_nowait()
                fila.put_nowait(None)

    # --- quem assiste ---
    @property
    def telas(self):
        """Quantas mostram a música. O painel aberto só espia, e não conta."""
        return len(self._telas - self._paineis)

    async def assistir(self, sinal=5.0, painel=False):
        fila = asyncio.Queue(maxsize=50)
        self._telas.add(fila)
        if painel:
            self._paineis.add(fila)
        try:
            for m in [self.musica, self.posicao, self.estado]:
                if m:
                    yield m
            while True:
                try:
                    m = await asyncio.wait_for(fila.get(), sinal)
                except asyncio.TimeoutError:
                    m = VIVO
                if m is None:
                    return
                yield m
        finally:
            self._telas.discard(fila)
            self._paineis.discard(fila)

    def fechar(self):
        for fila in list(self._telas):
            self._telas.discard(fila)
            while not fila.empty():
                fila.get_nowait()
            fila.put_nowait(None)


def em_sse(mensagem):
    if mensagem["tipo"] == "posicao":
        mensagem = {**mensagem, "enviada_em": time.time()}
    return f"data: {json.dumps(mensagem, ensure_ascii=False)}\n\n".encode()
