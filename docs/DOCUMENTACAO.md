# Documentação Técnica — Otimizador de CAPEX (Esgotamento Sanitário)

Serviço que, dado um orçamento de CAPEX, **seleciona quais obras fazer** (componentes
das sub-bacias) para **maximizar o VPL**, respeitando a cascata de transporte, a
capacidade da ETE e metas de cobertura. Núcleo: **MILP** exato (SCIP via OR-Tools) —
determinístico, com prova de otimalidade e explicável.

## Onde estão as fórmulas (o que mais muda)

| Assunto | Arquivo |
|---|---|
| CAPEX / OPEX | `app/calculos/custos.py` |
| Receitas (faturamento/arrecadação, paridade, adimplência) | `app/calculos/receitas.py` |
| Vazão de esgoto (componente ETE) | `app/calculos/vazao.py` |
| Incremento de cobertura | `app/calculos/cobertura.py` |
| Fluxo de caixa / VPL | `app/calculos/vpl.py` |

São funções puras: edite o arquivo e rode `pytest tests/calculos` (não precisa de solver).

## Fórmulas

```
CAPEX_coleta      = rede_m·p_rede + ligacoes·p_ligacao
CAPEX_transporte  = eee_ls·p_eee + lr_m·p_lr + ct_m·p_ct
OPEX_anual        = energia + quimicos
Faturamento dir.  = fat_agua · paridade
Arrecadacao dir.  = arr_agua · paridade
Faturamento ind.  = ligacoes · preco_nova_ligacao        (uma vez, ano 1)
Arrecadacao ind.  = Faturamento ind. · adimplencia
Vazao (comp. ETE) = vazao_contrib_ete_ls  (se ausente, estima das ligacoes)
Incremento cob.   = 100 · populacao / populacao_total
```

## VPL (premissas do board)
- Ano 1: CAPEX e receita indireta (taxa de conexão).
- Anos 2 → fim de concessão: receita direta e OPEX.
- `modo="anual"` ignora prazo de obra (prioriza só por VPL × CAPEX);
  `modo="mensal"` agenda mês a mês e desconta pelo mês de início.

## Restrições do modelo (`app/modelo/restricoes.py`)
1. Coleta exige Transporte.
2. Cascata: Transporte exige o Transporte a jusante (até a ETE).
3. Obras obrigatórias/forçadas.
4. Capacidade da ETE + expansão.
5. CAPEX como **limitador de seleção** (`capex_minimo ≤ total ≤ capex_disponivel`).
6. Cobertura em intervalo.
7. (modo mensal) nº máximo de obras em paralelo. **Não há teto de CAPEX mensal** — o limite de CAPEX é exclusivamente anual/total (item 5).

## Contrato (`app/api/schemas.py`)
Entrada: `{unidade, precos_capex, sistemas[], sub_bacias[], parametros}`.
Saída: `{cenario, unidade, modo, status, vpl_total, indicadores, expansao_ete_ls,
cronograma[], nao_selecionadas[]}`. Veja `exemplo_request.json` na raiz.
