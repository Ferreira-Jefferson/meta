"""Réguas da pesquisa, escritas ANTES de qualquer resultado (15/12/2026). Não mexer depois de olhar números.

IS (jan-abr/2025) decide; OOS (mai-ago/2025) confirma a variante escolhida no IS, sem ajuste nenhum.
A premissa de decisão é a prudente: fila = 1× volume típico, 1 tick de derrapagem, minuto ambíguo = stop.
"""

IS = {
    "capital_final_min": 1000.0,   # terminou acima do capital inicial
    "trades_min": 30,              # amostra mínima
    "sem_trade_max_frac": 0.60,    # parou de operar em mais de 60% dos pregões = janela censurada
    "fator_lucro_min": 1.15,
    "p_dia_max": 0.10,             # média diária > 0 com p < 0,10 (reamostragem de dias)
    "maxdd_pct_max": 50.0,
}

OOS = {
    "capital_final_min": 1000.0,   # mesmo sinal
    "p_dia_max": 0.10,
    "trades_min": 20,
}


def falhas_is(m: dict) -> list[str]:
    f = []
    if m["zerado"]:
        f.append("zerou a conta")
    if m["capital_final"] <= IS["capital_final_min"]:
        f.append("terminou abaixo de R$ 1.000")
    if m["trades"] < IS["trades_min"]:
        f.append(f"{m['trades']} trades (< {IS['trades_min']})")
    if m["sem_trade"] > IS["sem_trade_max_frac"] * m["pregoes"]:
        f.append(f"sem trade em {m['sem_trade']}/{m['pregoes']} pregões")
    if (m["fator_lucro"] or 0) < IS["fator_lucro_min"]:
        f.append(f"fator de lucro {m['fator_lucro']}")
    if m["p_dia"] > IS["p_dia_max"]:
        f.append(f"p {m['p_dia']:.2f} (indistinguível do acaso)")
    if m["maxdd_pct"] > IS["maxdd_pct_max"]:
        f.append(f"queda de {m['maxdd_pct']:.0f}%")
    return f


def falhas_oos(m: dict) -> list[str]:
    f = []
    if m["zerado"]:
        f.append("zerou a conta")
    if m["capital_final"] <= OOS["capital_final_min"]:
        f.append("terminou abaixo de R$ 1.000 no OOS")
    if m["trades"] < OOS["trades_min"]:
        f.append(f"{m['trades']} trades no OOS")
    if m["p_dia"] > OOS["p_dia_max"]:
        f.append(f"p {m['p_dia']:.2f} no OOS")
    return f


# ---------------------------------------------------------------- validação (2026 e 2024), escrita em 15/12/2026
# Só a variante confirmada no OOS chega aqui. Nada é ajustado nestes blocos.
# Um bloco "passa" se o resultado SEM os dias extremos do mercado for positivo e a conta não zerou.
# Aprovada na validação: nota ponderada >= 0,65 (pesos de dados.PESOS, recência pesa mais) E o bloco mais
# recente (2026c) passa. O mais recente é o que mais se parece com o mercado de hoje.
NOTA_MIN = 0.65


def bloco_passa(m: dict) -> bool:
    return (not m["zerado"]) and m.get("liquido_dias_normais", m["liquido"]) > 0 and m["trades"] >= 10


def nota_validacao(por_bloco: dict, pesos: dict) -> tuple[float, bool]:
    """(nota ponderada dos blocos já rodados, aprovada?). Só aprova com todos os blocos rodados."""
    rodados = {b: m for b, m in por_bloco.items() if b in pesos and m}
    if not rodados:
        return 0.0, False
    nota = sum(pesos[b] for b, m in rodados.items() if bloco_passa(m)) / sum(pesos[b] for b in rodados)
    completo = set(rodados) == set(pesos)
    return round(nota, 3), completo and nota >= NOTA_MIN and bloco_passa(rodados.get("2026c", {}) or {"zerado": True, "liquido": 0, "trades": 0})
