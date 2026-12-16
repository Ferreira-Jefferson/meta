"""Fechamento do gap de abertura do WIN: vende gap de alta / compra gap de baixa, alvo no fechamento de ontem."""
from dataclasses import dataclass, field
from datetime import time

from pesquisa.base import EstrategiaPesquisa

TESE = ("Fechamento do gap. O WIN abre às 9h, uma hora antes do mercado à vista: o gap é formado com o livro "
        "fino e por ordens a mercado de quem reage ao noturno (S&P, ADRs, notícia), sem o preço do à vista "
        "para ancorar. Esse desequilíbrio de abertura tende a exagerar e a liquidez que chega depois "
        "(arbitragem com o à vista, market makers) devolve parte do gap rumo ao fechamento anterior. "
        "Entrada por limite CONTRA o gap a partir das 09:05, alvo no fechamento de ontem, stop em fração do "
        "ATR diário. Gaps minúsculos (sem espaço para o alvo) e enormes (> k_max ATR: notícia/regime) ficam "
        "de fora, e o dia de rolagem do WIN$N (quarta 12-18 dos meses pares: gap artificial) é ignorado.")


def _dia_de_rolagem(d) -> bool:
    return d.month % 2 == 0 and d.weekday() == 2 and 12 <= d.day <= 18


@dataclass
class Estrategia(EstrategiaPesquisa):
    name: str = "gap_fechamento"
    k_min: float = 0.15          # gap mínimo em ATR diário
    k_max: float = 1.0           # gap máximo em ATR diário
    stop_atr: float = 0.35       # stop em ATR diário
    frac_alvo: float = 1.0       # fração do gap restante usada como alvo (1 = fechamento de ontem)
    ate: time = time(9, 30)      # último horário para armar
    ttl: int = 25
    n_atr: int = 14
    _abertura: float | None = field(default=None, init=False)
    _armado: bool = field(default=False, init=False)

    def inicio_do_dia(self, data):
        self._abertura, self._armado = None, _dia_de_rolagem(data)

    def decidir(self, brt, bar, posicoes):
        if self._abertura is None:
            self._abertura = bar.open
        if posicoes or self._armado or not self.pode_entrar or brt.time() >= self.ate:
            return []
        d = self.diarias
        if len(d) < self.n_atr:
            return []
        atr = float((d["high"] - d["low"]).iloc[-self.n_atr:].mean())
        pc = float(d["close"].iloc[-1])
        gap = self._abertura - pc
        g = abs(gap) / atr
        self._armado = True  # uma única decisão por dia, na 1ª barra liberada
        if g < self.k_min or g > self.k_max:
            return []
        px = bar.close
        resta = (px - pc) if gap > 0 else (pc - px)
        if resta < 0.10 * atr:  # gap já (quase) fechado: não há alvo
            return []
        alvo = self.frac_alvo * resta
        lado = "short" if gap > 0 else "long"
        return [self.limite(lado, px, self.stop_atr * atr, alvo, ttl=self.ttl, motivo=f"gap_{lado}")]


VARIANTES = {
    "a": {},
    "b": {"k_min": 0.30},
    "c": {"stop_atr": 0.60},
    "d": {"frac_alvo": 0.5},
}
