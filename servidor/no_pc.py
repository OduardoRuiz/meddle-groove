"""O Whisper e a pesquisa pela letra, feitos no PC do agy quando o servidor mora na TV Box, que não tem memória para eles.

Para o descobridor, é como se estivessem aqui. Com o PC desligado, a música espera na fila, com o som guardado."""
import base64

from .descobridor import Adiar

OUVIR, PROCURAR = "ouvir", "procurar"
SEM_PC = 300                          # segundos até olhar de novo se o PC ligou
DEMORA = {OUVIR: 1800, PROCURAR: 180}


class NoPC:
    def __init__(self, fila):
        self.fila = fila

    @property
    def esperando(self):
        """O PC está desligado: não é defeito, volta sozinho."""
        return not self.fila.ligado()

    def exigir(self):
        """Antes de preparar o som: com o PC desligado, seria trabalho e gasto do cartão à toa, a cada 5 minutos."""
        if self.esperando:
            raise Adiar(SEM_PC)

    async def _pedir(self, servico, dados):
        self.exigir()
        try:
            return await self.fila.pedir_ao_pc(servico, dados, DEMORA[servico])
        except TimeoutError:
            raise Adiar(SEM_PC) from None


class Transcritor(NoPC):
    async def transcrever(self, arquivos):
        self.exigir()
        r = await self._pedir(OUVIR, {"sons": [base64.b64encode(a.read_bytes()).decode() for a in arquivos]})
        if len(r) != len(arquivos):
            raise OSError("o PC não devolveu todos os pedaços")
        return [[[float(a), float(b), str(t)] for a, b, t in p] for p in r]


class Pesquisa(NoPC):
    async def procurar(self, texto):
        r = await self._pedir(PROCURAR, {"texto": texto})
        return (str(r[0]), str(r[1])) if r else None
