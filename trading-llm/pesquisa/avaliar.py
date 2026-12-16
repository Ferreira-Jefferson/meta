"""Roda uma estratégia num bloco de 2025 pelo motor intraday do projeto e devolve o painel de métricas.

Premissas (fixas, valem para toda estratégia da pesquisa):
  - capital inicial R$ 1.000 no 1º pregão do bloco, sem aporte; contratos pela escada de risco do caixa;
  - custos pelo `config_for` do WIN@: R$ 0,50 por contrato ida+volta, 1 tick de derrapagem no stop,
    na zeragem e em `Exit` (o Simulador.mqh sorteia em média ~0,5 tick, então 1 tick é a favor da prudência);
  - minuto ambíguo (stop e alvo na mesma barra) conta como STOP;
  - fila na frente das ordens-limite = `fila_mult` × volume M1 típico do IS (premissa de sensibilidade:
    o WIN não tem calibração de fila contra extrato em backtest/intraday/fidelidade.py);
  - CORREÇÃO DA BARRA DO PREENCHIMENTO: o motor só confere o stop a partir da barra SEGUINTE ao fill.
    Para uma limite de compra com stop abaixo, se a mínima da barra do fill chegou ao stop, o preço passou
    pela limite antes de chegar ao stop, então o stop foi atingido com certeza. Esses trades são
    refeitos aqui como saída no stop (com 1 tick de derrapagem). O caixa usado pelo motor para dimensionar
    os trades seguintes não é refeito; a contagem de correções sai no resultado para ser vigiada.
"""
from __future__ import annotations

import dataclasses
import math
from datetime import date

import numpy as np
import pandas as pd

from pesquisa import dados  # noqa: F401  (põe src/ no sys.path)
from backtest.intraday.engine import run_intraday_backtest  # noqa: E402
from backtest.intraday.profiles import config_for, profile_for  # noqa: E402
from pesquisa.base import REGRA  # noqa: E402

CAPITAL = 1000.0
BRT = dados.BRT
DIAS_SEMANA = ["seg", "ter", "qua", "qui", "sex"]


def _config(fila_mult: float, slip_ticks: float):
    q = fila_mult * dados.volume_tipico_is()
    cfg = config_for(profile_for("WIN@"), trade_tick_value=0.2, trade_tick_size=1.0, initial_capital=CAPITAL,
                     target_fills_as_maker=True, limit_fill_capped_by_volume=True, anchor_exits_at_fill=True,
                     queue_ahead_qty=q, exit_queue_ahead_qty=q)
    if slip_ticks != cfg.costs.slippage_ticks:
        cfg = dataclasses.replace(cfg, costs=dataclasses.replace(cfg.costs, slippage_ticks=slip_ticks))
    return cfg


def _corrige(trades, est, barras, cfg):
    """Refaz como stop os trades cuja barra do preenchimento já atingiu o stop. Devolve (pnls, n_corrigidos)."""
    pnls, n = [], 0
    tick, slip = cfg.costs.tick_size, cfg.costs.slippage_ticks
    for t in trades:
        pnl = t.pnl_brl
        info = est.stops_iniciais.get(t.entry_ts)
        if info and t.entry_ts in barras.index and t.exit_ts != t.entry_ts:
            lado, stop = info
            b = barras.loc[t.entry_ts]
            if stop is not None and ((lado == "long" and b.low <= stop) or (lado == "short" and b.high >= stop)):
                saida = stop - slip * tick if lado == "long" else stop + slip * tick
                pts = (saida - t.entry_price) if lado == "long" else (t.entry_price - saida)
                novo = pts * t.point_value_brl * t.quantity - t.fees_total
                if novo < pnl:
                    pnl, n = novo, n + 1
        pnls.append(pnl)
    return pnls, n


def _p_bootstrap(diario: np.ndarray, n: int = 4000, semente: int = 7) -> float:
    """P(média diária <= 0) por reamostragem de dias (uma cauda)."""
    if len(diario) < 5 or diario.std() == 0:
        return 1.0
    rng = np.random.default_rng(semente)
    medias = rng.choice(diario, size=(n, len(diario)), replace=True).mean(axis=1)
    return float((medias <= 0).mean())


def operacoes(pnls: list[float], trades) -> pd.DataFrame:
    """Uma linha por OPERAÇÃO: as fatias de saída da mesma entrada (alvo fatiado, 1 contrato por fatia)
    são somadas. Sem isso, 2 contratos viram 2 "trades" e inflam contagem e acerto."""
    t = pd.DataFrame({"pnl": pnls,
                      "entrada": [x.entry_ts - BRT for x in trades],
                      "lado": [x.side for x in trades],
                      "qtd": [x.quantity for x in trades],
                      "saida": [str(x.exit_detail or x.exit_reason).split(".")[-1].lower() for x in trades],
                      "fim": [x.exit_ts for x in trades]})
    if t.empty:
        return t
    t = t.sort_values(["entrada", "fim"])
    return t.groupby(["entrada", "lado"], as_index=False).agg(
        pnl=("pnl", "sum"), qtd=("qtd", "sum"), saida=("saida", "last"))


def metricas(pnls: list[float], trades, datas: list[date]) -> dict:
    t = operacoes(pnls, trades)
    diario = t.groupby(t["entrada"].dt.date)["pnl"].sum().reindex(datas, fill_value=0.0) if len(t) else \
        pd.Series(0.0, index=datas)
    eq = CAPITAL + np.cumsum(np.r_[0.0, t["pnl"].to_numpy()])
    pico = np.maximum.accumulate(eq)
    dd_rs = float((eq - pico).min())
    dd_pct = float(((eq - pico) / pico).min() * 100)
    liq = float(t["pnl"].sum())
    ganhos, perdas = t.loc[t.pnl > 0, "pnl"], -t.loc[t.pnl < 0, "pnl"]
    mensal = diario.groupby(pd.to_datetime(pd.Series(diario.index)).dt.to_period("M").values).sum()
    d = diario.to_numpy()
    be = float(perdas.mean() / (ganhos.mean() + perdas.mean()) * 100) if len(ganhos) and len(perdas) else None
    m = {
        "capital_final": round(CAPITAL + liq, 2),
        "liquido": round(liq, 2),
        "retorno_pct": round(liq / CAPITAL * 100, 2),
        "maxdd_rs": round(dd_rs, 2),
        "maxdd_pct": round(abs(dd_pct), 2),
        "lucro_dd": round(liq / abs(dd_rs), 2) if dd_rs < 0 else None,
        "fator_lucro": round(float(ganhos.sum() / perdas.sum()), 2) if perdas.sum() > 0 else None,
        "win_pct": round(float((t.pnl > 0).mean() * 100), 1) if len(t) else None,
        "breakeven_pct": round(be, 1) if be is not None else None,
        "trades": int(len(t)),
        "pregoes": len(datas),
        "sem_trade": int((diario == 0).sum()),
        "meses_pos_pct": round(float((mensal > 0).mean() * 100), 1) if len(mensal) else None,
        "pior_mes": round(float(mensal.min()), 2) if len(mensal) else None,
        "pior_dia": round(float(d.min()), 2),
        "dias_abaixo_100": int((d < -100).sum()),
        "sharpe_anual": round(float(d.mean() / d.std(ddof=1) * math.sqrt(252)), 2) if d.std(ddof=1) > 0 else None,
        "p_dia": round(_p_bootstrap(d), 4),
        "media_trade": round(float(t.pnl.mean()), 2) if len(t) else None,
        "contratos_max": int(t.qtd.max()) if len(t) else 0,
    }
    if len(t):
        g = lambda chave: {str(k): {"n": int(len(v)), "rs": round(float(v.sum()), 2),
                                    "win": round(float((v > 0).mean() * 100), 1)}
                           for k, v in t.groupby(chave)["pnl"]}
        m["por_dia_semana"] = g(t["entrada"].dt.dayofweek.map(lambda i: DIAS_SEMANA[i]))
        m["por_hora"] = g(t["entrada"].dt.hour.map(lambda h: f"{h:02d}h"))
        m["por_lado"] = g(t["lado"])
        m["por_saida"] = g(t["saida"])
    return m


def dias_extremos(barras: pd.DataFrame, datas: list[date], mult: float = 2.5) -> set:
    """Pregões fora da curva, por regra objetiva (nunca a dedo): range do dia > `mult` × mediana do range
    dos 20 pregões anteriores. Eleição, crise, circuit breaker caem aqui sem precisar nomear o evento."""
    d = barras.groupby(barras.index.date).agg(h=("high", "max"), l=("low", "min"))
    rng = d["h"] - d["l"]
    ref = rng.shift(1).rolling(20, min_periods=10).median()
    return {x for x in datas if x in rng.index and pd.notna(ref.get(x)) and rng[x] > mult * ref[x]}


def robustez(diario: pd.Series, extremos: set) -> dict:
    """Resultado sem os dias extremos do mercado e sem os 3 melhores/3 piores dias da própria estratégia."""
    normais = diario[[d not in extremos for d in diario.index]]
    ordenado = diario.sort_values()
    aparado = ordenado.iloc[3:-3] if len(ordenado) > 6 else ordenado.iloc[0:0]
    return {"dias_extremos": len(extremos), "liquido_dias_normais": round(float(normais.sum()), 2),
            "liquido_aparado": round(float(aparado.sum()), 2),
            "p_dias_normais": round(_p_bootstrap(normais.to_numpy()), 4)}


def rodar(classe, params: dict, bloco: str, fila_mult: float = 1.0, slip_ticks: float = 1.0) -> dict:
    barras, datas = dados.janela(bloco)
    cfg = _config(fila_mult, slip_ticks)
    est = classe(inicio_operacao=datas[0], **params)
    res = run_intraday_backtest(barras, est, cfg)
    dentro = set(datas)
    trades = [t for t in res.trades if (t.entry_ts - BRT).date() in dentro]
    pnls, n_corr = _corrige(trades, est, barras, cfg)
    m = metricas(pnls, trades, datas)
    t = operacoes(pnls, trades)
    diario = t.groupby(t["entrada"].dt.date)["pnl"].sum().reindex(datas, fill_value=0.0) if len(t) else \
        pd.Series(0.0, index=datas)
    m.update(robustez(diario, dias_extremos(barras, datas)))
    m.update({"regra": REGRA, "correcoes_barra_fill": n_corr, "zerado": res.wiped_out_at is not None,
              "recusadas_capital": int(getattr(res, "ordens_recusadas_por_capital", 0) or 0),
              "fila_qtd": round(cfg.queue_ahead_qty, 0), "fila_mult": fila_mult, "slip_ticks": slip_ticks})
    return m
