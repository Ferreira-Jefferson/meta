# trading-llm

Sistema de pesquisa de estratégias para o mini índice (WIN) com LLM.

## Arquivos

- `baixar_win_m1.py`: baixa o histórico de 1 minuto do WIN pelo MetaTrader 5.
- `backtester.py`: motor de teste. Executa no candle seguinte, zera todo dia, cobra custos e detecta vazamento de futuro.
- `exemplo.py`: mostra como usar o backtester.

## Custos padrão

- Slippage: 5 ticks por lado (25 pontos = R$ 5,00).
- Taxa: R$ 0,50 por contrato por lado.
- Operação completa: R$ 11,00 por contrato (55 pontos).

## Uso

1. Rode `pip install MetaTrader5 pandas numpy`.
2. Abra o MetaTrader 5 e faça login.
3. Rode `python baixar_win_m1.py --inicio 2024-01-01`.
4. Rode `python exemplo.py win_m1_<datas>.csv`.

## Arquitetura (seis partes em ciclo)

1. Dados em três blocos: treino, validação e cofre (últimos 6 meses, a LLM nunca vê).
2. Pesquisador (LLM): escreve uma tese e uma função `estrategia(df) -> Series` com -1, 0 ou 1.
3. Backtester: `backtester.py`.
4. Crítico: métricas, `baseline_aleatorio`, `sharpe_deflacionado` e revisão do código por outra LLM.
5. Caderno: banco com cada tese, código, métricas e motivo da falha.
6. Portão: cofre com aberturas limitadas, depois conta demo, depois 1 contrato real.

## Próximo passo

Escrever o pesquisador: o loop em que a LLM cria a estratégia, lê o resultado e anota no caderno.
