"""Analises de apoio: obras obrigatorias e custo de impor uma obra (what-if)."""
from __future__ import annotations
from app.calculos import vpl
from app.nucleo import orquestrador


def subbacias_obrigatorias(req) -> list:
    return [s.id for s in req.sub_bacias if s.obrigatoria]


def custo_de_forcar_obra(req, no: str) -> dict:
    """Compara o plano SEM e COM a obra imposta, medindo o custo em VPL e o
    ganho em cobertura. Autossuficiente: ignora o flag 'obrigatoria' desta obra
    e controla a inclusao explicitamente."""
    cen = req.parametros.cenario
    sub = {s.id: s for s in req.sub_bacias}
    vpl_isolado = vpl.vpl_coleta(sub[no], req.unidade, req.precos_capex, cen)["vpl"]

    extra = [c for c in req.parametros.forcar_componentes if (tuple(c)[0] != no)]
    r_sem = orquestrador.otimizar(req, override_forcar=extra, override_desconsiderar={no})
    r_com = orquestrador.otimizar(req, override_forcar=extra + [(no, "coleta")], override_desconsiderar={no})

    if "erro" in r_sem or "erro" in r_com:
        return {"obra": no, "cenario": cen, "vpl_da_obra_isolada": round(vpl_isolado, 1),
                "erro_sem": r_sem.get("erro"), "erro_com": r_com.get("erro")}

    return {
        "obra": no, "cenario": cen,
        "vpl_da_obra_isolada": round(vpl_isolado, 1),
        "entraria_pelo_merito": bool(vpl_isolado > 0),
        "selecionada_sem_imposicao": any(o["sub_bacia"] == no and o["componente"] == "coleta"
                                         for o in r_sem["cronograma"]),
        "plano_sem": {"vpl_total": r_sem["vpl_total"],
                      "cobertura_final_pct": r_sem["indicadores"]["cobertura_final_pct"],
                      "obras": len(r_sem["cronograma"])},
        "plano_com": {"vpl_total": r_com["vpl_total"],
                      "cobertura_final_pct": r_com["indicadores"]["cobertura_final_pct"],
                      "obras": len(r_com["cronograma"])},
        "custo_vpl_da_imposicao": round(r_sem["vpl_total"] - r_com["vpl_total"], 1),
        "ganho_cobertura_pp": round(r_com["indicadores"]["cobertura_final_pct"]
                                    - r_sem["indicadores"]["cobertura_final_pct"], 2),
    }
