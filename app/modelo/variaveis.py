"""Variaveis de decisao do MILP."""
from __future__ import annotations
from app.modelo.contexto import Contexto


def criar_variaveis(ctx: Contexto) -> None:
    # inicio mensal de cada obra (transporte/coleta). No modo anual, meses = [1].
    for no in ctx.nos:
        for comp in ("transporte", "coleta"):
            for m in ctx.meses:
                ctx.start[(no, comp, m)] = ctx.solver.IntVar(0, 1, f"start_{no}_{comp}_{m}")
    # expansao da ETE por sistema. Modular -> n inteiro de pacotes; senao -> continua (L/s).
    inf = ctx.solver.infinity()
    for s in ctx.sistemas_ativos:
        if ctx.pacote_ls(s):
            ctx.expansao[s] = ctx.solver.IntVar(0, inf, f"pacotes_ete_{s}")
        else:
            ctx.expansao[s] = ctx.solver.NumVar(0, inf, f"expansao_{s}")
