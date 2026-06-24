"""Teste de integracao: precisa de ortools + pydantic instalados.

Marcado para pular automaticamente se as libs nao estiverem disponiveis.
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


def test_otimiza_anual_seleciona_subconjunto():
    req = _req()
    req.parametros.modo = "anual"
    req.parametros.capex_disponivel = 3000.0
    r = orquestrador.otimizar(req)
    assert r["status"] in ("OTIMO", "VIAVEL")
    assert r["indicadores"]["capex_total"] <= 3000.0 + 1e-6
    # com orcamento apertado, deve sobrar obra nao selecionada
    assert len(r["nao_selecionadas"]) >= 1
