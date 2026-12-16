"""Exemplo de uso do backtester. Rode: python exemplo.py win_m1.csv"""

import sys

import pandas as pd

import backtester as bt


def cruzamento_medias(df: pd.DataFrame) -> pd.Series:
    """Estratégia de exemplo. Ela só mostra a interface. Não é uma recomendação."""
    rapida = df["close"].rolling(9).mean()
    lenta = df["close"].rolling(34).mean()
    return (rapida > lenta).astype(int) - (rapida < lenta).astype(int)


def trapaceira(df: pd.DataFrame) -> pd.Series:
    """Esta estratégia olha o próximo candle. O motor deve rejeitar."""
    return (df["close"].shift(-1) > df["close"]).astype(int)


if __name__ == "__main__":
    df = bt.carregar_csv(sys.argv[1])
    treino, validacao, cofre = bt.dividir(df, meses_cofre=6)
    print(f"Treino: {len(treino)}  Validação: {len(validacao)}  Cofre: {len(cofre)} candles")

    r = bt.rodar(cruzamento_medias, treino)
    for k, v in r.metricas().items():
        print(f"{k:>22}: {v}")
    print("Baseline aleatório:", bt.baseline_aleatorio(r, treino, n=50))
    print("Sharpe deflacionado (1 teste):", round(bt.sharpe_deflacionado(r, [r.sharpe_diario()]), 3))

    try:
        bt.rodar(trapaceira, treino)
    except AssertionError as e:
        print("OK, vazamento detectado:", e)
