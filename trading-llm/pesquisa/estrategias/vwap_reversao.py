"""Reversão à VWAP intradiária: afastamento de k desvios volume-ponderados volta para a VWAP."""
from dataclasses import dataclass, field
from datetime import time
import math

from pesquisa.base import EstrategiaPesquisa

TESE = ("A VWAP do dia é o preço de referência das mesas que executam por algoritmo (VWAP/TWAP) e o "
        "benchmark contra o qual elas são medidas. Um afastamento de k desvios volume-ponderados da VWAP "
        "costuma ser fluxo agressivo de curto prazo (stop em cascata, ordem grande varrendo o livro) que "
        "esgota a liquidez de um lado; quem executa contra o benchmark passa a ter vantagem em vender acima "
        "/ comprar abaixo da VWAP, e o preço volta. Entra por limite PARADA na banda (vwap ± k·σ, com piso "
        "em fração do range diário médio), alvo na VWAP do momento da ordem, stop a m vezes a distância "
        "até a VWAP. Só 10:00-16:00 (VWAP já formada), no máximo 2 entradas por dia. Quem perde: o "
        "agressor que compra o topo do esticamento.")


@dataclass
class Estrategia(EstrategiaPesquisa):
    name: str = "vwap_reversao"
    k: float = 2.0                 # banda em desvios volume-ponderados
    piso_frac_atr: float = 0.15    # distância mínima até a VWAP, em fração do range diário médio
    stop_mult: float = 1.0         # stop = stop_mult × distância até a VWAP
    stop_min: float = 200.0
    max_inclinacao_frac_atr: float | None = None  # filtro de regime: |vwap - vwap 60 barras atrás| / ATR
    max_entradas: int = 2
    de: time = time(10, 0)
    ate: time = time(16, 0)
    ttl: int = 30
    _spv: float = field(default=0.0, init=False)
    _sv: float = field(default=0.0, init=False)
    _sp2v: float = field(default=0.0, init=False)
    _hist_vwap: list = field(default_factory=list, init=False)
    _entradas: int = field(default=0, init=False)
    _em_pos: bool = field(default=False, init=False)
    _ordem: tuple | None = field(default=None, init=False)  # (lado, preço, barra emitida)
    _n: int = field(default=0, init=False)
    _atr: float | None = field(default=None, init=False)

    def inicio_do_dia(self, data):
        self._spv = self._sv = self._sp2v = 0.0
        self._hist_vwap = []
        self._entradas, self._em_pos, self._ordem, self._n = 0, False, None, 0
        d = self.diarias
        self._atr = float((d["high"] - d["low"]).tail(14).mean()) if len(d) >= 5 else None

    def decidir(self, brt, bar, posicoes):
        self._n += 1
        tp = (bar.high + bar.low + bar.close) / 3.0
        v = max(float(bar.volume), 1.0)
        self._spv += tp * v
        self._sv += v
        self._sp2v += tp * tp * v
        vwap = self._spv / self._sv
        sigma = math.sqrt(max(self._sp2v / self._sv - vwap * vwap, 0.0))
        self._hist_vwap.append(vwap)

        if posicoes:
            if not self._em_pos:
                self._em_pos = True
                self._entradas += 1
                self._ordem = None
            return []
        self._em_pos = False
        if (self._atr is None or not self.pode_entrar or self._entradas >= self.max_entradas
                or not (self.de <= brt.time() < self.ate)):
            return []
        if self.max_inclinacao_frac_atr is not None and len(self._hist_vwap) > 60:
            if abs(vwap - self._hist_vwap[-61]) > self.max_inclinacao_frac_atr * self._atr:
                self._ordem = None
                return []
        dist = max(self.k * sigma, self.piso_frac_atr * self._atr)
        lado = "short" if bar.close >= vwap else "long"
        preco = vwap + dist if lado == "short" else vwap - dist
        # preço já além da banda: ordem seria executável na hora (a mercado disfarçado) -> não entra
        if (lado == "short" and bar.close >= preco) or (lado == "long" and bar.close <= preco):
            return []
        o = self._ordem
        viva = o is not None and self._n - o[2] < self.ttl
        if viva and o[0] == lado and abs(o[1] - preco) < 25.0:
            return []
        self._ordem = (lado, preco, self._n)
        stop = max(self.stop_mult * dist, self.stop_min)
        return [self.limite(lado, preco, stop, alvo_pts=dist, ttl=self.ttl, motivo=f"vwap_{lado}")]


VARIANTES = {
    "a": {},
    "b": {"k": 2.5},
    "c": {"stop_mult": 1.5},
    "d": {"max_inclinacao_frac_atr": 0.10},
}
