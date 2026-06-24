# Fluxo de Otimização — do recebimento dos dados à entrega do resultado

Este documento acompanha o **fluxo completo** de uma otimização: o que chega, por
quais camadas passa, o que cada etapa faz e o que sai. Ao final, **dois exemplos
reais** (rodados sobre dados de teste) mostram como ler e avaliar o plano.

- Para a estrutura do serviço, veja [`ARQUITETURA.md`](ARQUITETURA.md).
- Para o **porquê** das regras (o raciocínio do modelo), veja [`LOGICA_OPERACAO.md`](LOGICA_OPERACAO.md).

---

## 1. Visão geral do pipeline

```
HTTP POST /otimizar
      │
      ▼
[1] FastAPI valida o corpo  ───────────────►  OtimizacaoRequest (Pydantic)
      │                                        app/api/schemas.py
      ▼
[2] rotas.otimizar(req)  ──────────────────►  app/api/rotas.py
      │
      ▼
[3] orquestrador.otimizar(req)  ───────────►  app/nucleo/orquestrador.py
      │
      ├─ montar_contexto()  ── filtros, obras obrigatórias, cria o solver
      ├─ variaveis.criar_variaveis(ctx)
      ├─ restricoes.adicionar_restricoes(ctx)
      ├─ objetivo.definir_objetivo(ctx)
      └─ solver.resolver(ctx)  ── resolve o MILP e extrai a solução
      │
      ▼
[4] PlanoResposta (JSON)  ──────────────────►  resposta HTTP
```

O serviço é **stateless**: não há banco nem disco. Tudo que ele precisa chega no
request; tudo que ele produz volta na resposta.

---

## 2. Passo a passo das etapas

### [1] Recebimento e validação — `app/api/schemas.py`
O corpo JSON é validado contra `OtimizacaoRequest`. Tipos errados, campos faltando
ou valores inválidos (ex.: `pacote_expansao_ls ≤ 0`) são rejeitados aqui, com **HTTP
422**, **antes** de qualquer cálculo. Os dados das sub-bacias **não ficam no código**
— chegam validados no request, montados pelo Backend.

O payload tem cinco blocos:

| Bloco | Conteúdo |
|---|---|
| `unidade` | paridade, preço de nova ligação, anos de concessão, taxa de desconto, população, cobertura atual |
| `precos_capex` | preços unitários: rede, ligação, EEE, LR, CT |
| `sistemas[]` | cada ETE: capacidade nominal, vazão atual, preço/pacote de expansão |
| `sub_bacias[]` | cada sub-bacia: coleta, transporte, comercial, OPEX, cascata (`jusante`), `obrigatoria` |
| `parametros` | cenário, modo, tetos/intervalos de CAPEX e cobertura, filtros, forçar/desconsiderar |

### [2] Rota — `app/api/rotas.py`
`POST /otimizar` apenas delega: `return orquestrador.otimizar(req)`. A rota não tem
lógica de negócio (a resposta é tipada como `PlanoResposta`).

### [3] Orquestração — `app/nucleo/orquestrador.py`

**3a. `montar_contexto(req)`** prepara o terreno:
- **Filtros** (`unidade/bloco/município/sistema`) reduzem o universo de sub-bacias.
- **Obras obrigatórias**: cada sub-bacia com `obrigatoria=true` **que passou pelos
  filtros** (está em `nos`) tem `(id, "coleta")` adicionada ao conjunto `forcar` (a
  menos que esteja em `desconsiderar_obrigatorias`). Uma obrigatória filtrada para
  fora do universo **não** é forçada.
- **Horizonte**: modo `anual` → `meses = [1]`; modo `mensal` → `meses = [1..H]`.
- **Solver**: cria SCIP (ou o configurado) com timeout.
- Empacota tudo num `Contexto`.

**3b. `variaveis.criar_variaveis(ctx)`** cria as variáveis de decisão:
- binárias de início de `transporte` e `coleta` por sub-bacia (no modo anual, uma de
  cada);
- variável de expansão da ETE por sistema — **inteira** (nº de pacotes) se o sistema
  define `pacote_expansao_ls`, senão **contínua** (L/s).

**3c. `restricoes.adicionar_restricoes(ctx)`** adiciona as regras de negócio
(cascata, capacidade da ETE, CAPEX, cobertura — detalhadas em
[`LOGICA_OPERACAO.md §3.3`](LOGICA_OPERACAO.md)).

**3d. `objetivo.definir_objetivo(ctx)`** monta a função de VPL: coeficiente
`VPL_coleta` em cada variável de coleta, `−VP_CAPEX_transporte` em cada transporte e
o custo da expansão da ETE. `SetMaximization()`.

**3e. `solver.resolver(ctx)`** chama `Solve()`. Se houver solução, `_extrair()`
percorre as variáveis com valor 1, monta o cronograma, soma os indicadores e lista as
não selecionadas. Sem solução viável → devolve `status: INVIAVEL`.

### [4] Entrega do resultado — `PlanoResposta`
O dicionário resultante volta como JSON. Estrutura:

| Campo | Conteúdo |
|---|---|
| `status` | `OTIMO` / `VIAVEL` / `INVIAVEL` |
| `vpl_total` | VPL do plano (objetivo maximizado) |
| `indicadores` | CAPEX total e de expansão, VP de receitas/OPEX, cobertura, ligações, rede, vazão |
| `cronograma[]` | obras selecionadas (componente, CAPEX, mês, detalhe financeiro/operacional) |
| `nao_selecionadas[]` | sub-bacias **sem coleta selecionada** (mesmo que tenham só o transporte no cronograma), com VPL e CAPEX para apoiar a decisão |
| `expansao_ete_ls` / `expansao_ete_pacotes` | expansão comprada por sistema |

---

## Exemplo 1 — caso base (modo anual, orçamento aperta)

Entrada: [`exemplo_request.json`](../exemplo_request.json).

**Unidade** "Águas do Rio": paridade 1,0; preço de nova ligação 0,8; 35 anos de
concessão; taxa de desconto 10% a.a.; população 100.000; cobertura atual **40%**.

**Sistema `SIS-A`** (1 ETE): capacidade nominal **120 L/s**, vazão atual **70 L/s**
→ **50 L/s disponíveis** antes de precisar expandir. Expansão **contínua** (sem pacote).

**7 sub-bacias**, com a cascata (coletoria) a jusante:

```
        SB05 ─┐
        SB06 ─┤
              ├─► SB02 ─► SB01 ─► [ETE-A]
        SB07 ─┘            ▲
                           │  (SB07 também drena para SB01)

        SB04 ─► SB03 ─► [ETE-A]      (cascata independente, bloco RJ-2)
```

**Parâmetros**: cenário `faturamento`, modo **`anual`**, `capex_disponivel = 3000`.
A sub-bacia **SB07 é obrigatória** (`"obrigatoria": true`).

### Resultado

```
STATUS:  OTIMO        VPL_total: 1876.68
CAPEX total: 2860.0   (≤ 3000 disponível)   |   Expansão ETE: 0.0 L/s
Cobertura: 40% → 53.8%  (+13.8 p.p.)        |   Vazão incremental: 23.96 L/s (≤ 50)
```

**Obras selecionadas (cronograma):**

| Sub-bacia | Componente | CAPEX | Observação |
|---|---|---|---|
| SB01 | transporte | 210 | nó final da cascata → entrega na ETE |
| SB01 | coleta | 540 | |
| SB02 | transporte | 140 | cascata SB02→SB01 |
| SB02 | coleta | 350 | |
| SB07 | transporte | 180 | **obrigatória** (arrasta transporte SB01) |
| SB07 | coleta | 1440 | **obrigatória** |

**Não selecionadas** (ficaram fora do orçamento ou não compensaram no conjunto):

| Sub-bacia | VPL coleta (isolado) | CAPEX total | Incr. cobertura |
|---|---|---|---|
| SB04 | 4027.0 | 1936 | 8,0 p.p. |
| SB06 | 3311.0 | 1482 | 6,0 p.p. |
| SB05 | 2265.6 | 986 | 4,0 p.p. |
| SB03 | 1973.1 | 878 | 3,8 p.p. |

### Como ler esse resultado (a lógica em ação)

- **A cascata foi respeitada.** SB07 e SB02 só puderam ser coletadas porque SB01
  (transporte) — o nó que entrega na ETE — também foi construído. Nenhuma receita
  apareceu sem o caminho completo.
- **A obrigatória custou caro.** SB07 sozinha consome 1620 de CAPEX (180 + 1440) e tem
  receita fraca (faturamento de água baixo, adimplência 0,7). Ela entra porque é
  imposta — não pelo mérito de VPL. Para medir quanto ela custou, use
  `POST /analise/custo-obra-obrigatoria?sub_bacia=SB07`.
- **O orçamento mordeu.** Sub-bacias com VPL isolado **maior** (SB04: 4027, SB06:
  3311) ficaram de fora: somar seus CAPEX ao da obrigatória estouraria os 3000. O
  solver escolheu o **conjunto** que maximiza o VPL total dentro do teto — não as
  melhores peças isoladas. **Este é o ponto que mais confunde:** "por que a de maior
  VPL ficou de fora?" → porque não cabia junto com a obrigatória.
- **A ETE não precisou expandir.** A vazão incremental somada (23,96 L/s) coube nos
  50 L/s disponíveis → `expansao_ete_ls = 0`, sem CAPEX de expansão.

---

## Exemplo 2 — ETE no limite + expansão modular + cenário arrecadação

Mesmos dados do Exemplo 1, com quatro mudanças que ativam o resto da lógica:

| Mudança | Valor | O que passa a exercitar |
|---|---|---|
| `vazao_operacao_atual_ls` de `SIS-A` | **100** (era 70) | sobram só **20 L/s** → a ETE vai precisar expandir |
| `pacote_expansao_ls` de `SIS-A` | **30** | expansão **modular**: a ETE cresce em blocos de 30 L/s |
| `preco_pacote_expansao` | **240** | custo de cada pacote |
| `cenario` | **`arrecadacao`** | receita ponderada pela adimplência (recebido, não faturado) |
| `capex_disponivel` | **8000** | orçamento folgado para ver a capacidade e a arrecadação mandarem |

### Resultado

```
STATUS:  OTIMO        VPL_total: 8285.69
CAPEX total: 7876.0   (≤ 8000 disponível)   |   Expansão ETE: 90.0 L/s (3 pacotes, CAPEX 720)
Cobertura: 40% → 71.6%  (+31.6 p.p.)        |   Vazão incremental: 80.21 L/s
```

**Obras selecionadas (cronograma):** 6 sub-bacias completas (transporte + coleta):

| Sub-bacia | Transporte | Coleta | Bloco | Observação |
|---|---|---|---|---|
| SB01 | 210 | 540 | RJ-1 | nó final da cascata RJ-1 |
| SB02 | 140 | 350 | RJ-1 | |
| SB06 | 177 | 1305 | RJ-1 | entrou (alto VPL) |
| SB04 | 186 | 1750 | RJ-2 | cascata RJ-2 |
| SB03 | 93 | 785 | RJ-2 | nó final da cascata RJ-2 → ETE |
| SB07 | 180 | 1440 | RJ-1 | **obrigatória** |

**Não selecionada:**

| Sub-bacia | VPL coleta (isolado) | CAPEX total |
|---|---|---|
| SB05 | 1916.3 | 986 |

### Como ler esse resultado (a lógica em ação)

- **A ETE expandiu em pacotes inteiros.** A carga selecionada (80,21 L/s) não cabe
  nos 20 L/s livres. Faltam ~60,21 L/s → o modelo compra **3 pacotes de 30 L/s**
  (= 90 L/s), o **mínimo inteiro** que cobre o déficit. Não compra "60,21 L/s
  isolados": expansão modular só vem em blocos. CAPEX de expansão = 3 × 240 = **720**,
  somado ao CAPEX total.
- **A capacidade NÃO foi o que barrou a SB05.** Com 3 pacotes há folga (110 L/s de
  capacidade nova vs. 80,21 usados); SB05 (12,5 L/s) caberia. Ela ficou de fora pelo
  **orçamento**: 7876 + 986 = 8862 > 8000. Repare como dois limitadores diferentes
  (capacidade e CAPEX) atuam ao mesmo tempo — e aqui foi o CAPEX que mordeu.
- **Arrecadação puxa o VPL para baixo.** No cenário `arrecadacao`, a receita é
  ponderada pela adimplência. O VPL isolado da SB05 cai de 2265,6 (faturamento, Ex.1)
  para **1916,3** — e por ser o **menor** VPL do grupo, foi ela a sacrificada quando
  o orçamento apertou.
- **As duas cascatas independentes foram inteiramente construídas.** RJ-1 (SB07, SB02,
  SB06 → SB01 → ETE) e RJ-2 (SB04 → SB03 → ETE). Cada coleta só apareceu com **todo**
  o caminho de transporte até a ETE.

---

## 3. Variando os parâmetros (para explorar a lógica)

| Mudança no request | Efeito esperado |
|---|---|
| `capex_disponivel` ↑ | entram mais sub-bacias de alto VPL |
| `capex_disponivel` muito baixo | pode ficar **INVIAVEL** se nem a obrigatória couber |
| `cobertura_min_pp` alto | força mais coletas para bater a meta, mesmo custando VPL |
| `cenario: "arrecadacao"` | VPL menor onde a adimplência < 1 |
| `modo: "mensal"` | agenda por mês, respeita prazos de obra e limita obras em paralelo (`max_obras_paralelas`); o limite de CAPEX continua sendo só o anual/total, sem teto mensal |
| ETE com capacidade apertada | passa a comprar expansão (CAPEX extra) — contínua ou modular |
| `forcar_componentes` / `obrigatoria` | impõe obras independentemente do mérito de VPL |

> Reproduza os exemplos localmente:
> ```bash
> uvicorn main:app --reload
> curl -X POST http://localhost:8000/otimizar -H "Content-Type: application/json" -d @exemplo_request.json
> ```
