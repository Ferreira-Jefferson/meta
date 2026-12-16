"""Roda estratégias da pesquisa em paralelo e anota cada resultado no caderno.

  python -m pesquisa.rodada --bloco is                       todas as estratégias, todas as variantes
  python -m pesquisa.rodada --bloco is --so orb_15m,vwap     só essas
  python -m pesquisa.rodada --bloco oos --so orb_15m --variante b --sou-o-orquestrador

Rode de dentro de trading-llm/. Cada estratégia mora em pesquisa/estrategias/<nome>.py e define
TESE (str), Estrategia (subclasse de EstrategiaPesquisa) e VARIANTES ({rótulo: parâmetros}).
O OOS só roda com --sou-o-orquestrador: pesquisador nenhum olha o OOS (ver criterios.py).
Workers: variável PESQUISA_WORKERS, ou núcleos - 1.
"""
from __future__ import annotations

import argparse
import importlib
import io
import json
import os
import pkgutil
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
CADERNO = AQUI / "caderno.jsonl"


def estrategias() -> list[str]:
    import pesquisa.estrategias as pkg
    return sorted(m.name for m in pkgutil.iter_modules(pkg.__path__) if not m.name.startswith("_"))


def _unidade(nome, variante, bloco, fila_mult, slip):
    from pesquisa import avaliar
    mod = importlib.import_module(f"pesquisa.estrategias.{nome}")
    params = mod.VARIANTES[variante]
    t0 = time.time()
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            m = avaliar.rodar(mod.Estrategia, params, bloco, fila_mult, slip)
        erro = None
    except Exception:
        m, erro = None, traceback.format_exc(limit=6)
    return {"quando": datetime.now().isoformat(timespec="seconds"), "nome": nome, "variante": variante,
            "bloco": bloco, "fila_mult": fila_mult, "slip_ticks": slip, "params": params,
            "tese": getattr(mod, "TESE", ""), "segundos": round(time.time() - t0, 1), "metricas": m, "erro": erro}


def _linha(r) -> str:
    if r["erro"]:
        return f"{r['nome']}/{r['variante']:<4} {r['bloco']:<3} ERRO: {r['erro'].strip().splitlines()[-1]}"
    m = r["metricas"]
    from pesquisa.criterios import falhas_is, falhas_oos
    f = (falhas_is if r["bloco"] == "is" else falhas_oos)(m)
    v = "PASSOU" if not f else "falhou: " + "; ".join(f)
    br = lambda x: "—" if x is None else f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return (f"{r['nome']}/{r['variante']:<4} {r['bloco']:<3} cap R$ {br(m['capital_final']):>10}  "
            f"DD {br(m['maxdd_pct'])}%  FL {br(m['fator_lucro'])}  win {br(m['win_pct'])}% (be {br(m['breakeven_pct'])}%)  "
            f"trd {m['trades']}  s/trade {m['sem_trade']}/{m['pregoes']}  p {m['p_dia']:.3f}  "
            f"corr {m['correcoes_barra_fill']}  {r['segundos']}s  -> {v}")


def main():
    ap = argparse.ArgumentParser()
    from pesquisa.dados import BLOCOS
    ap.add_argument("--bloco", choices=list(BLOCOS), required=True)
    ap.add_argument("--so", default="")
    ap.add_argument("--variante", default="")
    ap.add_argument("--fila", type=float, default=1.0)
    ap.add_argument("--slip", type=float, default=1.0)
    ap.add_argument("--sou-o-orquestrador", action="store_true")
    a = ap.parse_args()
    if a.bloco != "is" and not a.sou_o_orquestrador:
        raise SystemExit("Só o IS é rodado por pesquisador; os outros blocos são do orquestrador, para a variante escolhida no IS.")
    nomes = [n for n in a.so.split(",") if n] or estrategias()
    unidades = []
    for n in nomes:
        mod = importlib.import_module(f"pesquisa.estrategias.{n}")
        vs = [v for v in a.variante.split(",") if v] or list(mod.VARIANTES)
        unidades += [(n, v) for v in vs]
    workers = int(os.environ.get("PESQUISA_WORKERS", max(1, (os.cpu_count() or 2) - 1)))
    print(f"{len(unidades)} unidades em {workers} processos, bloco {a.bloco}, fila {a.fila}x, derrapagem {a.slip} tick",
          flush=True)
    if workers == 1:  # sem pool: no Windows/Git Bash um pool de 1 quebrava (WinError 6) e não ganha nada
        with CADERNO.open("a", encoding="utf-8") as cad:
            for n, v in unidades:
                r = _unidade(n, v, a.bloco, a.fila, a.slip)
                cad.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
                cad.flush()
                print(_linha(r), flush=True)
        return
    with ProcessPoolExecutor(max_workers=workers) as pool, CADERNO.open("a", encoding="utf-8") as cad:
        futs = [pool.submit(_unidade, n, v, a.bloco, a.fila, a.slip) for n, v in unidades]
        for fut in as_completed(futs):
            r = fut.result()
            cad.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
            cad.flush()
            print(_linha(r), flush=True)


if __name__ == "__main__":
    main()
