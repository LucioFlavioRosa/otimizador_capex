"""Funcao objetivo: maximizar o VPL."""
from __future__ import annotations
from app.calculos import vpl
from app.modelo.contexto import Contexto


def definir_objetivo(ctx: Contexto) -> None:
    s = ctx.solver
    i = ctx.unidade.taxa_desconto_anual
    i_mensal = (1 + i) ** (1 / 12.0) - 1

    def fator_mes(m):  # atraso pelo mes de inicio (no modo anual, m=1 -> 1.0)
        return 1.0 / ((1 + i_mensal) ** (m - 1))

    obj = s.Objective()
    for no in ctx.nos:
        vpl_coleta = vpl.vpl_coleta(ctx.sub[no], ctx.unidade, ctx.precos, ctx.params.cenario)["vpl"]
        custo_transp = -vpl.vp_capex_transporte(ctx.sub[no], ctx.unidade, ctx.precos)
        for m in ctx.meses:
            obj.SetCoefficient(ctx.start[(no, "coleta", m)], vpl_coleta * fator_mes(m))
            obj.SetCoefficient(ctx.start[(no, "transporte", m)], custo_transp * fator_mes(m))
    for sis in ctx.sistemas_ativos:
        obj.SetCoefficient(ctx.expansao[sis], -ctx.sistemas[sis].preco_unit_expansao_ete / (1 + i))
    obj.SetMaximization()
