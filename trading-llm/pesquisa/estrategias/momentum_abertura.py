"""Continuação do primeiro movimento do dia (candidata mais forte da pesquisa anterior do WIN)."""
from dataclasses import dataclass, field
from datetime import time

from pesquisa.base import EstrategiaPesquisa
from strategy.daytrade.base import AdjustStop

TESE = ("O primeiro deslocamento de N pontos a partir da abertura, até as 11h, define o lado do dia. "
        "Entra por limite no nível rompido, stop móvel à distância fixa, sem alvo; zera às 18:20.")


@dataclass
class Estrategia(EstrategiaPesquisa):
    name: str = "momentum_abertura"
    gatilho_pts: float = 100.0
    stop_pts: float = 450.0
    ate: time = time(11, 0)
    _abertura: float | None = field(default=None, init=False)
    _armado: bool = field(default=False, init=False)
    _melhor: float | None = field(default=None, init=False)

    def inicio_do_dia(self, data):
        self._abertura, self._armado, self._melhor = None, False, None

    def decidir(self, brt, bar, posicoes):
        if self._abertura is None:
            self._abertura = bar.open
        if posicoes:
            p = posicoes[0]
            if p.side == "long":
                self._melhor = max(self._melhor or bar.high, bar.high)
                novo = self._melhor - self.stop_pts
                return [AdjustStop(new_stop=novo)] if novo > p.current_stop else []
            self._melhor = min(self._melhor or bar.low, bar.low)
            novo = self._melhor + self.stop_pts
            return [AdjustStop(new_stop=novo)] if novo < p.current_stop else []
        if self._armado or not self.pode_entrar or brt.time() >= self.ate:
            return []
        if bar.high >= self._abertura + self.gatilho_pts:
            self._armado = True
            return [self.limite("long", self._abertura + self.gatilho_pts, self.stop_pts, motivo="mom_long")]
        if bar.low <= self._abertura - self.gatilho_pts:
            self._armado = True
            return [self.limite("short", self._abertura - self.gatilho_pts, self.stop_pts, motivo="mom_short")]
        return []


VARIANTES = {"a": {}, "b": {"gatilho_pts": 200.0}, "c": {"stop_pts": 300.0}}
