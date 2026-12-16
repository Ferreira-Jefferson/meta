"""Reversão à VWAP, v2: mesma regra da v1, sem a 1ª hora pós-10h (onde as 4 variantes da v1 perderam)."""
from dataclasses import dataclass
from datetime import time

from pesquisa.estrategias.vwap_reversao import Estrategia as _V1

TESE = ("Mesma tese da vwap_reversao. A v1 mostrou que as entradas das 10h perderam nas 4 variantes "
        "(-R$580 a -R$1.200) e as das 12h ganharam nas 4 (n pequeno): às 10h a VWAP ainda carrega poucos "
        "minutos e o afastamento é tendência do dia nascendo, não exagero. v2 só opera 11:30-15:30, quando "
        "a VWAP já é o benchmark consolidado e o fluxo de abertura acabou. Hipótese escolhida DEPOIS de ver "
        "a v1: é pós-hoc, precisa do OOS para valer qualquer coisa.")


@dataclass
class Estrategia(_V1):
    name: str = "vwap_reversao_v2"
    de: time = time(11, 30)
    ate: time = time(15, 30)


VARIANTES = {
    "a": {},
    "b": {"k": 2.5},
    "c": {"max_inclinacao_frac_atr": 0.10},
}
