"""Testa cada formula isoladamente, sem solver e sem pydantic.

Usa objetos simples (SimpleNamespace) com os mesmos atributos do schema.
"""
from types import SimpleNamespace as NS
from app.calculos import custos, receitas, vazao, cobertura, vpl

PRECOS = NS(rede=0.15, ligacao=0.10, eee=3.0, lr=0.10, ct=0.12)
UNID = NS(paridade=1.0, preco_nova_ligacao=0.80, anos_concessao=35,
          taxa_desconto_anual=0.10, populacao_total=100_000, cobertura_atual_pct=40.0)

SB05 = NS(id="SB05", sistema="SIS-A", populacao=4000, vazao_contrib_ete_ls=12.50,
          coleta=NS(rede_m=5000, ligacoes=1200),
          transporte=NS(eee_ls=12, lr_m=800, ct_m=0),
          comercial=NS(fat_agua=300, arr_agua=270, adimplencia=0.90, economias=1300),
          opex=NS(energia=30, quimicos=20))


def test_capex():
    assert custos.capex_coleta(SB05, PRECOS) == 870.0
    assert custos.capex_transporte(SB05, PRECOS) == 116.0
    assert custos.opex_anual(SB05) == 50.0


def test_receitas():
    assert receitas.faturamento_direto(SB05, UNID) == 300.0
    assert receitas.faturamento_indireto(SB05, UNID) == 960.0
    assert round(receitas.arrecadacao_indireta(SB05, UNID), 1) == 864.0


def test_vazao_e_cobertura():
    assert vazao.vazao_incremental(SB05) == 12.5
    assert cobertura.incremento_cobertura_pp(SB05, UNID) == 4.0


def test_vpl():
    r = vpl.vpl_coleta(SB05, UNID, PRECOS, "faturamento")
    assert round(r["vpl"], 1) == 2265.6
    # arrecadacao deve ser menor (adimplencia < 1)
    ra = vpl.vpl_coleta(SB05, UNID, PRECOS, "arrecadacao")
    assert ra["vpl"] < r["vpl"]
