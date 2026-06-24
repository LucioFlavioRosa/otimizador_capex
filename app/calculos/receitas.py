"""Receitas de esgoto. Mexa aqui para mudar paridade, adimplencia, etc.

Direta   = receita de agua x paridade (anual).
Indireta = ligacoes x preco da nova ligacao (uma vez); arrecadacao = x adimplencia.
"""
from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from app.api.schemas import SubBacia, Unidade


def faturamento_direto(sb: "SubBacia", unidade: "Unidade") -> float:
    return sb.comercial.fat_agua * unidade.paridade


def arrecadacao_direta(sb: "SubBacia", unidade: "Unidade") -> float:
    return sb.comercial.arr_agua * unidade.paridade


def faturamento_indireto(sb: "SubBacia", unidade: "Unidade") -> float:
    return sb.coleta.ligacoes * unidade.preco_nova_ligacao


def arrecadacao_indireta(sb: "SubBacia", unidade: "Unidade") -> float:
    return faturamento_indireto(sb, unidade) * sb.comercial.adimplencia


def receita_direta(sb: "SubBacia", unidade: "Unidade", cenario: str) -> float:
    return faturamento_direto(sb, unidade) if cenario == "faturamento" else arrecadacao_direta(sb, unidade)


def receita_indireta(sb: "SubBacia", unidade: "Unidade", cenario: str) -> float:
    return faturamento_indireto(sb, unidade) if cenario == "faturamento" else arrecadacao_indireta(sb, unidade)
