"""Incremento de cobertura (p.p.). Mexa aqui para mudar a metrica de cobertura."""
from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from app.api.schemas import SubBacia, Unidade


def incremento_cobertura_pp(sb: "SubBacia", unidade: "Unidade") -> float:
    return 100.0 * sb.populacao / unidade.populacao_total
