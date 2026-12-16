"""Exaustão / clímax de volume: entra contra a barra de capitulação, stop além do extremo dela."""
from dataclasses import dataclass, field
from datetime import time
from statistics import median

from pesquisa.base import EstrategiaPesquisa

TESE = (
    "Depois de um movimento esticado (>= estica_pts em 15 min), uma barra de volume anômalo (>= k vezes a "
    "mediana das barras do dia) com range grande e pavio de rejeição no extremo é o clímax: stops do lado "
    "perdedor e vendas/compras forçadas (capitulação, margem) são executados de uma vez e o lado agressor "
    "se esgota naquele extremo; o pavio mostra que o passivo absorveu o fluxo. Quem vendeu o fundo / "
    "comprou o topo por obrigação é a contraparte que perde. Entrada por limite contra o movimento no "
    "fechamento (ou meio) da barra de clímax; stop 2 ticks além do extremo dela (piso 95 pts, sem entrada "
    "se passar de 245); alvo >= 2x o stop. A 1ª barra do dia e as barras 09:55-10:05 (abertura do à vista) "
    "têm volume estrutural: não contam como clímax e saem da mediana; exige 20 barras de histórico no dia."
)

JANELA_ESTICA = 15
STOP_MIN, STOP_MAX = 95.0, 245.0


@dataclass
class Estrategia(EstrategiaPesquisa):
    name: str = "climax_volume"
    k: float = 4.0               # volume >= k x mediana do dia
    range_mult: float = 1.5      # range >= range_mult x mediana dos ranges do dia
    pavio_frac: float = 0.30     # pavio de rejeição >= fração do range
    estica_pts: float = 250.0    # deslocamento em 15 barras até o extremo do clímax
    entrada: str = "close"       # "close" ou "meio" (meio do range da barra)
    alvo_mult: float = 2.0
    _vols: list = field(default_factory=list, init=False)
    _rngs: list = field(default_factory=list, init=False)
    _hi: list = field(default_factory=list, init=False)
    _lo: list = field(default_factory=list, init=False)
    _n: int = field(default=0, init=False)
    _livre_em: int = field(default=0, init=False)

    def inicio_do_dia(self, data):
        self._vols, self._rngs, self._hi, self._lo = [], [], [], []
        self._n, self._livre_em = 0, 0

    @staticmethod
    def _estrutural(t: time) -> bool:
        return t < time(9, 1) or time(9, 55) <= t <= time(10, 5)

    def decidir(self, brt, bar, posicoes):
        self._n += 1
        t = brt.time()
        rng = bar.high - bar.low
        sinal = None
        if (not posicoes and self.pode_entrar and self._n >= self._livre_em
                and not self._estrutural(t) and len(self._vols) >= 20 and rng > 0):
            mv, mr = median(self._vols), median(self._rngs)
            if mv > 0 and bar.volume >= self.k * mv and rng >= self.range_mult * mr:
                pav_inf = min(bar.open, bar.close) - bar.low
                pav_sup = bar.high - max(bar.open, bar.close)
                hi_prev = max(self._hi[-JANELA_ESTICA:])
                lo_prev = min(self._lo[-JANELA_ESTICA:])
                px = bar.close if self.entrada == "close" else (bar.high + bar.low) / 2
                # clímax vendedor: caiu esticado até a mínima e rejeitou embaixo -> compra
                if hi_prev - bar.low >= self.estica_pts and pav_inf >= self.pavio_frac * rng:
                    sinal = ("long", px, px - bar.low + 2 * self.tick_size)
                # clímax comprador: subiu esticado até a máxima e rejeitou em cima -> venda
                elif bar.high - lo_prev >= self.estica_pts and pav_sup >= self.pavio_frac * rng:
                    sinal = ("short", px, bar.high - px + 2 * self.tick_size)
        if not self._estrutural(t):
            self._vols.append(bar.volume)
            self._rngs.append(rng)
        self._hi.append(bar.high)
        self._lo.append(bar.low)
        if sinal is None:
            return []
        lado, px, stop = sinal
        stop = max(stop, STOP_MIN)
        if stop > STOP_MAX:
            return []
        ordem = self.limite(lado, px, stop, self.alvo_mult * stop, motivo=f"climax_{lado}")
        if ordem is not None:
            self._livre_em = self._n + self.ttl_entrada
        return [ordem]


VARIANTES = {
    "a": {},
    "b": {"entrada": "meio"},
    "c": {"alvo_mult": 3.0},
    "d": {"k": 3.0},
}
