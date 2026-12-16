"""Gera os três blocos de 2025 do WIN M1 para o backtester.

Fonte: base versionada do repositório (WIN$N M1 sem leilões, data/win_sem_leiloes/).
  jan-set/2025 vem de m1_WIN$N_2022_2025.parquet; out-dez/2025 de m1_WIN$N.parquet.
Para trazer pregões novos do MetaTrader, rode antes scripts/daytrade/atualiza_bases_mt5.py --so win.

Blocos (terços cronológicos, cortados na virada do mês):
  is       2025-01-01 a 2025-04-30  treino: o único bloco usado para decidir
  oos      2025-05-01 a 2025-08-31  teste: confirma o que saiu do IS
  reserva  2025-09-01 a 2025-12-31  reserva: só se o OOS for contaminado

Saída: trading-llm/dados/win_m1_2025_<bloco>.csv, no formato de backtester.carregar_csv
(time,open,high,low,close,tick_volume,spread,real_volume) mais as marcações da base:
proxy, flag_leilao, ultima_continua, hl_aprox (ver data/win_sem_leiloes/LEIAME.md).

Uso: python trading-llm/preparar_2025.py
"""

import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
from market_data_intraday.bases_versionadas import le_win  # noqa: E402

BASE = RAIZ / "data" / "win_sem_leiloes"
SAIDA = Path(__file__).resolve().parent / "dados"
BLOCOS = {  # nome: (início, fim exclusivo)
    "is": ("2025-01-01", "2025-05-01"),
    "oos": ("2025-05-01", "2025-09-01"),
    "reserva": ("2025-09-01", "2026-01-01"),
}


def win_2025() -> pd.DataFrame:
    antiga = pd.read_parquet(BASE / "m1_WIN$N_2022_2025.parquet")
    atual = le_win("m1_WIN$N.parquet")
    df = pd.concat([antiga, atual])
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df[df.index.year == 2025]


def main():
    df = win_2025()
    SAIDA.mkdir(exist_ok=True)
    (SAIDA / ".gitignore").write_text("*\n")  # regenerável: não vai para o git
    for nome, (ini, fim) in BLOCOS.items():
        x = df[(df.index >= ini) & (df.index < fim)].copy()
        x["spread"] = 0
        x.index.name = "time"
        cols = ["open", "high", "low", "close", "tick_volume", "spread", "real_volume",
                "proxy", "flag_leilao", "ultima_continua", "hl_aprox"]
        arq = SAIDA / f"win_m1_2025_{nome}.csv"
        x[cols].to_csv(arq)
        print(f"{nome:>8}: {x.index.normalize().nunique()} pregões, {len(x)} candles, "
              f"{x.index.min():%Y-%m-%d} a {x.index.max():%Y-%m-%d} -> {arq.name}", flush=True)


if __name__ == "__main__":
    main()
