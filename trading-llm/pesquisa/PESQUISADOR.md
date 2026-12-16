# Guia do pesquisador (para cada agente que cria estratégias)

Objetivo: achar estratégias de day trade no WIN M1 que façam R$ 1.000 crescer em 2025 operando como na
vida real, sem truque que não funcione na corretora. Rode tudo de dentro de `trading-llm/`.

## O que você faz
1. Leia `pesquisa/base.py` (contrato), `pesquisa/criterios.py` (régua) e um exemplo em `pesquisa/estrategias/`.
2. Escolha UMA tese de mercado com mecanismo plausível (por que alguém perderia dinheiro para você?).
   Escreva a tese ANTES de rodar.
3. Crie `pesquisa/estrategias/<nome_curto>.py` com `TESE`, `Estrategia(EstrategiaPesquisa)` e `VARIANTES`
   (no máximo 4 variantes, definidas antes de rodar; cada uma conta como um teste).
4. Rode só o IS: `python -m pesquisa.rodada --bloco is --so <nome>` (use `../.venv/Scripts/python.exe` no
   Windows, `python` na nuvem).
5. Pode fazer UMA segunda versão (novo arquivo `<nome>_v2.py`) se a primeira revelou algo concreto. Diga o que.
6. Responda com: tese, variantes, a linha de resultado de cada uma, e o que o resultado ensina (por hora, dia,
   lado, tipo de saída: está em `pesquisa/caderno.jsonl`, campos `por_*`).

## O que é regra e o que é ponto de partida
**Regra fixa (a base impõe, ninguém muda):** margem e perda no stop <= 10% do caixa; stop diário de 10%;
entrada só por limite com prazo; alvo limite real; stop a mercado; nada no leilão/call; zera às 18:20;
sem olhar o futuro.

**Ponto de partida (experiência do dono, NÃO é lei):** posição curta (padrão 60 min), stop curto, alvo
longo, muitas operações por dia. O dono pediu explicitamente que isso não enviese a pesquisa: se a sua tese
pede outra coisa (ex.: segurar 3 horas com risco baixo), teste — `max_minutos` é parâmetro da estratégia
(ponha nas VARIANTES) — e deixe os números decidirem. Quanto mais a estratégia opera com o mesmo risco,
melhor, mas frequência não substitui vantagem real.

## Regra de risco do dono (15/12/2026) — detalhe
- **Proteção primeiro.** Margem e perda no stop de no máximo 10% do caixa (a base calcula os contratos:
  1 com R$ 1.000). Mas 10% é o TETO, não o alvo: o stop diário também é 10%, então um stop desse tamanho
  encerra o dia num único trade. **Mire risco de 2% a 5% do caixa por operação** (R$ 20-50 com R$ 1.000,
  ou seja stop de ~95 a ~245 pts com 1 contrato) e **alvo de pelo menos 2× o stop**. Stop pequeno + alvo longo.
- **Posição de no máximo 60 minutos por padrão** (a base zera sozinha; `max_minutos` muda isso). Nada de "entra de manhã e segura até
  18:20". Estratégia boa sob esses limites abre espaço para mais entradas no dia — pode haver várias
  operações por pregão, uma de cada vez.
- Tensão conhecida: no WIN, stop abaixo de ~100 pts é ruído. O stop curto só funciona se a ENTRADA for
  precisa (nível bem definido, momento certo). É isso que a pesquisa procura.
- Stop largo demais faz a base recusar a entrada (`self.limite` devolve None) quando o caixa cai: a
  estratégia fica muda e a janela sai censurada.

## Proibido
- Rodar o OOS ou ler dados depois de 30/04/2025. A reserva (set-dez) nem é carregada.
- `Enter` a mercado (a base recusa). Entrada é `self.limite(...)`, sempre com stop.
- Alvo de 1 tick (a base impõe 2). Stop "infinito" para inflar acerto.
- Olhar o futuro: decida só com `bar`, `self.dia` (até a barra atual) e `self.diarias` (dias anteriores).
- Marcar "já entrei" sem conferir `self.pode_entrar` (a base descarta a ordem e a estratégia fica muda).
- Editar `base.py`, `avaliar.py`, `criterios.py`, `dados.py` ou estratégias de outros agentes.
- Ajustar parâmetro até passar. Mais de 4 variantes é pesca, não pesquisa.

## O que já se sabe do WIN (não repita sem motivo novo)
- Stop de 100 pts é ruído; o range diário médio é ~1.900 pts. Alvo/stop de 20-50 pts não tem edge.
- Straddle com alvo curto perde estruturalmente (os dias de tendência destroem).
- "Comprar 17h", "fade do extremo de 15 min às 10-11h": acerto preso no breakeven.
- Padrões geométricos (OCO, triângulo, bandeira), reentrada após stop: cara ou coroa.
- Continuação do 1º movimento de 100 pts até 11h com stop móvel 450: o melhor candidato antigo, mas
  dependente de regime (ver `momentum_abertura`).
- Achado do mercado em geral não vale dentro de uma estratégia; meça no resultado da própria operação.
- Estratégia de cauda: alvo curto mata o lucro (10% dos trades fazem >100% do resultado).

## Rodada 1 (regra antiga, sem limite de tempo) — refutado no IS jan-abr/2025
- `orb_pullback`: reteste da borda da faixa de abertura; só a versão SEM alvo e sem limite de tempo chegou perto (p 0,105) e o lucro vinha de dias de tendência zerados às 18:20 — exatamente o que a regra nova proíbe.
- `vwap_reversao`: às 10h, longe da VWAP é tendência nascendo; fora da manhã vira cara ou coroa.
- `gap_fechamento`, `ontem_rejeicao`: acerto abaixo do breakeven; o pouco lucro era só do lado comprado = viés de alta do período (o WIN subiu de ~121k para ~137k). Não filtre por lado: é encaixar no regime.

## Leitura do resultado
`cap` = capital final partindo de R$ 1.000; `DD` = pior queda; `FL` = fator de lucro; `win` contra `be`
(breakeven empírico: só há edge se win > be); `s/trade` = pregões sem operar (muito alto = censurada);
`p` = chance de a média diária ser <= 0 (reamostragem de dias); `corr` = trades refeitos porque a barra do
preenchimento já tinha batido no stop.
