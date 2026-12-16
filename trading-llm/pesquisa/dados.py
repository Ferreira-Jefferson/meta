"""Barras M1 do WIN para a pesquisa de 2025, no formato do motor intraday.

Fonte: base versionada (data/win_sem_leiloes/, WIN$N M1 sem leilões). Índice em UTC ingênuo
(09:00 BRT = 12:00 UTC, rótulo = abertura da barra), como as barras salvas do repo: assim o corte de
zeragem do perfil WIN@ (21:20 UTC = 18:20 BRT) dispara no lugar certo, em vez de depender da última barra.

Blocos de 2025 (terços cronológicos, ver trading-llm/preparar_2025.py):
  is       jan-abr  o único bloco usado para decidir
  oos      mai-ago  confirma o que saiu do IS
  reserva  set-dez  não é lido pela pesquisa (nem carregado)
Blocos de validação: 2026 e 2024, também em terços (ver BLOCOS e PESOS).
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
if str(RAIZ / "src") not in sys.path:
    sys.path.insert(0, str(RAIZ / "src"))
from market_data_intraday.bases_versionadas import le_win  # noqa: E402

BASE = RAIZ / "data" / "win_sem_leiloes"
BLOCOS = {
    # descoberta (2025): só o IS decide; o OOS confirma a variante escolhida
    "is": ("2025-01-01", "2025-05-01"), "oos": ("2025-05-01", "2025-09-01"),
    # validação (só o orquestrador roda; nada é ajustado nestes blocos). O mais recente pesa mais.
    "2026a": ("2026-01-01", "2026-05-01"), "2026b": ("2026-05-01", "2026-09-01"), "2026c": ("2026-09-01", "2027-01-01"),
    "2024a": ("2024-01-01", "2024-05-01"), "2024b": ("2024-05-01", "2024-09-01"), "2024c": ("2024-09-01", "2025-01-01"),
}
#: ordem de leitura e peso de cada bloco de validação (recência pesa mais; ver pesquisa/PLANO.md)
PESOS = {"2026c": 3.0, "2026b": 2.0, "2026a": 1.5, "oos": 1.5, "2024c": 1.0, "2024b": 0.75, "2024a": 0.5}
VALIDACAO = list(PESOS)
#: sessões antes do bloco que alimentam indicadores (ATR diário etc.). Nelas a estratégia não opera.
AQUECIMENTO = 25
BRT = pd.Timedelta(hours=3)


@lru_cache(maxsize=1)
def barras() -> pd.DataFrame:
    antiga = pd.read_parquet(BASE / "m1_WIN$N_2022_2025.parquet")
    atual = le_win("m1_WIN$N.parquet")
    df = pd.concat([antiga, atual])
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df[(df.index >= "2023-10-01") & ~((df.index >= "2025-09-01") & (df.index < "2026-01-01"))].copy()  # reserva fora
    df["volume"] = df["real_volume"].where(df["real_volume"] > 0, df["tick_volume"])
    df.index = df.index + BRT
    return df[["open", "high", "low", "close", "tick_volume", "real_volume", "volume"]]


def janela(bloco: str) -> tuple[pd.DataFrame, list]:
    """Barras do bloco com AQUECIMENTO sessões antes, e a lista de datas do bloco."""
    if bloco not in BLOCOS:
        raise ValueError(f"bloco desconhecido: {bloco} (a reserva não é lida pela pesquisa)")
    ini, fim = (pd.Timestamp(x).date() for x in BLOCOS[bloco])
    df = barras()
    datas = sorted(set(df.index.date))
    dentro = [d for d in datas if ini <= d < fim]
    i0 = datas.index(dentro[0])
    usa = set(datas[max(0, i0 - AQUECIMENTO): datas.index(dentro[-1]) + 1])
    return df[pd.Series(df.index.date, index=df.index).isin(usa).values], dentro


@lru_cache(maxsize=1)
def volume_tipico_is() -> float:
    """Mediana do volume M1 das 10:30-12:30 BRT no IS. Base da premissa de fila (não é calibração)."""
    df, _ = janela("is")
    brt = df.index - BRT
    m = (brt.hour * 60 + brt.minute)
    sel = df[(m >= 630) & (m < 750) & (df.index >= BLOCOS["is"][0])]
    return float(sel["real_volume"].median())
