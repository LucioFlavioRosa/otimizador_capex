"""Explicabilidade do plano: TRAVAS (restricoes ativas) e o PORQUE de cada obra.

Acrescenta ao resultado as condicoes de contorno que levaram a selecao e o motivo
de cada obra entrar / ficar de fora. Tudo e derivado do proprio resultado ja
extraido + dados do Contexto (nao precisa do solver), entao da uma visao completa
de explicabilidade sem custo extra de otimizacao.
"""
from __future__ import annotations
from app.calculos import vazao, vpl
from app.modelo.contexto import Contexto

TOL = 1e-3


def anexar_explicabilidade(ctx: Contexto, out: dict) -> dict:
    p = ctx.params
    cenario = p.cenario
    capex_disponivel = p.capex_disponivel
    capex_minimo = p.capex_minimo
    cmin, cmax = p.cobertura_min_pp, p.cobertura_max_pp

    ind = out["indicadores"]
    cronograma = out["cronograma"]
    coletas = {o["sub_bacia"] for o in cronograma if o["componente"] == "coleta"}
    nos = sorted({o["sub_bacia"] for o in cronograma}
                 | {x["sub_bacia"] for x in out.get("nao_selecionadas", [])})
    sistemas_ativos = sorted({ctx.sub[n].sistema for n in nos})
    # passa_por[n] = sub-bacias a montante cujo esgoto escoa por n (rumo a ETE)
    passa_por = {n: [m for m in nos if n in ctx.sub[m].jusante] for n in nos}
    inc = ind["incremento_cobertura_pp"]

    def _vpl(no):
        return vpl.vpl_coleta(ctx.sub[no], ctx.unidade, ctx.precos, cenario)["vpl"]

    def _ete(sis):
        return getattr(ctx.sistemas[sis], "ete", "") or f"ETE-{sis}"

    travas = []
    # CAPEX disponivel (teto) -- a principal trava de selecao
    capex_trava = False
    if capex_disponivel is not None:
        folga = capex_disponivel - ind["capex_total"]
        capex_trava = folga <= TOL
        travas.append({"restricao": "CAPEX disponivel (teto)", "tipo": "<=",
                       "valor": round(ind["capex_total"], 2), "limite": round(capex_disponivel, 2),
                       "folga": round(folga, 2), "ativa": capex_trava,
                       "interpretacao": ("orcamento ESGOTADO -> o CAPEX e a trava que corta as obras"
                                         if capex_trava else f"sobra de {folga:.1f}k (CAPEX nao foi a trava)")})
    # CAPEX minimo (se usado)
    if capex_minimo and capex_minimo > 0:
        folga = ind["capex_total"] - capex_minimo
        travas.append({"restricao": "CAPEX minimo", "tipo": ">=",
                       "valor": round(ind["capex_total"], 2), "limite": round(capex_minimo, 2),
                       "folga": round(folga, 2), "ativa": folga <= TOL,
                       "interpretacao": ("forcou investir pelo menos o minimo" if folga <= TOL
                                         else "acima do minimo (nao foi trava)")})
    # Cobertura (incremento) em intervalo
    ativa_min = (inc - cmin) <= TOL
    ativa_max = (cmax - inc) <= TOL
    travas.append({"restricao": "Cobertura (incremento p.p.)", "tipo": "intervalo",
                   "valor": round(inc, 2), "limite_min": cmin, "limite_max": cmax,
                   "folga_min": round(inc - cmin, 2), "folga_max": round(cmax - inc, 2),
                   "ativa": ativa_min or ativa_max,
                   "interpretacao": ("no PISO de cobertura -> a meta minima puxou obras (mesmo de baixo VPL)"
                                     if ativa_min else
                                     "no TETO de cobertura -> o maximo barrou obras de entrar"
                                     if ativa_max else
                                     "dentro do intervalo (cobertura nao foi trava)")})
    # Capacidade da ETE por sistema
    for sis in sistemas_ativos:
        cfg = ctx.sistemas[sis]
        disp = cfg.capacidade_nominal_ls - cfg.vazao_operacao_atual_ls
        carga = sum(vazao.vazao_incremental(ctx.sub[no]) for no in coletas
                    if ctx.sub[no].sistema == sis)
        exp = out.get("expansao_ete_ls", {}).get(sis, 0.0)
        # 'ativa' = capacidade (ja somada a expansao) realmente NO LIMITE. Em expansao
        # MODULAR, comprar um pacote inteiro pode deixar sobra -> a restricao nao fica
        # no limite e nao deve ser marcada como ativa (evita falso-positivo).
        folga_pos_exp = disp + exp - carga
        ativa = folga_pos_exp <= 1e-6
        if exp > 1e-6:
            interp = (f"ETE expandiu {exp:.1f} L/s: carga {carga:.1f} superou a folga base {disp:.1f}"
                      + ("; no limite apos a expansao" if ativa
                         else f"; sobra de {folga_pos_exp:.1f} L/s (pacote inteiro)"))
        elif ativa:
            interp = f"ETE no limite: carga {carga:.1f} ~ folga {disp:.1f} L/s"
        else:
            interp = f"folga de {disp - carga:.1f} L/s (ETE nao foi trava)"
        travas.append({"restricao": f"Capacidade ETE ({sis})", "tipo": "<=",
                       "carga_ls": round(carga, 2), "disponivel_ls": round(disp, 2),
                       "expansao_ls": round(exp, 2), "ativa": ativa,
                       "interpretacao": interp})

    out["travas"] = travas
    out["travas_ativas"] = [t["restricao"] for t in travas if t.get("ativa")]

    # MOTIVO de cada obra escolhida
    for o in cronograma:
        no = o["sub_bacia"]; sb = ctx.sub[no]; v = _vpl(no)
        if o["componente"] == "coleta":
            if sb.obrigatoria:
                o["motivo_selecao"] = "MANDATO (obrigatoria): entra independente do VPL"
            elif v > 0:
                o["motivo_selecao"] = f"MERITO: VPL positivo (+{v:.0f}k) e coube no CAPEX"
            else:
                o["motivo_selecao"] = "PUXADA pela meta minima de cobertura (apesar de VPL<=0)"
        else:  # transporte
            o["motivo_selecao"] = ("habilita a Coleta desta sub-bacia" if no in coletas
                                   else "PASSAGEM da cascata: leva o esgoto de montante ate a ETE")

    # DEPENDENCIA DE CASCATA: a coleta so vira VPL quando o esgoto CHEGA na ETE.
    # O transporte a jusante e construido para ESCOAR esse volume ate o tratamento.
    for o in cronograma:
        no = o["sub_bacia"]; sis = ctx.sub[no].sistema; ete = _ete(sis)
        if o["componente"] == "coleta":
            jus = [j for j in ctx.sub[no].jusante if j in nos]
            o["caminho_ate_ete"] = [no] + jus + [ete]
            if jus:
                o["dependencia_cascata"] = (
                    f"VPL so se realiza porque o esgoto chega na {ete}: "
                    f"{no} -> {' -> '.join(jus)} -> {ete}. "
                    f"Exigiu construir o transporte de {', '.join(jus)} a jusante.")
            else:
                o["dependencia_cascata"] = f"Liga direto na {ete} (sem cascata a jusante)."
        else:  # transporte
            origem = ([no] if no in coletas else []) + [m for m in passa_por.get(no, []) if m in coletas]
            origem = sorted(set(origem))
            o["escoa_coletas_de"] = origem
            o["dependencia_cascata"] = (
                f"Transporte construido para ESCOAR ate a {ete} o volume coletado de: "
                f"{', '.join(origem)}." if origem
                else f"Passagem rumo a {ete} (sem coleta a montante ainda).")

    # MOTIVO de exclusao de cada obra NAO selecionada
    for x in out.get("nao_selecionadas", []):
        vp = x["vpl_coleta"]
        if vp <= 0 and not x["obrigatoria"]:
            x["motivo_exclusao"] = "VPL <= 0 (deficitaria): so entraria por mandato"
        elif capex_trava:
            x["motivo_exclusao"] = "VPL>0, mas o orcamento (CAPEX) esgotou -> cortada pela trava de CAPEX"
        elif ativa_max:
            x["motivo_exclusao"] = "barrada pelo TETO de cobertura"
        else:
            x["motivo_exclusao"] = "nao priorizada (VPL menor frente as escolhidas dado o orcamento)"
    return out
