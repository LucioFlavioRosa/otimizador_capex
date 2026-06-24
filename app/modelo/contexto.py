"""Contexto compartilhado entre variaveis/restricoes/objetivo/solver.

Carrega o solver, os dados ja filtrados e as variaveis de decisao criadas.
"""
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class Contexto:
    solver: object
    nos: list                 # ids das sub-bacias no universo (apos filtros)
    sub: dict                 # id -> SubBacia
    sistemas: dict            # id -> Sistema
    unidade: object           # Unidade
    precos: object            # PrecosCapex
    params: object            # Parametros
    meses: list               # [1..H]  (no modo anual, [1])
    forcar: set               # {(no, "coleta"/"transporte")}
    start: dict = field(default_factory=dict)      # (no, comp, mes) -> var binaria
    expansao: dict = field(default_factory=dict)   # sistema -> var continua (L/s)

    def dur(self, no: str, comp: str) -> int:
        """Prazo de obra. No modo anual e sempre 1 (o prazo e ignorado)."""
        if self.params.modo == "anual":
            return 1
        sb = self.sub[no]
        return sb.duracao_transporte_meses if comp == "transporte" else sb.duracao_coleta_meses

    def construido(self, no: str, comp: str):
        """Expressao 0/1: o componente foi construido (soma dos inicios)."""
        return self.solver.Sum(self.start[(no, comp, m)] for m in self.meses)

    @property
    def sistemas_ativos(self) -> list:
        return sorted({self.sub[n].sistema for n in self.nos})
