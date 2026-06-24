"""Orquestra o caso de uso: dados -> calculos -> modelo -> resultado.

E o equivalente ao antigo 'otimizar(...)', agora montando o Contexto a partir
do request e chamando as camadas de modelo na ordem.
"""
from __future__ import annotations
from app.modelo.contexto import Contexto
from app.modelo import variaveis, restricoes, objetivo, solver as solver_mod
from app.nucleo.config import settings

_CAMPO_FILTRO = {"sistemas": "sistema", "unidades": "unidade", "blocos": "bloco", "municipios": "municipio"}


def _passa_filtro(sb, filtros) -> bool:
    for chave, valores in (filtros or {}).items():
        campo = _CAMPO_FILTRO.get(chave)
        if campo and getattr(sb, campo) not in valores:
            return False
    return True


def montar_contexto(req, override_forcar=None, override_desconsiderar=None) -> Contexto:
    p = req.parametros
    sub = {s.id: s for s in req.sub_bacias}
    sistemas = {s.id: s for s in req.sistemas}
    nos = [s.id for s in req.sub_bacias if _passa_filtro(s, p.filtros)]

    desconsiderar = set(override_desconsiderar if override_desconsiderar is not None
                        else p.desconsiderar_obrigatorias)
    forcar = set(tuple(x) for x in (override_forcar if override_forcar is not None
                                    else p.forcar_componentes))
    for no in nos:
        if sub[no].obrigatoria and no not in desconsiderar:
            forcar.add((no, "coleta"))

    horizonte = 1 if p.modo == "anual" else p.horizonte_meses
    meses = list(range(1, horizonte + 1))
    s = solver_mod.criar_solver(settings.solver, settings.timeout_s)
    return Contexto(solver=s, nos=nos, sub=sub, sistemas=sistemas, unidade=req.unidade,
                    precos=req.precos_capex, params=p, meses=meses, forcar=forcar)


def otimizar(req, override_forcar=None, override_desconsiderar=None) -> dict:
    ctx = montar_contexto(req, override_forcar, override_desconsiderar)
    variaveis.criar_variaveis(ctx)
    restricoes.adicionar_restricoes(ctx)
    objetivo.definir_objetivo(ctx)
    return solver_mod.resolver(ctx)
