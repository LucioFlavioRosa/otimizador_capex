"""Contrato da API (Pydantic): o que o BACKEND envia e o que recebe de volta.

Os dados das sub-bacias NAO ficam no codigo: chegam aqui, validados, no request.
"""
from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field

# ----------------------------- ENTRADA --------------------------------------


class Coleta(BaseModel):
    rede_m: float
    ligacoes: int


class Transporte(BaseModel):
    eee_ls: float = 0
    lr_m: float = 0
    ct_m: float = 0


class Comercial(BaseModel):
    fat_agua: float            # faturamento anual de agua (k R$)
    arr_agua: float            # arrecadacao anual de agua (k R$)
    adimplencia: float = 1.0
    economias: int = 0


class Opex(BaseModel):
    energia: float = 0
    quimicos: float = 0


class SubBacia(BaseModel):
    id: str
    sistema: str
    unidade: str
    bloco: str = ""
    municipio: str = ""
    populacao: int
    vazao_contrib_ete_ls: Optional[float] = None   # se ausente, calcula das ligacoes
    coleta: Coleta
    transporte: Transporte
    comercial: Comercial
    opex: Opex = Field(default_factory=Opex)
    obrigatoria: bool = False
    jusante: list[str] = Field(default_factory=list)   # cascata (coletoria)
    duracao_transporte_meses: int = 6
    duracao_coleta_meses: int = 6


class Sistema(BaseModel):
    id: str
    ete: str = ""
    capacidade_nominal_ls: float = Field(ge=0)
    vazao_operacao_atual_ls: float = Field(ge=0)
    preco_unit_expansao_ete: float = Field(ge=0)    # preco nao pode ser negativo (modelo ficaria ilimitado)
    # Expansao modular (opcional): a ETE expande em PACOTES, nao L/s isolados.
    # Para expansao continua (legado), OMITA estes campos. Se informados, devem ser > 0.
    pacote_expansao_ls: Optional[float] = Field(default=None, gt=0)      # tamanho do modulo (L/s)
    preco_pacote_expansao: Optional[float] = Field(default=None, gt=0)   # custo por pacote; default = preco_unit_expansao_ete * pacote_expansao_ls


class Unidade(BaseModel):
    nome: str
    paridade: float = 1.0
    preco_nova_ligacao: float
    anos_concessao: int = 35
    taxa_desconto_anual: float = 0.10
    populacao_total: int
    cobertura_atual_pct: float = 0.0


class PrecosCapex(BaseModel):
    rede: float
    ligacao: float
    eee: float
    lr: float
    ct: float


class Parametros(BaseModel):
    cenario: Literal["faturamento", "arrecadacao"] = "faturamento"
    modo: Literal["mensal", "anual"] = "mensal"
    capex_disponivel: Optional[float] = None        # LIMITADOR de selecao
    capex_minimo: float = 0.0
    cobertura_min_pp: float = 0.0
    cobertura_max_pp: float = 100.0
    max_obras_paralelas: Optional[int] = None
    horizonte_meses: int = 36
    filtros: dict[str, list[str]] = Field(default_factory=dict)
    forcar_componentes: list[tuple[str, str]] = Field(default_factory=list)
    desconsiderar_obrigatorias: list[str] = Field(default_factory=list)


class OtimizacaoRequest(BaseModel):
    unidade: Unidade
    precos_capex: PrecosCapex
    sistemas: list[Sistema]
    sub_bacias: list[SubBacia]
    parametros: Parametros = Field(default_factory=Parametros)

# ------------------------------ SAIDA ---------------------------------------


class Indicadores(BaseModel):
    capex_total: float = 0
    capex_expansao_ete: float = 0
    vp_receita_direta: float = 0
    vp_receita_indireta: float = 0
    vp_opex: float = 0
    incremento_cobertura_pp: float = 0
    cobertura_final_pct: float = 0
    qtd_novas_ligacoes: int = 0
    extensao_rede_m: float = 0
    vazao_incremental_ls: float = 0


class Obra(BaseModel):
    model_config = {"extra": "allow"}   # quantidades/financeiro/operacional variam por componente
    sub_bacia: str
    componente: str
    sistema: str
    bloco: str = ""
    municipio: str = ""
    obrigatoria: bool = False
    mes_inicio: int
    mes_fim: int
    duracao_meses: int
    capex: float


class NaoSelecionada(BaseModel):
    model_config = {"extra": "allow"}   # motivo_exclusao (explicabilidade)
    sub_bacia: str
    vpl_coleta: float
    capex_total: float
    incremento_cobertura_pp: float
    obrigatoria: bool = False


class PlanoResposta(BaseModel):
    model_config = {"extra": "allow"}
    cenario: str
    unidade: str
    modo: str
    status: str
    vpl_total: float = 0
    indicadores: Indicadores = Field(default_factory=Indicadores)
    expansao_ete_ls: dict[str, float] = Field(default_factory=dict)
    expansao_ete_pacotes: dict[str, int] = Field(default_factory=dict)   # so para sistemas modulares
    cronograma: list[Obra] = Field(default_factory=list)
    nao_selecionadas: list[NaoSelecionada] = Field(default_factory=list)
