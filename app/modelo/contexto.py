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
    expansao: dict = field(default_factory=dict)   # sistema -> var de decisao: L/s (continua) OU n de pacotes (inteira)

    def pacote_ls(self, sis: str):
        """Tamanho do pacote de expansao da ETE (L/s), ou None se expansao continua."""
        return getattr(self.sistemas[sis], "pacote_expansao_ls", None) or None

    def expansao_ls(self, sis: str):
        """Expressao da expansao em L/s: var continua, ou n_pacotes x tamanho_pacote."""
        pac = self.pacote_ls(sis)
        return self.expansao[sis] * pac if pac else self.expansao[sis]

    def preco_expansao(self, sis: str) -> float:
        """Custo por unidade da variavel de decisao (por pacote, ou por L/s)."""
        cfg = self.sistemas[sis]
        pac = self.pacote_ls(sis)
        if not pac:
            return cfg.preco_unit_expansao_ete
        preco_pac = getattr(cfg, "preco_pacote_expansao", None)
        return preco_pac if preco_pac is not None else cfg.preco_unit_expansao_ete * pac

    def expansao_ls_valor(self, sis: str) -> float:
        """Expansao realizada em L/s, ja resolvida (pos-solver)."""
        pac = self.pacote_ls(sis)
        v = self.expansao[sis].solution_value()
        return v * pac if pac else v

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
