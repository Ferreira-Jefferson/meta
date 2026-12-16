"""Base das estratégias da pesquisa: impõe o desenho de execução real e a janela de operação.

Toda estratégia da pesquisa herda de `EstrategiaPesquisa` e implementa só `decidir()`. A base garante,
para qualquer ideia, sem a estratégia poder esquecer:
  - entrada só por ordem-limite com prazo (`self.limite(...)`); `Enter` a mercado é recusado;
  - stop obrigatório; alvo, quando houver, é ordem-limite real (fatia de 1, sem prazo) e tem >= 2 ticks;
  - níveis ancorados no preço realmente preenchido;
  - novas entradas só entre `hora_primeira_entrada` e `hora_ultima_entrada` (BRT); o motor zera às 18:20;
  - stop diário: perdeu `stop_diario_pct` do caixa do início do dia, não entra mais naquele dia;
  - nada opera antes de `inicio_operacao` (as sessões de aquecimento só alimentam indicadores);
  - REGRA DE RISCO DO DONO (15/12/2026): margem de no máximo 10% do caixa (1 contrato com R$ 1.000,
    2 a partir de R$ 2.000; sempre no mínimo 1 enquanto houver margem) E perda no stop de no máximo 10% do
    caixa; se nem 1 contrato cabe na perda, a entrada não é feita. Nunca acima da escada do motor;
  - posição aberta por no máximo `max_minutos` (padrão 60, PARÂMETRO: a estratégia pode mudar se a tese
    justificar): passou disso, sai a mercado na barra seguinte.

O que a estratégia recebe em `decidir(brt, bar, posicoes)`:
  brt            horário de Brasília da barra que acabou de fechar
  bar            Bar(ts, open, high, low, close, volume)
  posicoes       posições abertas (no máximo 1)
  self.dia       barras do pregão de hoje até agora (DataFrame: open high low close volume, índice BRT)
  self.diarias   barras diárias das sessões anteriores (DataFrame, mais antiga primeiro, até 60)
  self.caixa     caixa realizado atual (R$)
  self.pode_entrar  False fora da janela, no aquecimento ou depois do stop diário. Entradas emitidas
                 com ele False são descartadas pela base: confira-o ANTES de marcar estado de "já entrei".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time

import pandas as pd

from pesquisa import dados  # noqa: F401  (põe src/ no sys.path)
from strategy.daytrade.base import (Bar, Enter, EnterLimit, Exit, IntradayStrategy,  # noqa: E402
                                    contracts_from_capital_escada, contracts_from_capital_operacional, no_tick)

BRT = pd.Timedelta(hours=3)
SEM_PRAZO = 10 ** 9
TICK = 5.0
ALVO_MIN_TICKS = 2
REGRA = "v2: margem e perda <= 10% do caixa, posição <= max_minutos (padrão 60)"
MARGEM = 100.0
PONTO = 0.20
RISCO_MAX = 0.10


@dataclass
class EstrategiaPesquisa(IntradayStrategy):
    name: str = "pesquisa"
    version: str = "1"
    symbol: str = "WIN@"
    target_fills_as_maker: bool = True
    anchor_exits_at_fill: bool = True
    feed_kind: str = "m1"
    is_futuro: bool = True
    quantity_e_unidade: bool = False
    max_minutos: int = 60
    tick_size: float = TICK
    inicio_operacao: date | None = None
    hora_primeira_entrada: time = time(9, 5)
    hora_ultima_entrada: time = time(17, 30)
    stop_diario_pct: float = 0.10
    ttl_entrada: int = 10

    _linhas: list = field(default_factory=list, init=False, repr=False)
    _diarias: list = field(default_factory=list, init=False, repr=False)
    _caixa_dia: float | None = field(default=None, init=False, repr=False)
    caixa: float = field(default=0.0, init=False, repr=False)
    pode_entrar: bool = field(default=False, init=False, repr=False)
    stops_iniciais: dict = field(default_factory=dict, init=False, repr=False)

    # ------------------------------------------------------------------ para a estratégia
    def decidir(self, brt: pd.Timestamp, bar: Bar, posicoes: list) -> list:
        raise NotImplementedError

    def inicio_do_dia(self, data: date) -> None:
        """Opcional: zere aqui o estado do pregão."""

    @property
    def dia(self) -> pd.DataFrame:
        return pd.DataFrame(self._linhas, columns=["ts", "open", "high", "low", "close", "volume"]).set_index("ts")

    @property
    def diarias(self) -> pd.DataFrame:
        return pd.DataFrame([(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in self._diarias],
                            columns=["ts", "open", "high", "low", "close", "volume"]).set_index("ts")

    def contratos(self, stop_pts: float) -> int:
        """Contratos pela regra de risco do dono: margem e perda no stop <= 10% do caixa."""
        c = self.caixa
        if c < MARGEM:
            return 0
        q = max(1, int(RISCO_MAX * c // MARGEM))
        teto = min(contracts_from_capital_operacional(c, MARGEM, hard_cap=15),
                   contracts_from_capital_escada(c, MARGEM, hard_cap=15) or 1)
        q = min(q, teto)
        perda = stop_pts * PONTO + self.tick_size * PONTO + 0.5   # stop + 1 tick de derrapagem + taxa
        while q > 0 and q * perda > RISCO_MAX * c:
            q -= 1
        return q

    def limite(self, lado: str, preco: float, stop_pts: float, alvo_pts: float | None = None,
               ttl: int | None = None, motivo: str = "") -> EnterLimit | None:
        """Ordem-limite de entrada em `preco` com stop a `stop_pts` e alvo a `alvo_pts` (pontos).
        Devolve None quando a regra de risco não permite nem 1 contrato (a base descarta o None)."""
        q = self.contratos(stop_pts)
        if q == 0:
            return None
        s = 1 if lado == "long" else -1
        px = no_tick(preco, self.tick_size)
        stop = no_tick(px - s * stop_pts, self.tick_size)
        alvo = None
        if alvo_pts is not None:
            alvo_pts = max(alvo_pts, ALVO_MIN_TICKS * self.tick_size)
            alvo = no_tick(px + s * alvo_pts, self.tick_size)
        return EnterLimit(side=lado, limit_price=px, initial_stop=stop, initial_target=alvo, quantity=q,
                          ttl_bars=ttl or self.ttl_entrada, reason=motivo or self.name,
                          exit_split_unit=(1 if alvo is not None else None),
                          exit_ttl_bars=(SEM_PRAZO if alvo is not None else None))

    # ------------------------------------------------------------------ ganchos do motor
    def on_session_start(self, session_date):
        self._linhas = []
        self._caixa_dia = None
        self.inicio_do_dia(session_date)

    def on_capital_update(self, cash_brl):
        self.caixa = cash_brl
        if self._caixa_dia is None:
            self._caixa_dia = cash_brl

    def seed_daily_volatility(self, previous_daily_bars):
        self._diarias = list(previous_daily_bars)

    def on_bar(self, ts, bar, positions, session_pnl_brl):
        brt = ts - BRT
        self._linhas.append((brt, bar.open, bar.high, bar.low, bar.close, bar.volume))
        for p in positions:
            self.stops_iniciais.setdefault(p.entry_ts, (p.side, p.current_stop))
        pode = (self.inicio_operacao is None or brt.date() >= self.inicio_operacao) \
            and self.hora_primeira_entrada <= brt.time() < self.hora_ultima_entrada \
            and not (self._caixa_dia and session_pnl_brl <= -self.stop_diario_pct * self._caixa_dia)
        self.pode_entrar = pode
        acoes = [a for a in (self.decidir(brt, bar, positions) or []) if a is not None]
        if positions and any(brt - (p.entry_ts - BRT) >= pd.Timedelta(minutes=self.max_minutos - 1)
                             for p in positions):
            return [Exit(reason="tempo_max")]
        saida = []
        for a in acoes:
            if isinstance(a, Enter):
                raise TypeError(f"{self.name}: entrada a mercado é proibida; use self.limite(...)")
            if isinstance(a, EnterLimit):
                if a.initial_stop is None:
                    raise ValueError(f"{self.name}: entrada sem stop")
                if not pode:
                    continue
            saida.append(a)
        return saida

    # pesquisa: 1 posição por vez, sem escala de volume da janela anterior
    def seed_volume_window(self, previous_session_tail):
        return None
