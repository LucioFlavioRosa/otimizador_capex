"""Regressao do conceito-chave: so ha VPL quando o esgoto faz o caminho COMPLETO.

A receita esta atrelada a variavel de Coleta, mas a Coleta so e alcancavel se o
Transporte da propria sub-bacia e o Transporte de TODA a cascata a jusante (ate a
ETE) estiverem construidos. Estes testes blindam esse acoplamento: se alguem
afrouxar/remover as restricoes de cascata em restricoes.py, o VPL passaria a
remunerar coleta isolada e estes testes quebram.
"""
import pytest

pytest.importorskip("ortools")
pytest.importorskip("pydantic")

from app.api.schemas import OtimizacaoRequest
from app.nucleo import orquestrador
import json
import pathlib


def _req():
    p = pathlib.Path(__file__).resolve().parents[2] / "exemplo_request.json"
    return OtimizacaoRequest(**json.loads(p.read_text(encoding="utf-8")))


def _jusante_transitivo(sub_bacias, raiz):
    """Fecho transitivo da cascata a jusante de 'raiz' (todo o caminho ate a ETE)."""
    por_id = {s.id: s for s in sub_bacias}
    visto, pilha = set(), list(por_id[raiz].jusante)
    while pilha:
        no = pilha.pop()
        if no in visto or no not in por_id:
            continue
        visto.add(no)
        pilha.extend(por_id[no].jusante)
    return visto


def _por_componente(resultado):
    """{ 'coleta': {ids...}, 'transporte': {ids...} } a partir do cronograma."""
    sel = {"coleta": set(), "transporte": set()}
    for obra in resultado["cronograma"]:
        sel[obra["componente"]].add(obra["sub_bacia"])
    return sel


def test_coleta_forca_cascata_completa_ate_ete():
    """Forcando a coleta de SB05 (montante), o transporte de toda a cascata a
    jusante (SB02 -> SB01 -> ETE) deve ser obrigatoriamente construido."""
    req = _req()
    req.parametros.modo = "anual"
    req.parametros.capex_disponivel = 1e9          # orcamento folgado: isolar o efeito da cascata
    req.parametros.cobertura_min_pp = 0.0
    # garante apenas SB05 forcada; remove a obrigatoria SB07 do request
    for sb in req.sub_bacias:
        sb.obrigatoria = False

    r = orquestrador.otimizar(req, override_forcar=[("SB05", "coleta")])
    assert r["status"] in ("OTIMO", "VIAVEL")

    sel = _por_componente(r)
    assert "SB05" in sel["coleta"], "a coleta forcada de SB05 deveria estar no plano"
    # SB05 exige seu proprio transporte + toda a cascata a jusante
    esperado_transporte = {"SB05"} | _jusante_transitivo(req.sub_bacias, "SB05")
    faltando = esperado_transporte - sel["transporte"]
    assert not faltando, f"caminho de transporte incompleto ate a ETE; faltou: {faltando}"


def test_invariante_caminho_completo_no_otimo():
    """No otimo natural (sem forcar nada), o invariante vale para QUALQUER sub-bacia
    que o solver escolher coletar: coleta(no) => transporte(no) e transporte de todo
    o jusante. Isso prova que nenhuma receita e capturada sem o caminho completo."""
    req = _req()
    req.parametros.modo = "anual"
    req.parametros.capex_disponivel = 3000.0
    r = orquestrador.otimizar(req)
    assert r["status"] in ("OTIMO", "VIAVEL")

    sel = _por_componente(r)
    assert sel["coleta"], "o cenario de exemplo deveria selecionar ao menos uma coleta"
    for no in sel["coleta"]:
        assert no in sel["transporte"], f"coleta de {no} sem transporte proprio"
        caminho = _jusante_transitivo(req.sub_bacias, no)
        faltando = caminho - sel["transporte"]
        assert not faltando, f"coleta de {no} sem caminho completo ate a ETE; faltou: {faltando}"


def test_coleta_sem_caminho_nao_gera_vpl_isolado():
    """Contraprova (afirmacao forte): se o orcamento nao cobre o caminho completo de
    SB05 (transp SB05 + SB02 + SB01 + a propria coleta), entao SB05 NAO pode ser
    coletada de jeito nenhum -- nao ha como capturar seu VPL coletando 'isolado'."""
    req = _req()
    req.parametros.modo = "anual"
    req.parametros.cobertura_min_pp = 0.0
    for sb in req.sub_bacias:
        sb.obrigatoria = False
    from app.calculos import custos
    por_id = {s.id: s for s in req.sub_bacias}
    t = lambda i: custos.capex_transporte(por_id[i], req.precos_capex)
    caminho_sb05 = _jusante_transitivo(req.sub_bacias, "SB05")          # {SB02, SB01}
    custo_caminho_completo = (t("SB05") + sum(t(j) for j in caminho_sb05)
                              + custos.capex_coleta(por_id["SB05"], req.precos_capex))
    # orcamento estritamente abaixo do caminho completo de SB05
    req.parametros.capex_disponivel = custo_caminho_completo - 1.0

    r = orquestrador.otimizar(req, override_forcar=[])
    assert r["status"] in ("OTIMO", "VIAVEL")
    sel = _por_componente(r)
    assert "SB05" not in sel["coleta"], (
        "SB05 foi coletada com orcamento insuficiente para o caminho completo -- "
        "isso significaria VPL capturado sem coleta->transporte->cascata->ETE")
