"""Diz se uma letra é em português, que não precisa de tradução. Conta palavras comuns que só existem num dos lados."""
import re

NOSSAS = set("""não nao você voce vocês eu ele ela eles elas nós meu minha seu sua dele dela uma um uns umas o os ao aos do dos da das no nos na nas pelo pela
em com sem mais mas muito muita bem quem quando onde como porque pra pro pras pros é são foi era ser estou tô tá está vou vai vem tem tenho quer quero sei
fazer faz já só também até isso isto esse essa este esta aqui ali lá então agora hoje ontem amanhã nada tudo todo toda coração mundo vida gente deixa""".split())
DE_FORA = set("""the and you i i'm it's don't my your me we they she he is are was of to in on for with that this what all be have will can not
el los las y yo tú mi es una pero muy con sin por qué cuando donde soy estoy está más nada todo quiero hay lo le del al
le les et je tu il elle nous vous est pas une des du dans pour avec sur qui moi toi mon ton
ich du und der die das ist nicht ein eine mit auf wir sie mein dein
il di che non sono è un per con mio tuo gli della""".split())
SO_NOSSAS, SO_DE_FORA = NOSSAS - DE_FORA, DE_FORA - NOSSAS


def e_portugues(versos):
    palavras = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", " ".join(versos).lower().replace("’", "'"))
    nossas, de_fora = (sum(p in lista for p in palavras) for lista in (SO_NOSSAS, SO_DE_FORA))
    nossas += sum("ã" in p or "õ" in p for p in palavras)
    return nossas > 1.5 * de_fora and nossas >= 0.08 * len(palavras) > 0
