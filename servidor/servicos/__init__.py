"""O formato comum de quem reconhece música, e a consulta na ordem da configuração.

Um serviço novo é um arquivo nesta pasta com uma classe que tenha:
    nome                       o nome usado na configuração
    async reconhecer(som)      devolve um Resultado, ou None se não souber
    ritmo                      opcional: segundos, no mínimo, entre duas consultas
    limite                     opcional: segundos para desistir da resposta
    async fechar()             opcional: chamado ao desligar
    pista                      opcional: (impressão, posição, velocidade) quando reconheceu um som que ainda não tem nome
"""
import asyncio
import logging
import time
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class Som:
    amostras: object      # float32, mono
    taxa: int             # amostras por segundo
    comeco: float         # hora em que a primeira amostra foi ouvida


@dataclass
class Resultado:
    quem: str
    posicao: float                  # ponto da música no começo do som
    velocidade: float = 1.0
    musica_id: int | None = None    # quando já está no nosso banco
    titulo: str | None = None
    artista: str | None = None
    disco: str | None = None
    ano: int | None = None
    isrc: str | None = None
    capa_url: str | None = None
    impressao: int | None = None    # o som aprendido que respondeu, quando foi a biblioteca


class EmPausa(Exception):
    """O serviço pediu para esperar. Não é defeito: ele volta sozinho."""

    def __init__(self, segundos, motivo=""):
        super().__init__(motivo or f"em pausa por {segundos:.0f} s")
        self.segundos = segundos


class Servicos:
    def __init__(self, disponiveis, ordem, limite=30.0, relogio=time.time, chaves=None):
        """chaves: diz quais o dono desligou (servidor/chaves.py)."""
        por_nome = {s.nome: s for s in disponiveis}
        self.todos, self.chaves = [por_nome[n] for n in ordem if n in por_nome], chaves
        self.faltando = [n for n in ordem if n not in por_nome]
        self.limite, self.relogio = limite, relogio
        # sobre a última consulta sem resposta:
        self.todos_responderam = False   # todos disseram "não sei"
        self.nao_sabem = set()           # quem disse "não sei"
        self.pista = None                # som sem nome que já tocou aqui: (impressão, posição, velocidade)
        self.volta_em = None             # hora em que fica livre quem funciona e só está no intervalo entre consultas
        self._estado = {s.nome: dict(estado="ok", desde=relogio(), ate=0.0, vez=0.0, motivo="") for s in self.todos}

    @property
    def lista(self):
        """Os que estão ligados, na ordem."""
        return [s for s in self.todos if not self.chaves or self.chaves.ligado(s.nome)]

    def _muda(self, nome, estado, motivo="", ate=0.0):
        e = self._estado[nome]
        if e["estado"] != estado:
            e["desde"] = self.relogio()
        e.update(estado=estado, motivo=motivo, ate=ate)

    def _livre(self, s):
        e = self._estado[s.nome]
        return max(e["ate"], e["vez"]) <= self.relogio()

    def adiantar(self):
        """O dono pediu para ouvir de novo: ninguém espera o intervalo entre consultas. Quem está em pausa ou com defeito continua como está."""
        for e in self._estado.values():
            e["vez"] = 0.0

    def pronto(self):
        """Há algum serviço que possa ser consultado agora?"""
        return any(self._livre(s) for s in self.lista)

    async def reconhecer(self, som, recusa=None):
        """O primeiro que souber responde. Um serviço com defeito não derruba os outros.
        recusa: função que diz se um Resultado é uma música que o dono já recusou. Vale como "não sei", e o seguinte é consultado."""
        self.todos_responderam, self.nao_sabem, self.volta_em, self.pista = False, set(), None, None
        lista = self.lista      # o dono pode mexer nas chaves enquanto a resposta vem
        for s in lista:
            if not self._livre(s):
                e = self._estado[s.nome]
                if e["estado"] == "ok":
                    self.volta_em = min(e["vez"], self.volta_em or e["vez"])
                continue
            self._estado[s.nome]["vez"] = self.relogio() + getattr(s, "ritmo", 0)
            try:
                r = await asyncio.wait_for(s.reconhecer(som), getattr(s, "limite", self.limite))
            except EmPausa as p:
                self._muda(s.nome, "pausa", str(p), self.relogio() + p.segundos)
            except Exception as erro:
                log.warning("%s falhou: %r", s.nome, erro)
                self._muda(s.nome, "falha", repr(erro))
            else:
                self._muda(s.nome, "ok")
                if r is not None and not (recusa and recusa(r)):
                    return r
                self.nao_sabem.add(s.nome)
                self.pista = getattr(s, "pista", None) or self.pista
        self.todos_responderam = bool(lista) and len(self.nao_sabem) == len(lista)
        return None

    async def consultar(self, nome, som):
        """Pergunta a um só, fora da vez da escuta. (respondeu, Resultado ou None)."""
        s = next((s for s in self.lista if s.nome == nome), None)
        if s is None or not self._livre(s):
            return False, None
        so_ele = Servicos([s], [nome], self.limite, self.relogio)
        so_ele._estado = self._estado
        r = await so_ele.reconhecer(som)
        return bool(r) or nome in so_ele.nao_sabem, r

    async def fechar(self):
        for s in self.todos:
            if hasattr(s, "fechar"):
                await s.fechar()

    def saude(self):
        vivos = [{"nome": s.nome, "ordem": n, "estado": e["estado"], "desde": e["desde"], "motivo": e["motivo"]}
                 for n, s in enumerate(self.todos, 1) for e in [self._estado[s.nome]]]
        return vivos + [{"nome": n, "ordem": None, "estado": "nao_instalado", "desde": None, "motivo": ""} for n in self.faltando]
