"""Pullback da faixa de abertura (ORB): entra no reteste do nível rompido."""
from dataclasses import dataclass, field
from datetime import time

from pesquisa.base import EstrategiaPesquisa
from strategy.daytrade.base import AdjustStop

TESE = ("A faixa dos primeiros N minutos concentra a descoberta de preço do dia (leilão de abertura, "
        "ajuste ao overnight/dólar). Um FECHAMENTO de M1 fora dela indica fluxo direcional; os rompedores "
        "atrasados e as ordens deixadas no extremo transformam a borda rompida em suporte/resistência. "
        "Entrar por limite no reteste da borda (até 30 min de prazo, sinal até 12h, 1 tentativa/dia) "
        "compra o fluxo com stop dentro da faixa: se o preço volta para dentro além da fração definida, "
        "o rompimento falhou. Stop proporcional à faixa (mínimo 150 pts); alvo múltiplo da faixa ou "
        "stop móvel sem alvo para pegar a cauda dos dias de tendência.")


@dataclass
class Estrategia(EstrategiaPesquisa):
    name: str = "orb_pullback"
    n_min: int = 30             # minutos da faixa de abertura
    stop_frac: float = 0.5      # stop = fração da faixa a partir da borda rompida
    alvo_frac: float | None = 1.0   # alvo = múltiplo da faixa; None = sem alvo, stop móvel
    trail_frac: float = 1.0     # distância do stop móvel (fração da faixa), só sem alvo
    stop_min: float = 150.0
    faixa_min: float = 100.0
    ate: time = time(12, 0)
    ttl_entrada: int = 30
    _hi: float | None = field(default=None, init=False)
    _lo: float | None = field(default=None, init=False)
    _faixa: float | None = field(default=None, init=False)
    _armado: bool = field(default=False, init=False)
    _melhor: float | None = field(default=None, init=False)

    def inicio_do_dia(self, data):
        self._hi = self._lo = self._faixa = self._melhor = None
        self._armado = False

    def decidir(self, brt, bar, posicoes):
        if self._faixa is None:
            d = self.dia
            if len(d) < self.n_min:
                return []
            self._hi, self._lo = float(d["high"].max()), float(d["low"].min())
            self._faixa = self._hi - self._lo
            return []
        if posicoes:
            if self.alvo_frac is not None:
                return []
            p = posicoes[0]
            dist = max(self.trail_frac * self._faixa, self.stop_min)
            if p.side == "long":
                self._melhor = max(self._melhor or bar.high, bar.high)
                novo = self._melhor - dist
                return [AdjustStop(new_stop=novo)] if novo > p.current_stop else []
            self._melhor = min(self._melhor or bar.low, bar.low)
            novo = self._melhor + dist
            return [AdjustStop(new_stop=novo)] if novo < p.current_stop else []
        if self._armado or not self.pode_entrar or brt.time() >= self.ate or self._faixa < self.faixa_min:
            return []
        stop = max(self.stop_frac * self._faixa, self.stop_min)
        alvo = None if self.alvo_frac is None else self.alvo_frac * self._faixa
        if bar.close > self._hi:
            self._armado = True
            return [self.limite("long", self._hi, stop, alvo, motivo="orb_pb_long")]
        if bar.close < self._lo:
            self._armado = True
            return [self.limite("short", self._lo, stop, alvo, motivo="orb_pb_short")]
        return []


VARIANTES = {
    "a": {},                                                   # N30, stop meio da faixa, alvo 1x faixa
    "b": {"stop_frac": 1.0, "alvo_frac": 2.0},                 # N30, stop outro lado, alvo 2x faixa
    "c": {"stop_frac": 1.0, "alvo_frac": None, "trail_frac": 1.0},  # N30, sem alvo, stop móvel 1x faixa
    "d": {"n_min": 15},                                        # N15, stop meio, alvo 1x faixa
}
