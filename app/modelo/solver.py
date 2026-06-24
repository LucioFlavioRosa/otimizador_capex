"""Cria e roda o solver (SCIP/HiGHS/Gurobi) e extrai a solucao.

Trocar de solver = mudar o nome ('SCIP' -> 'HIGHS'). O resto nao muda.
"""
from __future__ import annotations
from ortools.linear_solver import pywraplp
from app.calculos import custos, vazao, cobertura, vpl
from app.modelo.contexto import Contexto
from app.modelo import explicabilidade


def criar_solver(nome: str = "SCIP", timeout_s: float | None = None):
    solver = pywraplp.Solver.CreateSolver(nome)
    if solver is None:
        raise RuntimeError(f"Solver '{nome}' indisponivel no OR-Tools.")
    if timeout_s:
        solver.set_time_limit(int(timeout_s * 1000))
    return solver


def resolver(ctx: Contexto) -> dict:
    status = ctx.solver.Solve()
    if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        return {"erro": "Sem solucao viavel.", "status": "INVIAVEL",
                "cenario": ctx.params.cenario, "unidade": ctx.unidade.nome,
                "modo": ctx.params.modo, "vpl_total": 0.0, "cronograma": [],
                "nao_selecionadas": [], "indicadores": {}, "expansao_ete_ls": {}}
    return _extrair(ctx, status)


def _extrair(ctx: Contexto, status) -> dict:
    p = ctx.params
    out = {
        "cenario": p.cenario, "unidade": ctx.unidade.nome, "modo": p.modo,
        "status": "OTIMO" if status == pywraplp.Solver.OPTIMAL else "VIAVEL",
        "vpl_total": round(ctx.solver.Objective().Value(), 2),
        "indicadores": {"capex_total": 0.0, "capex_expansao_ete": 0.0,
                        "vp_receita_direta": 0.0, "vp_receita_indireta": 0.0, "vp_opex": 0.0,
                        "incremento_cobertura_pp": 0.0, "cobertura_final_pct": 0.0,
                        "qtd_novas_ligacoes": 0, "extensao_rede_m": 0, "vazao_incremental_ls": 0.0},
        "expansao_ete_ls": {s: round(ctx.expansao_ls_valor(s), 2) for s in ctx.sistemas_ativos},
        "expansao_ete_pacotes": {s: int(round(ctx.expansao[s].solution_value()))
                                 for s in ctx.sistemas_ativos if ctx.pacote_ls(s)},
        "cronograma": [], "nao_selecionadas": [],
    }

    for no in sorted(ctx.nos):
        sb = ctx.sub[no]
        for comp in ("transporte", "coleta"):
            for m in ctx.meses:
                if ctx.start[(no, comp, m)].solution_value() > 0.5:
                    out["cronograma"].append(_obra(ctx, sb, comp, m))
                    capex_obra = (custos.capex_transporte(sb, ctx.precos) if comp == "transporte"
                                  else custos.capex_coleta(sb, ctx.precos))
                    out["indicadores"]["capex_total"] += capex_obra
                    if comp == "coleta":
                        v = vpl.vpl_coleta(sb, ctx.unidade, ctx.precos, p.cenario)
                        ind = out["indicadores"]
                        ind["vp_receita_direta"] += v["vp_receita_dir"]
                        ind["vp_receita_indireta"] += v["vp_receita_ind"]
                        ind["vp_opex"] += v["vp_opex"]
                        ind["incremento_cobertura_pp"] += cobertura.incremento_cobertura_pp(sb, ctx.unidade)
                        ind["qtd_novas_ligacoes"] += sb.coleta.ligacoes
                        ind["extensao_rede_m"] += sb.coleta.rede_m
                        ind["vazao_incremental_ls"] += vazao.vazao_incremental(sb)

    capex_exp = sum(ctx.expansao[s].solution_value() * ctx.preco_expansao(s)
                    for s in ctx.sistemas_ativos)
    out["indicadores"]["capex_expansao_ete"] = capex_exp
    out["indicadores"]["capex_total"] += capex_exp
    out["indicadores"]["cobertura_final_pct"] = (ctx.unidade.cobertura_atual_pct
                                                 + out["indicadores"]["incremento_cobertura_pp"])
    for k, val in out["indicadores"].items():
        out["indicadores"][k] = round(val, 2) if isinstance(val, float) else val

    coletas = {o["sub_bacia"] for o in out["cronograma"] if o["componente"] == "coleta"}
    for no in sorted(ctx.nos):
        if no not in coletas:
            sb = ctx.sub[no]
            out["nao_selecionadas"].append({
                "sub_bacia": no,
                "vpl_coleta": round(vpl.vpl_coleta(sb, ctx.unidade, ctx.precos, p.cenario)["vpl"], 1),
                "capex_total": round(custos.capex_transporte(sb, ctx.precos) + custos.capex_coleta(sb, ctx.precos), 1),
                "incremento_cobertura_pp": round(cobertura.incremento_cobertura_pp(sb, ctx.unidade), 2),
                "obrigatoria": bool(sb.obrigatoria)})

    out["cronograma"].sort(key=lambda x: (x["mes_inicio"], x["sub_bacia"]))
    explicabilidade.anexar_explicabilidade(ctx, out)
    return out


def _obra(ctx: Contexto, sb, comp: str, m: int) -> dict:
    dur = ctx.dur(sb.id, comp)
    capex_obra = (custos.capex_transporte(sb, ctx.precos) if comp == "transporte"
                  else custos.capex_coleta(sb, ctx.precos))
    obra = {
        "sub_bacia": sb.id, "componente": comp, "sistema": sb.sistema,
        "bloco": sb.bloco, "municipio": sb.municipio,
        "obrigatoria": bool(sb.obrigatoria) and comp == "coleta",
        "mes_inicio": m, "mes_fim": m + dur - 1, "duracao_meses": dur,
        "capex": round(capex_obra, 2),
    }
    if comp == "transporte":
        obra["quantidades"] = {"eee_ls": sb.transporte.eee_ls, "lr_m": sb.transporte.lr_m, "ct_m": sb.transporte.ct_m}
        obra["capex_detalhe"] = {"eee": round(sb.transporte.eee_ls * ctx.precos.eee, 2),
                                 "lr": round(sb.transporte.lr_m * ctx.precos.lr, 2),
                                 "ct": round(sb.transporte.ct_m * ctx.precos.ct, 2)}
    else:
        from app.calculos import receitas
        obra["quantidades"] = {"rede_m": sb.coleta.rede_m, "ligacoes": sb.coleta.ligacoes,
                               "economias": sb.comercial.economias}
        obra["capex_detalhe"] = {"rede": round(sb.coleta.rede_m * ctx.precos.rede, 2),
                                 "ligacao": round(sb.coleta.ligacoes * ctx.precos.ligacao, 2)}
        v = vpl.vpl_coleta(sb, ctx.unidade, ctx.precos, ctx.params.cenario)
        obra["financeiro"] = {
            "vpl": round(v["vpl"], 2),
            "receita_direta_anual": round(receitas.receita_direta(sb, ctx.unidade, ctx.params.cenario), 2),
            "receita_indireta_1x": round(receitas.receita_indireta(sb, ctx.unidade, ctx.params.cenario), 2),
            "opex_anual": round(custos.opex_anual(sb), 2),
            "adimplencia": sb.comercial.adimplencia}
        obra["operacional"] = {
            "vazao_incremental_ls": round(vazao.vazao_incremental(sb), 2),
            "incremento_cobertura_pp": round(cobertura.incremento_cobertura_pp(sb, ctx.unidade), 2),
            "novas_ligacoes": sb.coleta.ligacoes}
    return obra
