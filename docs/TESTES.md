# Testes do Otimizador

Este documento explica **o que os testes cobrem, como rodá-los e o que cada um
blinda**. A suíte é a rede de segurança da parte que mais muda (as fórmulas) e dos
invariantes de negócio que não podem ser quebrados (cascata e expansão da ETE).

- Para o raciocínio do modelo, veja [`LOGICA_OPERACAO.md`](LOGICA_OPERACAO.md).
- Para a estrutura do serviço, veja [`ARQUITETURA.md`](ARQUITETURA.md).

---

## 1. Filosofia

Dois tipos de teste, com propósitos distintos:

| Tipo | Onde | O que garante | Precisa do solver? |
|---|---|---|---|
| **Unitário de fórmula** | `tests/calculos/` | cada fórmula de `app/calculos/` dá o número certo | ❌ não |
| **Integração / invariante** | `tests/modelo/` | a otimização ponta a ponta respeita as regras de negócio | ✅ sim (OR-Tools) |

A ideia: as **fórmulas** mudam com frequência (são "uma aproximação") → cada uma tem
um teste rápido e isolado. A **estrutura do modelo** muda pouco, mas tem invariantes
que, se quebrados, corromperiam o resultado silenciosamente → testes de regressão os
blindam.

São **11 testes** no total (4 de fórmula + 7 de modelo).

---

## 2. Como rodar

```bash
pip install -r requirements-dev.txt   # inclui pytest e httpx
pytest                                 # roda tudo
pytest -q                              # saída enxuta (mesmo comando do CI)
pytest tests/calculos                  # só as fórmulas (rápido, sem solver)
pytest tests/modelo/test_cascata.py    # um arquivo específico
pytest -k cascata                      # por palavra-chave no nome
```

Configuração em `pytest.ini`:

```ini
[pytest]
pythonpath = .        # permite importar o pacote app/ sem instalar
testpaths = tests     # onde procurar os testes
```

> Os testes de `tests/modelo/` chamam `pytest.importorskip("ortools")` e
> `pytest.importorskip("pydantic")`: se essas libs não estiverem instaladas, esses
> testes são **pulados** (não falham). Os de `tests/calculos/` não dependem de
> nenhuma das duas e rodam sempre.

---

## 3. Estrutura

```
tests/
├── calculos/
│   └── test_calculos.py          # 4 testes — fórmulas puras
└── modelo/
    ├── test_otimizar.py          # 1 teste — otimização ponta a ponta (smoke)
    ├── test_cascata.py           # 3 testes — invariante do caminho completo
    └── test_expansao_ete.py      # 3 testes — expansão modular da ETE
```

A maioria dos testes de modelo usa o **mesmo fixture**: o arquivo
[`exemplo_request.json`](../exemplo_request.json) da raiz, carregado por uma função
`_req()` e ajustado em cada teste (modo, orçamento, capacidade, obras forçadas).

---

## 4. Os testes em detalhe

### 4.1 `tests/calculos/test_calculos.py` — fórmulas puras
Usa objetos simples (`SimpleNamespace`) com os mesmos atributos do schema, sem subir
Pydantic nem o solver. Valida números exatos da sub-bacia de referência **SB05**
(rede 5000 m, 1200 ligações, vazão 12,5 L/s, etc.):

| Teste | Verifica | Valor esperado |
|---|---|---|
| `test_capex` | CAPEX de coleta, de transporte e OPEX | `870.0`, `116.0`, `50.0` |
| `test_receitas` | faturamento direto/indireto e arrecadação indireta | `300.0`, `960.0`, `≈864.0` |
| `test_vazao_e_cobertura` | vazão incremental (imputada) e incremento de cobertura | `12.5`, `4.0` p.p. |
| `test_vpl` | VPL da coleta (cenário faturamento) e que arrecadação < faturamento | `≈2265.6`; `vpl_arrec < vpl_fat` |

### 4.2 `tests/modelo/test_otimizar.py` — smoke da otimização
Um teste de integração que prova que o pipeline roda e respeita o orçamento:

| Teste | Verifica |
|---|---|
| `test_otimiza_anual_seleciona_subconjunto` | com `modo=anual` e `capex_disponivel=3000`: `status ∈ {OTIMO, VIAVEL}`, `capex_total ≤ 3000`, e há ≥ 1 sub-bacia **não selecionada** (o orçamento aperta) |

### 4.3 `tests/modelo/test_cascata.py` — o invariante do caminho completo
Blinda o conceito central (ver [`LOGICA_OPERACAO §2`](LOGICA_OPERACAO.md)): **só há
VPL quando o esgoto percorre coleta → transporte → cascata → ETE**. Se alguém
afrouxar as restrições de cascata em `restricoes.py`, estes testes quebram. Dois
helpers dão o rigor:
- `_jusante_transitivo(...)` — calcula o **fecho transitivo** da cascata a jusante de
  uma sub-bacia (todo o caminho até a ETE);
- `_por_componente(...)` — separa o cronograma em conjuntos de `coleta` e `transporte`.

| Teste | Verifica |
|---|---|
| `test_coleta_forca_cascata_completa_ate_ete` | forçando a coleta de **SB05** (montante) com orçamento folgado, **todo** o transporte da cascata a jusante (SB05 → SB02 → SB01 → ETE) é obrigatoriamente construído |
| `test_invariante_caminho_completo_no_otimo` | no ótimo natural (sem forçar nada), **toda** coleta escolhida pelo solver tem o transporte próprio + todo o caminho a jusante — nenhuma receita é capturada sem o caminho completo |
| `test_coleta_sem_caminho_nao_gera_vpl_isolado` | contraprova: com orçamento **estritamente abaixo** do custo do caminho completo de SB05, SB05 **não pode** ser coletada de jeito nenhum (não há "coleta isolada" capturando VPL) |

### 4.4 `tests/modelo/test_expansao_ete.py` — expansão modular da ETE
Blinda a regra de expansão (ver [`LOGICA_OPERACAO §5`](LOGICA_OPERACAO.md)). Dois
helpers garantem o rigor:
- `_forca_estouro_capacidade(...)` — aperta a capacidade da ETE (deixa ~1 L/s livre)
  para que qualquer coleta exija expansão;
- `_pacotes_minimos_esperados(...)` — calcula `ceil(déficit / pacote)` a partir da
  carga **realmente selecionada**, provando que o solver comprou o número **mínimo**
  de pacotes (e não um múltiplo qualquer).

| Teste | Verifica |
|---|---|
| `test_expansao_continua_e_o_padrao` | sem `pacote_expansao_ls`, a expansão é contínua: `capex_expansao_ete > 0` e `expansao_ete_pacotes == {}` (nenhum sistema modular) |
| `test_expansao_modular_arredonda_para_pacote_inteiro` | com pacote de 50 L/s, a expansão é múltiplo inteiro de 50, cobre a carga (arredonda **para cima**), o CAPEX = `nº · 500`, e compra o **mínimo** de pacotes |
| `test_preco_pacote_default_deriva_do_preco_unitario` | se `preco_pacote_expansao` é omitido, o preço do pacote deriva de `preco_unit_expansao_ete · tamanho` (8,0 × 40 = 320/pacote) |

---

## 5. Padrões usados nos testes de modelo

- **Fixture compartilhado:** `exemplo_request.json` é a base; cada teste muda só o
  que precisa (`req.parametros.modo`, `capex_disponivel`, capacidade da ETE, etc.).
- **`override_forcar=[(no, comp)]`:** o `orquestrador.otimizar(...)` aceita forçar
  obras direto na chamada, sem mexer no flag `obrigatoria` do request — útil para
  isolar um efeito (ex.: forçar só a coleta de SB05).
- **Orçamento como “alavanca”:** `capex_disponivel = 1e9` isola um efeito (cascata,
  expansão) sem o orçamento interferir; um orçamento apertado prova o efeito oposto.
- **`status ∈ {OTIMO, VIAVEL}`:** os testes aceitam ambos, porque sob timeout o
  solver pode devolver `VIAVEL` (factível sem prova de ótimo) — ver
  [`LOGICA_OPERACAO §8.8`](LOGICA_OPERACAO.md).

---

## 6. O que ainda NÃO é coberto (lacunas conscientes)

Para o analista saber o alcance da rede de segurança atual:

| Área | Coberto? | Observação |
|---|---|---|
| Fórmulas de `app/calculos/` | ✅ | uma asserção por fórmula |
| Cascata (caminho completo) | ✅ | 3 testes de regressão |
| Expansão da ETE (contínua e modular) | ✅ | 3 testes |
| Otimização anual ponta a ponta | ✅ | 1 smoke test |
| **Modo mensal** (prazos, paralelismo) | ❌ | não há teste do `modo=mensal` nem de `max_obras_paralelas` |
| **Camada HTTP** (`app/api/rotas.py`) | ❌ | endpoints não são exercitados (o `httpx` está disponível para isso) |
| **Validação de schema** (rejeições 422) | ❌ | não há teste de payload inválido |
| **Análise what-if** (`app/nucleo/analise.py`) | ❌ | `custo_de_forcar_obra` não tem teste |
| **Cobertura como intervalo** (`cobertura_min/max_pp`) | ❌ | não testada diretamente |

> Essas lacunas não significam que o código está errado — significam que mudanças
> nessas áreas **não disparam alarme automático**. Ao mexer nelas, teste manualmente.

---

## 7. Integração contínua (CI)

O workflow `.github/workflows/ci.yml` roda `pytest -q` automaticamente a cada **push
na `main`** e a cada **pull request para `main`** (Python 3.11, igual ao Dockerfile).
Assim, todo PR mostra o resultado da suíte antes do merge.

> **Atenção:** o CI **executa e sinaliza** o resultado, mas só **bloqueia** o merge de
> um PR com testes falhando se houver uma **regra de proteção de branch** ativada no
> GitHub (Settings → Branches → exigir o check "pytest" para a `main`). Sem essa regra,
> o merge ainda é possível com o CI vermelho. Recomenda-se ativá-la.

Veja [`ARQUITETURA §8`](ARQUITETURA.md) para o papel dos testes na arquitetura.

---

## 8. Como adicionar um teste

1. **Mudou uma fórmula** em `app/calculos/`? Adicione/atualize a asserção
   correspondente em `tests/calculos/test_calculos.py` (rápido, sem solver).
2. **Mudou uma regra do modelo** (`app/modelo/`)? Crie um teste em `tests/modelo/`
   partindo de `_req()` (o `exemplo_request.json`), ajuste só os parâmetros do
   cenário e afirme sobre o `cronograma`/`indicadores` do resultado.
3. Rode `pytest -q` localmente antes de abrir o PR — o CI fará o mesmo.
