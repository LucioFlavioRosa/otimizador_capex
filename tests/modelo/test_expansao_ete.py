"""Expansao modular da ETE: a estacao expande em PACOTES (ex.: 50 L/s), nao L/s
isolados, e o tamanho/preco do pacote varia por sistema (cap. 6 e 10 do detalhamento).

Comportamento esperado:
- sem 'pacote_expansao_ls' -> expansao continua (legado, retrocompativel);
- com 'pacote_expansao_ls' -> n inteiro de pacotes, arredondando a carga PARA CIMA,
  e CAPEX de expansao = n_pacotes x preco_pacote.
"""
import pytest

pytest.importorskip("ortools")
pytest.importorskip("pydantic")

from app.api.schemas import OtimizacaoRequest
from app.nucleo import orquestrador
from app.calculos import vazao
import json
import math
import pathlib


def _req():
    p = pathlib.Path(__file__).resolve().parents[2] / "exemplo_request.json"
    return OtimizacaoRequest(**json.loads(p.read_text(encoding="utf-8")))


def _pacotes_minimos_esperados(req, resultado, sistema_id):
    """ceil(deficit/pacote) a partir da carga REALMENTE selecionada -- prova que o
    solver comprou o numero MINIMO de pacotes, nao apenas um multiplo qualquer."""
    por_id = {s.id: s for s in req.sub_bacias}
    sis = next(s for s in req.sistemas if s.id == sistema_id)
    coletadas = {o["sub_bacia"] for o in resultado["cronograma"] if o["componente"] == "coleta"}
    carga = sum(vazao.vazao_incremental(por_id[no]) for no in coletadas
                if por_id[no].sistema == sistema_id)
    disponivel = sis.capacidade_nominal_ls - sis.vazao_operacao_atual_ls
    deficit = carga - disponivel
    if deficit <= 1e-9:
        return 0
    return math.ceil(deficit / sis.pacote_expansao_ls - 1e-9)


def _forca_estouro_capacidade(req):
    """Aperta a capacidade da ETE para garantir que coletar exige expansao."""
    sis = req.sistemas[0]
    # quase toda a capacidade ja em uso -> qualquer coleta estoura e exige expansao
    sis.capacidade_nominal_ls = sis.vazao_operacao_atual_ls + 1.0
    req.parametros.modo = "anual"
    req.parametros.capex_disponivel = 1e9
    # forca pelo menos uma coleta para gerar carga (e seu caminho de transporte)
    for sb in req.sub_bacias:
        sb.obrigatoria = False
    return req


def test_expansao_continua_e_o_padrao():
    """Sem pacote configurado, a expansao continua arbitraria (qualquer L/s)."""
    req = _forca_estouro_capacidade(_req())
    r = orquestrador.otimizar(req, override_forcar=[("SB02", "coleta")])
    assert r["status"] in ("OTIMO", "VIAVEL")
    assert r["indicadores"]["capex_expansao_ete"] > 0
    assert r["expansao_ete_pacotes"] == {}   # nenhum sistema modular


def test_expansao_modular_arredonda_para_pacote_inteiro():
    """Com pacote de 50 L/s, a expansao deve ser um multiplo inteiro de 50,
    cobrindo a carga (arredondamento para cima)."""
    req = _forca_estouro_capacidade(_req())
    sis = req.sistemas[0]
    sis.pacote_expansao_ls = 50.0
    sis.preco_pacote_expansao = 500.0

    r = orquestrador.otimizar(req, override_forcar=[("SB02", "coleta")])
    assert r["status"] in ("OTIMO", "VIAVEL")

    n_pac = r["expansao_ete_pacotes"][sis.id]
    exp_ls = r["expansao_ete_ls"][sis.id]
    assert n_pac >= 1, "carga estourou a capacidade: deveria comprar ao menos 1 pacote"
    assert exp_ls == pytest.approx(n_pac * 50.0)              # multiplo do pacote
    # CAPEX de expansao = n pacotes x preco do pacote
    assert r["indicadores"]["capex_expansao_ete"] == pytest.approx(n_pac * 500.0)
    # pacote MINIMO: nao pode comprar 2 quando 1 basta
    assert n_pac == _pacotes_minimos_esperados(req, r, sis.id)


def test_preco_pacote_default_deriva_do_preco_unitario():
    """Se preco_pacote_expansao for omitido, usa preco_unit_expansao_ete x tamanho."""
    req = _forca_estouro_capacidade(_req())
    sis = req.sistemas[0]
    sis.pacote_expansao_ls = 40.0
    sis.preco_pacote_expansao = None   # deve derivar de preco_unit (8.0) x 40 = 320 por pacote

    r = orquestrador.otimizar(req, override_forcar=[("SB02", "coleta")])
    assert r["status"] in ("OTIMO", "VIAVEL")
    n_pac = r["expansao_ete_pacotes"][sis.id]
    esperado = n_pac * sis.preco_unit_expansao_ete * 40.0
    assert r["indicadores"]["capex_expansao_ete"] == pytest.approx(esperado)
    assert n_pac == _pacotes_minimos_esperados(req, r, sis.id)
