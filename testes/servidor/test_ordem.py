"""Nomes pela ordem da playlist. As faixas e os horários imitam o disco da Fullheart, tocado em 27/12/2026."""
import unittest

from servidor.ordem import Achado, Toque, chave, descobrir

DURACOES = dict(A=145.0, B=116.5, C=149.9, D=136.3, E=141.1, F=156.4, G=138.8, H=59.2, I=122.4)


def ordem(nomes="ABCDEFGHI"):
    return [{"titulo": n, "artista": "X", "segundos": DURACOES[n], "chave": chave(n, "X")} for n in nomes]


def tocar(plano, folga=2.0):
    """'A' conhecida, 'b' sem nome, '.' uma pausa de 1 minuto. O número do sem nome é a posição no plano."""
    hora, saida = 1000.0, []
    for n, x in enumerate(plano):
        if x == ".":
            hora += 60
            continue
        d = DURACOES.get(x.upper(), 100.0)
        if d >= 60 or x.isupper():
            saida.append(Toque(hora, d - 1.5, chave(x, "X") if x.isupper() else None, None if x.isupper() else n))
        hora += d + folga
    return saida


class TesteOrdem(unittest.TestCase):
    def test_entre_duas_conhecidas(self):
        self.assertEqual(descobrir(ordem(), tocar("AbC")), ({1: Achado(1, None)}, {}))
        certos, palpites = descobrir(ordem(), tocar("AbcdefG"))
        self.assertEqual(({s: a.faixa for s, a in certos.items()}, palpites), ({1: 1, 2: 2, 3: 3, 4: 4, 5: 5}, {}))

    def test_de_um_lado_so_e_palpite(self):
        self.assertEqual(descobrir(ordem(), tocar("abC")), ({}, {0: Achado(0, None), 1: Achado(1, None)}))
        self.assertEqual(descobrir(ordem(), tocar("Efg")), ({}, {1: Achado(5, None), 2: Achado(6, None)}))
        self.assertEqual(descobrir(ordem(), tocar("abc")), ({}, {}))

    def test_o_resto_de_uma_que_se_conhecia_em_parte(self):
        """180 Km: a biblioteca só sabia 1 minuto dela, e o resto virou uma sem nome."""
        a, b = tocar("CD")
        resto = Toque(a.inicio + 50, 97.2, None, 7)
        self.assertEqual(descobrir(ordem(), [a, resto, b]), ({7: Achado(2, 50.0)}, {}))
        self.assertEqual(descobrir(ordem(), [a, resto]), ({}, {7: Achado(2, 50.0)}))
        self.assertEqual(descobrir(ordem(), [a, resto._replace(tocou=130.0), b]), ({}, {}))         # entra na outra
        self.assertEqual(descobrir(ordem(), [a, resto._replace(tocou=65.0), b]), ({}, {}))          # não vai até o fim dela
        self.assertEqual(descobrir(ordem(), [a._replace(tocou=50.0), resto, b]), ({}, {}))          # a conhecida já tinha parado: é outra

    def test_o_mesmo_som_em_duas_faixas(self):
        a, b, c, d = tocar("AbcD")
        self.assertEqual(descobrir(ordem(), [a, b, c._replace(sem_nome=b.sem_nome), d])[0], {})

    def test_certeza_nao_cai_por_causa_de_um_palpite(self):
        """A está duas vezes na playlist, com vizinhas do mesmo tamanho, mas só um lugar tem C logo depois."""
        lista = ordem("ABCDAFG")
        lista[5] = lista[5] | {"segundos": 116.0}
        self.assertEqual(descobrir(lista, tocar("AbC"))[0], {1: Achado(1, None)})

    def test_faixa_curta_que_nao_foi_guardada(self):
        self.assertEqual(descobrir(ordem(), tocar("FghI"))[0], {1: Achado(6, None)})

    def test_pausa_faixa_pulada_e_duracao_errada_nao_dao_nome(self):
        for plano in ("Ab.C", "A.bC", "AbD", "AcC", "AdC", "AzC", "CbA", "AbZ"):
            self.assertEqual(descobrir(ordem(), tocar(plano))[0], {}, plano)
        self.assertEqual(descobrir(ordem(), tocar("AzbC"))[0], {})

    def test_titulo_repetido_na_playlist(self):
        self.assertEqual(descobrir(ordem("ABCDEAFC"), tocar("AbC"))[0], {1: Achado(1, None)})      # só um dos jeitos encaixa
        self.assertEqual(descobrir(ordem("ABCEABC"), tocar("AbC")), ({}, {}))                      # dois jeitos: não arrisca

    def test_titulo_com_remaster_e_acento(self):
        self.assertEqual(chave("Adeus, Garagem - 2009 Remaster", "Fullheart"), chave("adeus garagem", "FULLHEART"))
        self.assertNotEqual(chave("Nat", "Fullheart"), chave("Nat", "Outra"))


if __name__ == "__main__":
    unittest.main()
