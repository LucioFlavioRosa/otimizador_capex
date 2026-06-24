"""CAPEX e OPEX. Mexa aqui quando mudar a forma de calcular custos.

CAPEX = preco_unitario x quantidade, por componente.
CAPEX de Coleta = Rede + Ligacoes ; CAPEX de Transporte = EEE + LR + CT.
"""
from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from app.api.schemas import SubBacia, PrecosCapex


def capex_coleta(sb: "SubBacia", precos: "PrecosCapex") -> float:
    return sb.coleta.rede_m * precos.rede + sb.coleta.ligacoes * precos.ligacao


def capex_transporte(sb: "SubBacia", precos: "PrecosCapex") -> float:
    return (sb.transporte.eee_ls * precos.eee
            + sb.transporte.lr_m * precos.lr
            + sb.transporte.ct_m * precos.ct)


def opex_anual(sb: "SubBacia") -> float:
    return sb.opex.energia + sb.opex.quimicos
