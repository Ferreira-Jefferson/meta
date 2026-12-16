# Plano da pesquisa autônoma (para o orquestrador)

Meta do dono (15/12/2026): o maior lucro possível partindo de R$ 1.000, sem aporte, com estratégias que
funcionem na operação real e se repitam em outros períodos, principalmente nos mais recentes.
O orquestrador roda o ciclo abaixo sem esperar pedido. Cada pesquisador que termina acorda o orquestrador.

## Ciclo de cada rodada
1. **Ler o que já se sabe:** `PESQUISADOR.md` (o que já foi refutado) e o caderno (`caderno.jsonl`,
   campos `por_*` das melhores variantes de cada família).
2. **Escolher 4 famílias novas** (ou uma v2 de família que mostrou sinal concreto), cada uma com mecanismo
   plausível. Disparar 4 pesquisadores em background, 1 processo de backtest cada (máquina de 4 threads,
   4 GB). Prompt padrão: ler PESQUISADOR.md, base.py, criterios.py e um exemplo; só IS; ≤ 4 variantes;
   prefixo de arquivo próprio; resposta com as linhas do rodada.py e o que ensinam.
3. **Ao voltar cada pesquisador:** rodar `python -m pesquisa.rodada` só para a variante escolhida no IS
   (a que passou em `criterios.falhas_is`, maior lucro/DD) nos blocos seguintes, NESTA ORDEM, parando no
   primeiro que reprovar:
   - `oos` (2025 mai-ago): `criterios.falhas_oos`, com BH sobre todos os OOS;
   - validação: `2026c`, `2026b`, `2026a`, `2024c`, `2024b`, `2024a` (`--sou-o-orquestrador`).
   Aprovação final: `criterios.nota_validacao` >= 0,65 com 2026c positivo (sem dias extremos).
4. **Finalistas aprovados:** sensibilidade com `--fila 0` e `--slip 2`; anotar no painel quanto o
   resultado depende das premissas. Indicar ao dono a conferência no Testador do MT5 com ticks reais.
5. **Atualizar o painel:** `python -m pesquisa.painel --status rodando --rodada N --log "<resumo>"` e
   republicar só o `painel.json` no artefato "Trading LLM: backtester do WIN"
   (slug 48bdd580-7145-478f-9872-2519e0a78706, https://claude.ai/artifact/9yyuvk48ZpSiNpLoTsyi1b) com a
   ferramenta de artefatos (publish_files, patch, `as: painel.json`).
6. **Registrar no PESQUISADOR.md** (seção "Rodada N") o que foi refutado e por quê, em 1 linha por família.
7. **Commit** (só trading-llm/pesquisa e trading-llm/painel; `git add -f` para o caderno) a cada rodada.

## Modelos por tarefa (pedido do dono, 15/12/2026: poupar o limite de uso)
- **Orquestrador** (ler resultados, rodar OOS/validação, painel, commit): Sonnet 5.5. As decisões já estão
  em código (`criterios.py`, `painel.py`); não exigem raciocínio profundo.
- **Pesquisador** (cria a estratégia em código, sem olhar o futuro): começa em Sonnet 5.5
  (`Agent` com `model: "sonnet"`). Sobe para Opus só quando a escolha da TESE precisa de criatividade que o
  Sonnet não entregou (por exemplo, 2 rodadas seguidas de famílias que repetem ideias já refutadas).
  O orquestrador já escolhe a família e passa a ideia geral, o que reduz a parte difícil.
- **Auditoria de brechas** (revisar motor e réguas procurando realismo faltando): Opus, uma vez por
  mudança grande de regra. É a única tarefa em que um erro passa despercebido e invalida o resto.
- **Tarefas mecânicas** (registrar lição em LICOES_DE_PRODUCAO.md, copiar números para o diário): Haiku 5.5
  (`model: "haiku"`), com o texto já escrito pelo orquestrador.
- Honestidade de método: não há como medir "Sonnet pesquisa pior que Opus" com poucas rodadas (cada família
  é um dado só). Se uma rodada inteira de Sonnet voltar sem nada novo, repetir a mesma família com Opus
  uma vez antes de concluir que a família não presta.

## Regras de método (não negociáveis)
- Réguas (`criterios.py`) e premissas (`avaliar.py`, `base.py`) não mudam por causa de resultado.
  Mudança só por ordem do dono ou por brecha de realismo achada em auditoria, e então TODO o caderno da
  regra antiga sai do painel (carimbo `regra`) e as estratégias são refeitas.
- Os blocos de validação nunca servem para escolher parâmetro. Reprovou, a variante morre; uma v2 nasce
  no IS de novo e conta como teste novo.
- Dias fora da curva (eleição, crise, circuit breaker) não decidem: o critério de bloco usa o resultado
  SEM os dias extremos (range > 2,5× a mediana dos 20 pregões anteriores, regra objetiva em
  `avaliar.dias_extremos`). Estratégia que só ganha em dia extremo não é estratégia.
- Recência pesa mais: 2026c > 2026b > 2026a = oos > 2024c > 2024b > 2024a (`dados.PESOS`).
- A reserva (2025 set-dez) não é carregada. Ela existe para o caso de tudo acima ser contaminado.

## Quando parar
- 2 ou 3 estratégias aprovadas na validação, ou 6 rodadas seguidas sem nenhuma passar no IS (então
  reportar ao dono o que isso diz sobre o WIN M1 sob estas regras e propor o próximo passo).
- Painel com status "concluída" e um resumo final no diário.
