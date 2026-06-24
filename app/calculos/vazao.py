"""Vazao de esgoto (componente ETE). Mexa aqui para mudar calcular vs imputar.

Se a sub-bacia traz 'vazao_contrib_ete_ls', usa esse valor (imputado).
Senao, estima das ligacoes (PONTO EM ABERTO: calcular vs imputar).
"""
from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from app.api.schemas import SubBacia

PESSOAS_POR_LIGACAO = 3.0
CONSUMO_LITROS_HAB_DIA = 300.0  # ~250-300 L/hab.dia no Brasil


def vazao_de_ligacoes(ligacoes: float) -> float:
    return ligacoes * PESSOAS_POR_LIGACAO * CONSUMO_LITROS_HAB_DIA / 86_400.0


def vazao_incremental(sb: "SubBacia") -> float:
    if getattr(sb, "vazao_contrib_ete_ls", None) is not None:
        return sb.vazao_contrib_ete_ls
    return vazao_de_ligacoes(sb.coleta.ligacoes)
