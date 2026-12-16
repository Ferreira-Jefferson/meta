"""Baixa o histórico de 1 minuto do mini índice (WIN) pelo MetaTrader 5.

Requisitos:
1. Windows com o MetaTrader 5 da sua corretora instalado e logado.
2. pip install MetaTrader5 pandas

Uso:
    python baixar_win_m1.py --inicio 2024-01-01 --fim 2026-12-15
"""

import argparse
from datetime import datetime, timedelta

import MetaTrader5 as mt5
import pandas as pd

# WIN$ é a série contínua na maioria das corretoras.
# Se não existir, tente "WIN$N" ou o contrato atual, por exemplo "WINZ26".
SIMBOLOS = ["WIN$", "WIN$N", "WIN@"]
LOTE_DIAS = 30  # O MT5 limita o tamanho de cada pedido. Baixe em blocos.


def escolher_simbolo():
    for simbolo in SIMBOLOS:
        if mt5.symbol_select(simbolo, True):
            return simbolo
    raise SystemExit("Nenhum símbolo do WIN encontrado. Veja o nome no Market Watch.")


def baixar(simbolo, inicio, fim):
    blocos = []
    atual = inicio
    while atual < fim:
        proximo = min(atual + timedelta(days=LOTE_DIAS), fim)
        dados = mt5.copy_rates_range(simbolo, mt5.TIMEFRAME_M1, atual, proximo)
        if dados is not None and len(dados):
            blocos.append(pd.DataFrame(dados))
        print(f"{atual:%Y-%m-%d} a {proximo:%Y-%m-%d}: {0 if dados is None else len(dados)} candles")
        atual = proximo
    if not blocos:
        raise SystemExit(f"O MT5 não retornou dados. Erro: {mt5.last_error()}")
    df = pd.concat(blocos).drop_duplicates("time")
    df["time"] = pd.to_datetime(df["time"], unit="s")
    return df.sort_values("time").reset_index(drop=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inicio", default="2024-01-01")
    parser.add_argument("--fim", default=datetime.now().strftime("%Y-%m-%d"))
    args = parser.parse_args()

    if not mt5.initialize():
        raise SystemExit(f"O MT5 não iniciou. Abra o terminal e faça login. Erro: {mt5.last_error()}")
    try:
        simbolo = escolher_simbolo()
        inicio = datetime.strptime(args.inicio, "%Y-%m-%d")
        fim = datetime.strptime(args.fim, "%Y-%m-%d")
        df = baixar(simbolo, inicio, fim)
        arquivo = f"win_m1_{args.inicio}_{args.fim}.csv"
        df.to_csv(arquivo, index=False)
        print(f"Salvo: {arquivo} ({len(df)} candles, de {df.time.min()} a {df.time.max()})")
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
