"""Backtester do mini índice (WIN) em candles de 1 minuto.

O backtester é o "verificador" do sistema. Ele não usa LLM.
Ele recebe uma estratégia, roda nos dados e devolve métricas honestas.

Regras do motor:
- A estratégia vê o candle t fechado e decide a posição: -1, 0 ou 1.
- O motor executa a decisão na abertura do candle t+1.
- O motor zera a posição antes do fim de cada pregão. Não há posição overnight.
- O motor cobra slippage e taxas em cada mudança de posição.
- O motor verifica se a estratégia olha o futuro (vazamento).

Formato do CSV (o mesmo do baixar_win_m1.py):
    time,open,high,low,close,tick_volume,spread,real_volume
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import NormalDist
from typing import Callable

import numpy as np
import pandas as pd

Estrategia = Callable[[pd.DataFrame], pd.Series]
_N = NormalDist()


# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------

@dataclass
class Custos:
    """Custos por contrato. Ajuste para a sua corretora."""

    valor_ponto: float = 0.20      # R$ por ponto do WIN.
    tick: float = 5.0              # Variação mínima do WIN, em pontos.
    slippage_ticks: float = 5.0    # Ticks perdidos em cada execução (por lado).
    taxa_por_lado: float = 0.50    # Emolumentos + corretagem, em R$, por lado.

    def por_contrato_por_lado(self) -> float:
        return self.slippage_ticks * self.tick * self.valor_ponto + self.taxa_por_lado


@dataclass
class Config:
    custos: Custos = field(default_factory=Custos)
    contratos: int = 1
    hora_inicio: str = "09:05"     # Antes desse horário a estratégia fica zerada.
    hora_zerar: str = "18:15"      # A partir desse horário o motor zera tudo.
    checar_vazamento: bool = True
    cortes_vazamento: int = 5      # Quantos cortes aleatórios o teste de vazamento usa.


# ---------------------------------------------------------------------------
# Dados
# ---------------------------------------------------------------------------

def carregar_csv(caminho: str) -> pd.DataFrame:
    df = pd.read_csv(caminho, parse_dates=["time"])
    df = df.sort_values("time").drop_duplicates("time").set_index("time")
    faltando = {"open", "high", "low", "close"} - set(df.columns)
    if faltando:
        raise ValueError(f"Colunas ausentes no CSV: {faltando}")
    return df


def dividir(df: pd.DataFrame, meses_cofre: int = 6, frac_validacao: float = 0.25):
    """Divide em treino, validação e cofre, nesta ordem no tempo.

    O cofre são os últimos `meses_cofre` meses. A LLM nunca deve ver o cofre.
    """
    corte_cofre = df.index.max() - pd.DateOffset(months=meses_cofre)
    resto, cofre = df[df.index <= corte_cofre], df[df.index > corte_cofre]
    dias = resto.index.normalize().unique()
    corte_val = dias[int(len(dias) * (1 - frac_validacao))]
    treino = resto[resto.index < corte_val]
    validacao = resto[resto.index >= corte_val]
    return treino, validacao, cofre


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------

def _sinal_limpo(estrategia: Estrategia, df: pd.DataFrame) -> np.ndarray:
    s = estrategia(df)
    if not isinstance(s, pd.Series) or len(s) != len(df):
        raise ValueError("A estratégia deve devolver uma pd.Series do mesmo tamanho do DataFrame.")
    s = s.reindex(df.index).fillna(0).to_numpy(dtype=float)
    if not np.isin(s, (-1, 0, 1)).all():
        raise ValueError("A estratégia só pode devolver -1, 0 ou 1.")
    return s


def checar_vazamento(estrategia: Estrategia, df: pd.DataFrame, sinal: np.ndarray,
                     cortes: int = 5, semente: int = 0) -> None:
    """Roda a estratégia em dados truncados e compara com a rodada completa.

    Se o sinal no minuto t muda quando o futuro some, a estratégia usa o futuro.
    """
    rng = np.random.default_rng(semente)
    n = len(df)
    for c in rng.integers(n // 10, n - 1, size=cortes):
        parcial = _sinal_limpo(estrategia, df.iloc[:c])
        diff = np.flatnonzero(parcial != sinal[:c])
        if diff.size:
            t = df.index[diff[0]]
            raise AssertionError(f"Vazamento de futuro: o sinal em {t} muda quando os dados terminam em {df.index[c - 1]}.")


def rodar(estrategia: Estrategia, df: pd.DataFrame, cfg: Config | None = None) -> "Resultado":
    cfg = cfg or Config()
    sinal = _sinal_limpo(estrategia, df)
    if cfg.checar_vazamento:
        checar_vazamento(estrategia, df, sinal, cfg.cortes_vazamento)

    idx = df.index
    dia = idx.normalize().to_numpy()
    hora = idx.strftime("%H:%M").to_numpy()

    # Zera fora da janela de operação.
    fora = (hora < cfg.hora_inicio) | (hora >= cfg.hora_zerar)
    sinal = np.where(fora, 0.0, sinal)

    # Zera nos dois últimos candles do dia.
    # Assim a posição fecha na abertura do último candle e nada passa a noite.
    ultimo = np.r_[dia[1:] != dia[:-1], True]
    penultimo = np.r_[ultimo[1:], False]
    sinal[ultimo | penultimo] = 0.0

    # Posição efetiva no candle t = decisão tomada no fechamento de t-1.
    pos = np.r_[0.0, sinal[:-1]] * cfg.contratos
    pos_ant = np.r_[0.0, pos[:-1]]

    o = df["open"].to_numpy(float)
    c = df["close"].to_numpy(float)
    c_ant = np.r_[o[0], c[:-1]]

    # O movimento do candle t tem duas partes:
    # - gap entre o fechamento de t-1 e a abertura de t: pertence à posição antiga;
    # - movimento da abertura ao fechamento de t: pertence à posição nova.
    # Numa troca, a saída custa |pos_ant| e a entrada custa |pos|.
    pv = cfg.custos.valor_ponto
    cpl = cfg.custos.por_contrato_por_lado()
    mudou = pos != pos_ant
    parte_ant = pos_ant * (o - c_ant) * pv - np.abs(pos_ant) * cpl * mudou
    parte_nova = pos * (c - o) * pv - np.abs(pos) * cpl * mudou
    custo = np.abs(pos - pos_ant) * cpl

    barras = pd.DataFrame({
        "pos": pos,
        "custo": custo,
        "liquido": parte_ant + parte_nova,
        "_ant": parte_ant,
        "_nova": parte_nova,
    }, index=idx)
    return Resultado(barras, _trades(barras))


def _trades(barras: pd.DataFrame) -> pd.DataFrame:
    pos = barras["pos"].to_numpy()
    mudou = np.r_[True, pos[1:] != pos[:-1]]
    tid = np.cumsum(mudou)
    tid_ant = np.r_[0, tid[:-1]]
    res = (pd.Series(barras["_nova"].to_numpy()).groupby(tid).sum()
           .add(pd.Series(barras["_ant"].to_numpy()).groupby(tid_ant).sum(), fill_value=0))
    g = pd.DataFrame({"tid": tid, "pos": pos, "time": barras.index}).groupby("tid")
    t = pd.DataFrame({
        "inicio": g["time"].first(),
        "fim": g["time"].last(),
        "lado": g["pos"].first(),
        "candles": g.size(),
    })
    t["resultado"] = res.reindex(t.index).fillna(0)
    return t[t["lado"] != 0].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Resultado e métricas
# ---------------------------------------------------------------------------

@dataclass
class Resultado:
    barras: pd.DataFrame
    trades: pd.DataFrame

    @property
    def diario(self) -> pd.Series:
        return self.barras["liquido"].groupby(self.barras.index.normalize()).sum()

    def sharpe_diario(self) -> float:
        d = self.diario
        return float(d.mean() / d.std(ddof=1)) if d.std(ddof=1) > 0 else 0.0

    def metricas(self) -> dict:
        d = self.diario
        curva = d.cumsum()
        dd = (curva - curva.cummax()).min()
        t = self.trades["resultado"]
        ganhos, perdas = t[t > 0].sum(), -t[t < 0].sum()
        anos = d.groupby(d.index.year).sum().round(2).to_dict()
        return {
            "resultado_liquido": round(float(d.sum()), 2),
            "custos_totais": round(float(self.barras["custo"].sum()), 2),
            "dias": int(len(d)),
            "trades": int(len(t)),
            "trades_por_dia": round(len(t) / max(len(d), 1), 2),
            "acerto": round(float((t > 0).mean()), 3) if len(t) else 0.0,
            "media_por_trade": round(float(t.mean()), 2) if len(t) else 0.0,
            "fator_lucro": round(float(ganhos / perdas), 2) if perdas > 0 else float("inf"),
            "max_drawdown": round(float(dd), 2),
            "sharpe_anual": round(self.sharpe_diario() * np.sqrt(252), 2),
            "dias_positivos": round(float((d > 0).mean()), 3),
            "por_ano": anos,
        }


# ---------------------------------------------------------------------------
# Controle de sorte
# ---------------------------------------------------------------------------

def sharpe_deflacionado(resultado: Resultado, sharpes_dos_testes: list[float]) -> float:
    """Deflated Sharpe Ratio (Bailey e López de Prado, 2014).

    Devolve a probabilidade de o Sharpe real ser maior que zero,
    já descontando o número de estratégias testadas.
    `sharpes_dos_testes`: Sharpe diário (não anualizado) de TODAS as estratégias testadas.
    """
    d = resultado.diario
    sr = resultado.sharpe_diario()
    n_testes = max(len(sharpes_dos_testes), 2)
    var = float(np.var(sharpes_dos_testes, ddof=1)) if len(sharpes_dos_testes) > 1 else 0.0
    gama = 0.5772156649
    sr_max = np.sqrt(var) * ((1 - gama) * _N.inv_cdf(1 - 1 / n_testes)
                             + gama * _N.inv_cdf(1 - 1 / (n_testes * np.e)))
    assim, curt = float(d.skew()), float(d.kurt()) + 3
    denom = np.sqrt(max(1 - assim * sr + (curt - 1) / 4 * sr ** 2, 1e-12))
    return _N.cdf((sr - sr_max) * np.sqrt(len(d) - 1) / denom)


def baseline_aleatorio(resultado: Resultado, df: pd.DataFrame, cfg: Config | None = None,
                       n: int = 200, semente: int = 0) -> dict:
    """Compara a estratégia com estratégias aleatórias de mesmo giro.

    As aleatórias entram no mesmo número de vezes e ficam o mesmo tempo médio.
    Se a sua estratégia não bate a maioria delas, ela não tem vantagem.
    """
    cfg = cfg or Config()
    cfg_sem = Config(**{**cfg.__dict__, "checar_vazamento": False})
    rng = np.random.default_rng(semente)
    n_trades = max(len(resultado.trades), 1)
    duracao = max(int(resultado.trades["candles"].mean()) if len(resultado.trades) else 1, 1)
    sharpes = []
    for _ in range(n):
        s = np.zeros(len(df))
        inicios = rng.integers(0, len(df) - duracao, size=n_trades)
        lados = rng.choice([-1, 1], size=n_trades)
        for i, l in zip(inicios, lados):
            s[i:i + duracao] = l
        r = rodar(lambda _df, s=s: pd.Series(s, index=_df.index), df, cfg_sem)
        sharpes.append(r.sharpe_diario())
    sharpes = np.array(sharpes)
    sr = resultado.sharpe_diario()
    return {
        "percentil": round(float((sharpes < sr).mean()), 3),
        "sharpe_anual_aleatorio_mediano": round(float(np.median(sharpes) * np.sqrt(252)), 2),
        "sharpe_anual_aleatorio_p95": round(float(np.percentile(sharpes, 95) * np.sqrt(252)), 2),
    }
