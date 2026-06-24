"""VPL e fluxo de caixa. Mexa aqui quando o financeiro fechar a mensalizacao.

Premissas do board: CAPEX no ano 1; receita indireta no ano 1; receita direta
e OPEX do ano 2 ate o fim de concessao. Desconto pela taxa anual.
"""
from __future__ import annotations
from typing import TYPE_CHECKING
from app.calculos import custos, receitas
if TYPE_CHECKING:
    from app.api.schemas import SubBacia, Unidade, PrecosCapex


def vpl_coleta(sb: "SubBacia", unidade: "Unidade", precos: "PrecosCapex", cenario: str) -> dict:
    i = unidade.taxa_desconto_anual
    N = unidade.anos_concessao
    receita_dir = receitas.receita_direta(sb, unidade, cenario)
    receita_ind = receitas.receita_indireta(sb, unidade, cenario)
    vp_receita_dir = sum(receita_dir / (1 + i) ** t for t in range(2, N + 1))
    vp_opex = sum(custos.opex_anual(sb) / (1 + i) ** t for t in range(2, N + 1))
    vp_receita_ind = receita_ind / (1 + i) ** 1
    vp_capex = custos.capex_coleta(sb, precos) / (1 + i) ** 1
    vpl = vp_receita_dir + vp_receita_ind - vp_opex - vp_capex
    return {"vpl": vpl, "vp_receita_dir": vp_receita_dir, "vp_receita_ind": vp_receita_ind,
            "vp_opex": vp_opex, "vp_capex_coleta": vp_capex}


def vp_capex_transporte(sb: "SubBacia", unidade: "Unidade", precos: "PrecosCapex") -> float:
    return custos.capex_transporte(sb, precos) / (1 + unidade.taxa_desconto_anual) ** 1
