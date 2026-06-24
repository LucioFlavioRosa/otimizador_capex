# Lógica de Operação do Otimizador

Este documento descreve **como o otimizador raciocina** — o problema que ele resolve,
o modelo matemático por trás, as regras de negócio que governam a seleção de obras,
**os casos de exceção** e **como avaliar o resultado final**. O objetivo é que o
analista entenda o que está acontecendo e consiga julgar se o plano faz sentido.

- Para o passo a passo de execução com exemplos, veja [`FLUXO_EXEMPLO.md`](FLUXO_EXEMPLO.md).
- Para a estrutura do serviço, veja [`ARQUITETURA.md`](ARQUITETURA.md).

---

## 1. A pergunta que o otimizador responde

> Dado um **teto de CAPEX**, **quais obras de esgotamento sanitário executar**
> (e, no modo mensal, **quando** iniciá-las) para **maximizar o VPL**, respeitando
> a cascata de transporte, a capacidade da ETE e uma meta de cobertura?

A unidade de decisão é a **sub-bacia**, que possui dois **componentes** construíveis:

| Componente | O que é | CAPEX |
|---|---|---|
| **Coleta** | Rede coletora + ligações prediais | `rede_m·p_rede + ligacoes·p_ligacao` |
| **Transporte** | EEE (elevatória) + Linha de Recalque + Coletor Tronco | `eee_ls·p_eee + lr_m·p_lr + ct_m·p_ct` |

O otimizador escolhe, para cada sub-bacia, **se** constrói cada componente.

---

## 2. O conceito central: VPL só existe com o caminho completo

A regra mais importante do modelo — e a razão de ele **não** ser uma simples
ordenação por "melhor VPL isolado":

> **Só há receita (VPL) quando o esgoto percorre o caminho completo:
> coletado → transportado pela cascata → tratado na ETE.**

Coletar esgoto sem transportá-lo e tratá-lo **não gera receita nenhuma**. Por isso:

1. **A receita está atrelada à Coleta.** No objetivo, todo o VPL positivo (receita
   direta + indireta − OPEX − CAPEX de coleta) entra junto com a variável de
   **coleta** da sub-bacia.
2. **A Coleta é travada pelo caminho.** Restrições rígidas impedem coletar sem antes
   construir o transporte da própria sub-bacia **e** o transporte de toda a cascata a
   jusante, até a ETE:

   ```
   coleta(A) ⟹ transporte(A) ⟹ transporte(B jusante) ⟹ … ⟹ ETE
   ```
3. **O tratamento entra como capacidade.** O esgoto coletado gera vazão que precisa
   caber na ETE; se exceder, paga-se CAPEX de expansão (ver §5).

Esse acoplamento é o que torna o problema combinatório interessante: uma sub-bacia
montante com ótimo VPL pode **não compensar** se a cascata a jusante for cara, e uma
obra de transporte (que só dá custo) pode ser necessária para "abrir caminho" a várias
coletas lucrativas a montante.

> O teste `tests/modelo/test_cascata.py` blinda esse invariante: se alguém afrouxar as
> restrições de cascata, ele quebra.

---

## 3. O modelo matemático (MILP)

O núcleo é um **MILP** (Programação Linear Inteira Mista) resolvido de forma **exata**
pelo OR-Tools (SCIP por padrão; HiGHS ou Gurobi por configuração). Exato significa:
resultado determinístico, com prova de otimalidade, e explicável.

### 3.1 Variáveis de decisão (`app/modelo/variaveis.py`)

| Variável | Tipo | Significado |
|---|---|---|
| `start[(no, comp, m)]` | binária 0/1 | a obra `comp` da sub-bacia `no` **inicia** no mês `m` |
| `expansao[sis]` | contínua (L/s) **ou** inteira (nº de pacotes) | expansão da ETE do sistema `sis` (ver §5) |

A expressão **"componente construído"** é a soma dos inícios possíveis:
`construido(no, comp) = Σₘ start[(no, comp, m)]`. No **modo anual**, há um único "mês"
(`m=1`), então a variável de início vira simplesmente "construir ou não".

### 3.2 Função objetivo (`app/modelo/objetivo.py`)

**Maximizar o VPL total**, descontado:

```
max  Σ_no Σ_m [ VPL_coleta(no)·coleta_start + (−VP_capex_transporte(no))·transp_start ] · fator_mes(m)
     − Σ_sis  custo_expansao(sis)/(1+i)
```

- A variável de **coleta** carrega o VPL positivo; a de **transporte**, apenas seu
  custo (CAPEX descontado) — coerente com §2.
- `fator_mes(m)` desconta pelo mês de início da obra (no modo anual = 1,0).

### 3.3 Restrições (`app/modelo/restricoes.py`)

| # | Restrição | Regra de negócio |
|---|---|---|
| 1 | **Início único + cabe no horizonte** | cada componente inicia no máx. 1 vez; não pode terminar depois do horizonte |
| 2 | **Acoplamentos** | `coleta ≤ transporte` (mesma sub-bacia) e `transporte(no) ≤ transporte(jusante)` (cascata) |
| 3 | **Obras forçadas/obrigatórias** | `construido == 1` para obras impostas |
| 4 | **Capacidade da ETE + expansão** | `Σ vazão_incremental·coleta ≤ (capacidade − atual) + expansão` |
| 5 | **CAPEX como limitador (anual/total)** | `CAPEX_total ≥ capex_minimo` **sempre**; `CAPEX_total ≤ capex_disponivel` **só se** `capex_disponivel` for informado (pode ser `null`). É o **único** limite de CAPEX — não há teto mensal |
| 6 | **Cobertura em intervalo** | `cobertura_min_pp ≤ Σ incremento·coleta ≤ cobertura_max_pp` |
| 7 | **(só modo mensal)** | nº máx. de obras em paralelo por mês (`max_obras_paralelas`). **Não há teto de CAPEX mensal** |

> A restrição 2 (acoplamentos) implementa o conceito do §2. A restrição 5 transforma
> "lista de obras" em "problema de seleção sob orçamento" — usar **intervalo** (mín. e
> máx.), em vez de só teto, ajuda o solver a mirar o alvo e fugir de ótimos ruins.

---

## 4. Fluxo de caixa do VPL (`app/calculos/vpl.py`)

Premissas do board (sujeitas a refino com Finanças):

| Quando | O que entra no caixa |
|---|---|
| **Ano 1** | − CAPEX (coleta e transporte) ; + Receita **indireta** (taxa de nova ligação, uma vez) |
| **Anos 2 → fim de concessão** | + Receita **direta** (água × paridade) ; − OPEX |

Tudo descontado pela taxa anual `i`. As fórmulas são **funções puras** em
`app/calculos/` — mudam com frequência e são testáveis sem solver.

```
CAPEX_coleta      = rede_m·p_rede + ligacoes·p_ligacao
CAPEX_transporte  = eee_ls·p_eee + lr_m·p_lr + ct_m·p_ct
OPEX_anual        = energia + quimicos
Receita direta    = fat_agua (ou arr_agua) · paridade
Receita indireta  = ligacoes · preco_nova_ligacao   (× adimplência no cenário arrecadação)
Vazão incremental = vazao_contrib_ete_ls  (se ausente, estima das ligações)
Incremento cob.   = 100 · populacao / populacao_total   (pontos percentuais)
```

### Dois cenários sempre
Toda otimização roda em um de dois cenários de receita, escolhidos por parâmetro:
- **`faturamento`** — usa o valor faturado;
- **`arrecadacao`** — aplica a adimplência (valor efetivamente recebido).

São execuções independentes do mesmo modelo; divergem onde faturamento e adimplência
diferem.

---

## 5. Capacidade e expansão da ETE

Cada **sistema** tem uma ETE com capacidade nominal e uma vazão de operação atual.
Construir coletas adiciona **vazão incremental**, que precisa caber na capacidade
disponível (`capacidade_nominal − vazão_atual`). Quando não cabe, o modelo paga
**expansão**, em dois modos:

| Modo | Quando | Variável | Custo |
|---|---|---|---|
| **Contínuo** (legado) | sistema **sem** `pacote_expansao_ls` | L/s contínuos | `L/s · preco_unit_expansao_ete` |
| **Modular** | sistema **com** `pacote_expansao_ls > 0` | nº inteiro de pacotes | `nº · preco_pacote_expansao` (ou `preco_unit · tamanho_pacote`) |

No modo **modular**, a ETE expande em **blocos** (ex.: pacotes de 30 L/s — não se
expande 22 L/s isolados). O modelo compra o **número mínimo de pacotes** que cobre a
carga (o arredondamento para cima emerge da integralidade + restrição de capacidade).
É retrocompatível: omitir o campo mantém o comportamento contínuo.

> Validação de schema impede preços/tamanhos de expansão **negativos** (um preço de
> expansão negativo deixaria o modelo **ilimitado**): `preco_unit_expansao_ete` exige
> `≥ 0` e `pacote_expansao_ls`/`preco_pacote_expansao`, quando informados, exigem `> 0`.
> Atenção: `preco_unit_expansao_ete` **pode ser zero** — e, se `preco_pacote_expansao`
> for omitido, o preço do pacote deriva de `preco_unit_expansao_ete · tamanho`, podendo
> ficar zero. O teste `tests/modelo/test_expansao_ete.py` blinda o arredondamento em
> pacotes.

---

## 6. Modos de operação: anual vs mensal

| | **Anual** | **Mensal** |
|---|---|---|
| Horizonte | 1 período | `horizonte_meses` (ex.: 36) |
| Prazo de obra | ignorado | respeitado (`duracao_*_meses`) |
| Desconto | só por VPL × CAPEX | desconta pelo mês de início |
| Restrições extras | — | nº máx. de obras em paralelo (o limite de CAPEX é só anual/total, sem teto mensal) |
| Uso típico | priorização rápida, escala grande | cronograma fino, sequenciamento |

A escolha é pragmática: **começar anual** (mais rápido e estável no solver open
source) e quebrar para mensal quando o sequenciamento importar.

---

## 7. Resultado da otimização

A saída é um **plano** (schema `PlanoResposta`):

- `vpl_total` e `status` (OTIMO / VIAVEL / INVIAVEL);
- `cronograma[]` — obras selecionadas (componente, sub-bacia, CAPEX, mês, detalhe
  financeiro/operacional);
- `nao_selecionadas[]` — sub-bacias **sem coleta selecionada** (critério real: uma
  sub-bacia com só o transporte no cronograma ainda aparece aqui), com VPL e CAPEX
  para apoiar a decisão (e o que era obrigatório);
- `indicadores` — CAPEX total, CAPEX de expansão da ETE, VP de receitas/OPEX,
  incremento e cobertura final, novas ligações, extensão de rede, vazão;
- `expansao_ete_ls` (e `expansao_ete_pacotes`, em sistemas modulares).

Há ainda uma análise **what-if** (`app/nucleo/analise.py`,
`POST /analise/custo-obra-obrigatoria`): mede o **custo em VPL** e o **ganho de
cobertura** de impor uma obra específica — útil para decisões políticas/regulatórias
que a otimização pura não captura.

---

## 8. Casos de exceção e situações-limite

O analista precisa reconhecer quando o resultado é **uma resposta legítima** e quando
é **sinal de dado/parâmetro problemático**. Os casos abaixo cobrem o que pode aparecer.

### 8.1 `status: INVIAVEL` (sem solução viável)
O solver não achou **nenhum** plano que satisfaça todas as restrições. A resposta vem
com `vpl_total = 0`, `cronograma = []` e `indicadores = {}`. Causas comuns:

| Causa | Como reconhecer | O que fazer |
|---|---|---|
| Orçamento menor que o mínimo necessário | a obrigatória + sua cascata já estouram `capex_disponivel` | aumentar `capex_disponivel` ou usar `desconsiderar_obrigatorias` |
| `capex_minimo > capex_disponivel` | intervalo de CAPEX vazio | corrigir os limites |
| Intervalo de cobertura impossível | `cobertura_min_pp` acima do que a soma de todas as coletas alcança | baixar `cobertura_min_pp` |
| `cobertura_max_pp` baixo demais | nem a obrigatória cabe no teto de cobertura | revisar o teto |
| (modo mensal) obra obrigatória não cabe no horizonte | `duracao` > `horizonte_meses` | aumentar o horizonte |
| (modo mensal) `max_obras_paralelas` baixo demais | não cabem obras suficientes em paralelo para satisfazer obrigatórias/cobertura no horizonte | aumentar o paralelismo ou o horizonte |

> **Regra prática:** INVIAVEL quase sempre é **restrição apertada demais**, não bug.
> Afrouxe um limitador por vez (orçamento, cobertura, horizonte) para descobrir qual.

### 8.2 Plano vazio mas **viável** (`OTIMO`, cronograma curto/zero)
Se não há obrigatórias, `capex_minimo = 0` e `cobertura_min_pp = 0`, o "plano de não
fazer nada" é viável e tem VPL 0. Se **toda** sub-bacia tiver VPL líquido negativo no
conjunto, o ótimo pode ser **não construir nada**. Não é erro: é o modelo dizendo "não
há obra que se pague". Para forçar atividade, use `cobertura_min_pp` ou `capex_minimo`.

### 8.3 Obrigatória que destrói o VPL
Uma obra `obrigatoria=true` entra **mesmo com VPL negativo** e pode derrubar o
`vpl_total` e expulsar obras boas (faltou orçamento). Isso é **comportamento correto**
— é uma decisão política/regulatória. Para **quantificar** o custo dela, rode
`POST /analise/custo-obra-obrigatoria?sub_bacia=SBxx`: ele compara o plano **com** e
**sem** a imposição e devolve `custo_vpl_da_imposicao` e `ganho_cobertura_pp`. O campo
`entraria_pelo_merito` diz se ela entraria sozinha (VPL isolado > 0).

### 8.4 Filtro que esvazia ou quebra a cascata ⚠️
- **Universo vazio:** filtros (`sistema/bloco/município/unidade`) que não casam com
  nenhuma sub-bacia → `nos = []`. Se `capex_minimo = 0` e `cobertura_min_pp = 0`, o
  resultado é um plano trivial (nada a fazer); mas se algum desses mínimos for `> 0`,
  o problema fica **INVIAVEL** (não há obra para satisfazer o piso).
- **Cascata cortada silenciosamente:** o acoplamento de cascata só é aplicado se o nó
  a jusante **também está no universo filtrado** (`if jus in ctx.nos`). Se um filtro
  remove um nó intermediário da cascata, a trava daquele trecho **desaparece** — o
  modelo pode então "coletar" sem o caminho completo. **Cuidado ao filtrar por bloco/
  município no meio de uma cascata.** Sintoma: coleta selecionada cujo caminho à ETE
  não está no plano.

### 8.5 Vazão imputada vs. calculada
Se a sub-bacia traz `vazao_contrib_ete_ls`, esse valor é usado direto. Se **não**
traz, a vazão é **estimada das ligações** (`ligacoes · 3 hab · 300 L/hab.dia / 86400`).
Esse é um **ponto em aberto** (calcular vs. imputar): planos onde a ETE expande muito
podem estar sensíveis a esse cálculo. Verifique se as sub-bacias têm vazão informada.

### 8.6 Forçar um componente fora do universo
Em `forcar_componentes`, um par `(no, comp)` cujo `no` não está em `nos` (filtrado fora
ou inexistente) é **ignorado silenciosamente** (`if no in ctx.nos`). Não dá erro — mas
a obra não entra. Confira se o id existe e passou pelos filtros.

### 8.7 Erros de entrada (HTTP 422) e de configuração (HTTP 500)
- **422 — validação Pydantic:** payload malformado (tipo errado, campo faltando,
  `pacote_expansao_ls ≤ 0`, `capacidade_nominal_ls` negativa, `preco_unit_expansao_ete`
  negativo). É rejeitado **antes** de qualquer cálculo.
- **404 — análise what-if:** `sub_bacia` inexistente em `/analise/custo-obra-obrigatoria`.
- **500 — solver indisponível:** `OTIMIZADOR_SOLVER` aponta para um solver não
  instalado no OR-Tools (`RuntimeError`). Volte para `SCIP`.

### 8.8 Timeout do solver
Se o solver bate o `OTIMIZADOR_TIMEOUT_S` antes de provar otimalidade mas já achou uma
solução, o `status` vem **`VIAVEL`** (não `OTIMO`): é um plano factível, **sem prova de
que é o melhor**. Em problemas grandes, prefira `modo="anual"` ou aumente o timeout
(respeitando o limite de ~230s do App Service).

---

## 9. Como o analista avalia o resultado final

Um checklist para julgar se o plano faz sentido — **na ordem**:

1. **O `status` é `OTIMO`?**
   - `OTIMO` → plano ótimo, provado. `VIAVEL` → factível mas sem prova (ver §8.8).
     `INVIAVEL` → afrouxe restrições (ver §8.1).

2. **As restrições foram respeitadas?** (devem bater por construção, mas confirme)
   - `indicadores.capex_total` ≤ `capex_disponivel` e ≥ `capex_minimo`;
   - `incremento_cobertura_pp` dentro de `[cobertura_min_pp, cobertura_max_pp]`;
   - `vazao_incremental_ls` por sistema ≤ `(capacidade − atual) + expansao_ete_ls`.

3. **A cascata fecha?** Para **toda** coleta no cronograma, o transporte da própria
   sub-bacia e o de **todos** os nós a jusante (até a ETE) também estão no cronograma.
   Se faltar um trecho, suspeite de filtro cortando a cascata (§8.4).

4. **As obrigatórias entraram?** Toda `obrigatoria=true` que **passou pelos filtros** e
   não está em `desconsiderar_obrigatorias` deve ter `coleta` no cronograma, marcada
   `obrigatoria: true`. (Uma obrigatória filtrada para fora do universo não é forçada —
   confira se os filtros não a removeram sem querer.)

5. **A expansão da ETE é coerente?** No modo modular, `expansao_ete_pacotes` × tamanho
   do pacote = `expansao_ete_ls`, e essa expansão é o **mínimo** que cobre a carga
   (déficit de vazão). Expansão zero quando a carga cabe na folga é o esperado.

6. **O VPL fecha com os componentes?**
   `vpl_total ≈ vp_receita_direta + vp_receita_indireta − vp_opex − CAPEX descontado`.
   Grandes divergências do esperado → revisar premissas em `app/calculos/`.

7. **As não selecionadas explicam-se?** Em `nao_selecionadas`, uma sub-bacia de VPL
   **alto** fora do plano deve ter explicação: estourava o orçamento **no conjunto**,
   ou sua cascata era cara, ou esbarrou na capacidade da ETE. Use
   `nao_selecionadas[].capex_total` e `vpl_coleta` para conferir. **Lembre:** o modelo
   otimiza o **conjunto**, não escolhe as melhores peças isoladas (ver Exemplo 1).

8. **Sensibilidade.** Rode variações controladas (capex, cobertura, cenário) e veja se
   o plano se move na direção esperada (ver tabela em [`FLUXO_EXEMPLO.md §3`](FLUXO_EXEMPLO.md)).
   Para o efeito de uma obra específica, use a análise what-if (§8.3).

> **Mentalidade:** o otimizador não substitui o engenheiro — ele **torna explícito** o
> trade-off (VPL × CAPEX × cobertura × capacidade) que antes ficava na cabeça de quem
> priorizava. O papel do analista é validar premissas e interpretar o porquê de cada
> escolha, usando `nao_selecionadas` e a análise what-if como lentes.
