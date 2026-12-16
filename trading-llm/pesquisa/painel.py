"""Monta trading-llm/painel/painel.json a partir do caderno (pesquisa/caderno.jsonl).

  python -m pesquisa.painel --status rodando --rodada 1 --log "texto do diário"

Regras de leitura (fixas):
  - cada estratégia mostra a variante escolhida no IS: entre as que passaram nos critérios, a de maior
    lucro/DD; se nenhuma passou, a de maior capital final (para registro, com o motivo da reprovação);
  - o OOS mostrado é o da variante escolhida, sob a mesma premissa (fila 1×, 1 tick);
  - testadas = número de variantes rodadas no IS (cada variante conta como um teste);
  - p do OOS é corrigido por Benjamini-Hochberg sobre todos os OOS rodados (q = 0,10).
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from pesquisa.criterios import falhas_is, falhas_oos

AQUI = Path(__file__).resolve().parent
CADERNO = AQUI / "caderno.jsonl"
PAINEL = AQUI.parent / "painel" / "painel.json"


def _ler():
    if not CADERNO.exists():
        return []
    rs = [json.loads(l) for l in CADERNO.read_text(encoding="utf-8").splitlines() if l.strip()]
    ultimo = {}
    for r in rs:  # a última execução de cada (nome, variante, bloco, premissa) vale
        if r.get("metricas"):
            ultimo[(r["nome"], r["variante"], r["bloco"], r["fila_mult"], r["slip_ticks"])] = r
    return list(ultimo.values())


def _bh(ps: list[float], q: float = 0.10) -> list[bool]:
    n = len(ps)
    ordem = sorted(range(n), key=lambda i: ps[i])
    corte = -1
    for k, i in enumerate(ordem, 1):
        if ps[i] <= q * k / n:
            corte = k
    aprov = [False] * n
    for k, i in enumerate(ordem, 1):
        aprov[i] = k <= corte
    return aprov


def _resumo_m(m):
    if not m:
        return None
    chaves = ["capital_final", "retorno_pct", "liquido", "maxdd_pct", "maxdd_rs", "lucro_dd", "fator_lucro",
              "win_pct", "breakeven_pct", "trades", "pregoes", "sem_trade", "meses_pos_pct", "pior_mes",
              "pior_dia", "dias_abaixo_100", "sharpe_anual", "p_dia", "contratos_max", "correcoes_barra_fill",
              "dias_extremos", "liquido_dias_normais", "liquido_aparado", "p_dias_normais"]
    return {k: m.get(k) for k in chaves}


def _mapa(titulo, nota, linhas_por, chave):
    agg = {}
    for m in linhas_por:
        for k, v in (m.get(chave) or {}).items():
            a = agg.setdefault(k, {"n": 0, "rs": 0.0, "w": 0.0})
            a["n"] += v["n"]; a["rs"] += v["rs"]; a["w"] += v["win"] * v["n"] / 100
    if not agg:
        return None
    ordem = sorted(agg) if chave != "por_dia_semana" else [d for d in ["seg", "ter", "qua", "qui", "sex"] if d in agg]
    return {"titulo": titulo, "nota": nota, "colunas": ["", "trades", "acerto %", "resultado R$", "R$/trade"],
            "linhas": [[k, agg[k]["n"], round(agg[k]["w"] / agg[k]["n"] * 100, 1), round(agg[k]["rs"], 2),
                        round(agg[k]["rs"] / agg[k]["n"], 2)] for k in ordem]}


def montar(status: str, rodada: int, log: str | None):
    from pesquisa.base import REGRA
    rs = [r for r in _ler() if r["fila_mult"] == 1.0 and r["slip_ticks"] == 1.0
          and str(r["metricas"].get("regra", "")).startswith(REGRA.split(":")[0] + ":")]
    is_ = [r for r in rs if r["bloco"] == "is"]
    from pesquisa.dados import PESOS, VALIDACAO
    from pesquisa.criterios import nota_validacao
    outros = {(r["nome"], r["variante"], r["bloco"]): r for r in rs if r["bloco"] != "is"}
    oos = {(n, v): r for (n, v, b), r in outros.items() if b == "oos"}
    por_nome = {}
    for r in is_:
        por_nome.setdefault(r["nome"], []).append(r)
    ests, metr_is_aprov, oos_lista = [], [], []
    for nome, vs in por_nome.items():
        aprov = [v for v in vs if not falhas_is(v["metricas"])]
        esc = max(aprov, key=lambda v: v["metricas"]["lucro_dd"] or 0) if aprov else \
            max(vs, key=lambda v: v["metricas"]["capital_final"])
        o = oos.get((nome, esc["variante"]))
        e = {"nome": f"{nome} ({esc['variante']})", "tese": esc["tese"], "variantes": len(vs),
             "params": esc["params"], "is": _resumo_m(esc["metricas"]), "oos": _resumo_m(o["metricas"]) if o else None}
        val = {b: outros[(nome, esc["variante"], b)]["metricas"] for b in VALIDACAO if (nome, esc["variante"], b) in outros}
        e["blocos"] = [{"bloco": "is", **_resumo_m(esc["metricas"])}] + \
            [{"bloco": b, **_resumo_m(val[b])} for b in VALIDACAO if b in val]
        e["nota_validacao"], aprov_val = nota_validacao(val, PESOS)
        if aprov:
            metr_is_aprov.append(esc["metricas"])
            if o:
                oos_lista.append((e, o["metricas"]))
                f = falhas_oos(o["metricas"])
                if f:
                    e["veredito"], e["motivo"] = "reprovada no OOS", "; ".join(f)
                elif aprov_val:
                    e["veredito"], e["motivo"] = "aprovada", f"nota de validação {e['nota_validacao']:.2f}"
                elif len(val) == len(VALIDACAO):
                    e["veredito"], e["motivo"] = "reprovada na validação", f"nota {e['nota_validacao']:.2f} (mínimo 0,65 e 2026c positivo)"
                else:
                    e["veredito"], e["motivo"] = "confirmada no OOS · validação em andamento", f"{len(val)}/{len(VALIDACAO)} blocos"
            else:
                e["veredito"], e["motivo"] = "passou no IS · OOS pendente", ""
        else:
            e["veredito"], e["motivo"] = "reprovada no IS", "; ".join(falhas_is(esc["metricas"]))
        ests.append(e)
    if oos_lista:
        ok = _bh([m["p_dia"] for _, m in oos_lista])
        for (e, m), passa in zip(oos_lista, ok):
            if e["veredito"] != "reprovada no OOS" and not passa:
                e["veredito"], e["motivo"] = "reprovada no OOS", "não sobrevive à correção por múltiplos testes"
    aprovadas = [e for e in ests if e["veredito"] == "aprovada"]
    antigo = json.loads(PAINEL.read_text(encoding="utf-8")) if PAINEL.exists() else {}
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    logs = antigo.get("log", [])
    if log:
        logs.append({"quando": datetime.now().strftime("%d/%m %H:%M"), "texto": log})
    nota = "Trades do IS das estratégias que passaram no IS (variante escolhida). Mapa para replicar, não regra."
    mapas = [m for m in (_mapa("Por dia da semana", nota, metr_is_aprov, "por_dia_semana"),
                         _mapa("Por hora de entrada", nota, metr_is_aprov, "por_hora"),
                         _mapa("Por lado", nota, metr_is_aprov, "por_lado"),
                         _mapa("Por tipo de saída", nota, metr_is_aprov, "por_saida")) if m]
    painel = {**antigo, "status": status, "atualizado": agora, "estrategias": ests, "mapas": mapas, "log": logs,
              "resumo": {"testadas": len(is_), "estrategias": len(por_nome),
                         "aprovadas_is": len(metr_is_aprov), "aprovadas_oos": len(aprovadas),
                         "confirmadas_oos": sum(1 for e in ests if e["oos"] and e["veredito"] not in ("reprovada no OOS",)),
                         "melhor_oos": max((e["oos"]["capital_final"] for e in aprovadas), default=None),
                         "rodada": rodada}}
    PAINEL.write_text(json.dumps(painel, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"painel: {len(ests)} estratégias, {len(is_)} variantes no IS, {len(metr_is_aprov)} passaram no IS, "
          f"{len(aprovadas)} confirmadas no OOS")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", default="rodando")
    ap.add_argument("--rodada", type=int, default=0)
    ap.add_argument("--log", default=None)
    a = ap.parse_args()
    montar(a.status, a.rodada, a.log)
