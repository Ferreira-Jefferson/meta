"""Abertura do à vista às 10:00: reteste da borda da faixa 10:00-10:XX."""
from dataclasses import dataclass, field
from datetime import time

from pesquisa.base import EstrategiaPesquisa

TESE = ("O WIN negocia desde 09:00, mas as ações do Ibovespa só abrem às 10:00 (leilão do à vista). "
        "Nesse instante entra o fluxo de arbitragem índice x ações e o volume do à vista: a faixa dos "
        "primeiros minutos depois das 10:00 é onde esse fluxo novo descobre preço. Um FECHAMENTO de M1 fora "
        "da faixa mostra o lado em que o fluxo institucional (arbitradores, fundos executando na abertura) "
        "está desequilibrado; quem ficou do lado errado da faixa e os rompedores atrasados defendem a borda "
        "rompida no reteste. Entrada por limite NA borda rompida (prazo 15 min, sinal até 11:30, 1 tentativa "
        "por dia), stop curto fixo dentro da faixa (rompimento que volta além disso falhou), alvo >= 2x stop "
        "para pegar a perna direcional da manhã; posição <= 60 min.")


@dataclass
class Estrategia(EstrategiaPesquisa):
    name: str = "avista_faixa10h"
    faixa_min: int = 15          # minutos da faixa a partir das 10:00
    stop_pts: float = 150.0
    alvo_mult: float = 2.0
    ate: time = time(11, 30)
    ttl_entrada: int = 15
    _hi: float | None = field(default=None, init=False)
    _lo: float | None = field(default=None, init=False)
    _pronta: bool = field(default=False, init=False)
    _armado: bool = field(default=False, init=False)

    def inicio_do_dia(self, data):
        self._hi = self._lo = None
        self._pronta = self._armado = False

    def decidir(self, brt, bar, posicoes):
        t = brt.time()
        m = (brt.hour - 10) * 60 + brt.minute      # minutos desde 10:00 (abertura da barra)
        if 0 <= m < self.faixa_min:
            self._hi = bar.high if self._hi is None else max(self._hi, bar.high)
            self._lo = bar.low if self._lo is None else min(self._lo, bar.low)
            if m == self.faixa_min - 1:
                self._pronta = True
            return []
        if posicoes or not self._pronta or self._armado or not self.pode_entrar or t >= self.ate:
            return []
        alvo = self.alvo_mult * self.stop_pts
        if bar.close > self._hi:
            o = self.limite("long", self._hi, self.stop_pts, alvo, motivo="avista_long")
            if o is not None:
                self._armado = True
            return [o]
        if bar.close < self._lo:
            o = self.limite("short", self._lo, self.stop_pts, alvo, motivo="avista_short")
            if o is not None:
                self._armado = True
            return [o]
        return []


VARIANTES = {
    "a": {},                                           # faixa 15 min, stop 150, alvo 300
    "b": {"alvo_mult": 3.0},                           # faixa 15 min, stop 150, alvo 450
    "c": {"faixa_min": 5},                             # faixa 5 min,  stop 150, alvo 300
    "d": {"stop_pts": 240.0},                          # faixa 15 min, stop 240, alvo 480
}
