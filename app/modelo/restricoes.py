"""Restricoes do MILP. Cada bloco e uma regra de negocio do problema."""
from __future__ import annotations
from app.calculos import custos, vazao, cobertura
from app.modelo.contexto import Contexto


def capex_total_expr(ctx: Contexto):
    """CAPEX total = componentes construidos + expansao de ETE."""
    s = ctx.solver
    componentes = s.Sum(
        ctx.construido(no, "transporte") * custos.capex_transporte(ctx.sub[no], ctx.precos)
        + ctx.construido(no, "coleta") * custos.capex_coleta(ctx.sub[no], ctx.precos)
        for no in ctx.nos)
    expansao = s.Sum(ctx.expansao[sis] * ctx.sistemas[sis].preco_unit_expansao_ete
                     for sis in ctx.sistemas_ativos)
    return componentes + expansao


def adicionar_restricoes(ctx: Contexto) -> None:
    s = ctx.solver
    meses = ctx.meses
    H = meses[-1]
    p = ctx.params

    # 1) inicio unico + cabe no horizonte
    for no in ctx.nos:
        for comp in ("transporte", "coleta"):
            s.Add(ctx.construido(no, comp) <= 1)
            dur = ctx.dur(no, comp)
            for m in meses:
                if m + dur - 1 > H:
                    s.Add(ctx.start[(no, comp, m)] == 0)

    # 2) acoplamentos: coleta exige transporte; cascata exige transporte a jusante
    for no in ctx.nos:
        s.Add(ctx.construido(no, "coleta") <= ctx.construido(no, "transporte"))
        for jus in ctx.sub[no].jusante:
            if jus in ctx.nos:
                s.Add(ctx.construido(no, "transporte") <= ctx.construido(jus, "transporte"))

    # 3) obras obrigatorias / forcadas
    for (no, comp) in ctx.forcar:
        if no in ctx.nos:
            s.Add(ctx.construido(no, comp) == 1)

    # 4) capacidade da ETE + expansao (por sistema)
    for sis in ctx.sistemas_ativos:
        cfg = ctx.sistemas[sis]
        disponivel = cfg.capacidade_nominal_ls - cfg.vazao_operacao_atual_ls
        carga = s.Sum(ctx.construido(no, "coleta") * vazao.vazao_incremental(ctx.sub[no])
                      for no in ctx.nos if ctx.sub[no].sistema == sis)
        s.Add(carga <= disponivel + ctx.expansao[sis])

    # 5) CAPEX = limitador de selecao
    capex_total = capex_total_expr(ctx)
    s.Add(capex_total >= p.capex_minimo)
    if p.capex_disponivel is not None:
        s.Add(capex_total <= p.capex_disponivel)

    # 6) cobertura (incremento) em intervalo
    incremento = s.Sum(ctx.construido(no, "coleta") * cobertura.incremento_cobertura_pp(ctx.sub[no], ctx.unidade)
                       for no in ctx.nos)
    s.Add(incremento >= p.cobertura_min_pp)
    s.Add(incremento <= p.cobertura_max_pp)

    # 7) (so modo mensal) teto de CAPEX por mes + paralelismo
    if p.modo == "mensal":
        for m in meses:
            gasto = []
            for no in ctx.nos:
                for comp in ("transporte", "coleta"):
                    dur = ctx.dur(no, comp)
                    capex_obra = (custos.capex_transporte(ctx.sub[no], ctx.precos) if comp == "transporte"
                                  else custos.capex_coleta(ctx.sub[no], ctx.precos))
                    ativa = s.Sum(ctx.start[(no, comp, k)] for k in range(max(1, m - dur + 1), m + 1))
                    gasto.append(ativa * (capex_obra / dur))
            s.Add(s.Sum(gasto) <= p.teto_capex_mensal)

        if p.max_obras_paralelas is not None:
            for m in meses:
                ativas = []
                for no in ctx.nos:
                    for comp in ("transporte", "coleta"):
                        dur = ctx.dur(no, comp)
                        ativas.append(s.Sum(ctx.start[(no, comp, k)] for k in range(max(1, m - dur + 1), m + 1)))
                s.Add(s.Sum(ativas) <= p.max_obras_paralelas)
