# Arquitetura da Solução

Este documento explica **como o Otimizador de CAPEX está montado**: onde ele se
encaixa no ecossistema, em que camadas o código está organizado, como as peças
conversam e quais decisões de arquitetura sustentam o serviço. Para o fluxo de uma
requisição ponta a ponta (com exemplos), veja [`FLUXO_EXEMPLO.md`](FLUXO_EXEMPLO.md);
para o raciocínio do modelo, veja [`LOGICA_OPERACAO.md`](LOGICA_OPERACAO.md).

---

## 1. Visão de ecossistema — três serviços independentes

A solução completa são **três deploys independentes** no Azure App Service. Este
repositório é apenas o **Otimizador** (a caixa da direita):

```
 ┌────────┐   HTTP    ┌─────────────────────────┐   HTTP    ┌──────────────────┐
 │ Front  │ ───────►  │        Backend          │ ───────►  │    Otimizador    │
 │ (UI)   │           │  1. busca tudo no banco │           │   (ESTE REPO)    │
 │        │           │  2. monta o payload  ───────────────►  recebe os dados │
 │        │           │                         │           │  roda o MILP     │
 │        │ ◄───────  │  4. salva o resultado   │ ◄───────────  devolve o plano│
 └────────┘  resposta │  5. responde ao Front   │  resultado│  (sem banco)     │
                      └─────────────────────────┘           └──────────────────┘
```

| Serviço | Responsabilidade | Estado |
|---|---|---|
| **Front** | Interface: o analista monta o cenário e lê o plano | — |
| **Backend** | Busca dados (plataforma + Databricks), monta o payload, chama o Otimizador, **persiste** o resultado | com banco |
| **Otimizador** (este repo) | Recebe os dados prontos, resolve o MILP e devolve o plano | **stateless** |

> **Por que separado?** O otimizador é CPU-bound e tem um ciclo de vida próprio
> (o solver pode demorar). Isolá-lo permite escalar/atualizar a otimização sem
> tocar no backend, e mantém o serviço simples: ele só faz **uma** coisa.

### Consequências de ser *stateless*
- **Não acessa banco nem disco.** Tudo que precisa chega no corpo do `POST`; tudo
  que produz volta na resposta. Quem busca e salva é o Backend.
- **Escala horizontal sem estado** — pode-se subir N réplicas atrás de um balancer;
  qualquer uma atende qualquer requisição.
- **Determinístico e reproduzível** — mesma entrada → mesma saída (o MILP é exato).
- **Sem CORS** — quem chama é o Backend (servidor→servidor), não o navegador.

---

## 2. Camadas internas (pacote `app/`)

Dentro do serviço, o código é dividido em quatro camadas com responsabilidade única.
A regra de ouro: **o que muda com frequência fica isolado do que muda pouco.**

```
app/
├── api/        CONTRATO com o backend: schemas (Pydantic) + rotas (FastAPI)
├── calculos/   TODAS as fórmulas de negócio (puras, sem solver) ── muda MUITO
├── modelo/     o MILP: variáveis, restrições, objetivo, solver  ── muda POUCO
└── nucleo/     config + orquestração (orquestrador) + análises what-if
```

| Camada | Arquivos | O que faz | Frequência de mudança |
|---|---|---|---|
| **`api/`** | `schemas.py`, `rotas.py` | Define o que entra e sai (validação Pydantic) e expõe os endpoints | baixa (é o contrato) |
| **`calculos/`** | `custos.py`, `receitas.py`, `vazao.py`, `cobertura.py`, `vpl.py` | Fórmulas de CAPEX/OPEX, receita, vazão, cobertura e VPL | **alta** — é "uma aproximação", as fórmulas evoluem |
| **`modelo/`** | `variaveis.py`, `restricoes.py`, `objetivo.py`, `solver.py`, `contexto.py` | A **estrutura** do problema de otimização | baixa — a estrutura é estável |
| **`nucleo/`** | `orquestrador.py`, `analise.py`, `config.py` | Cola as camadas, lê configuração e faz análises de apoio | baixa |

> **Onde mexer quando a fórmula muda:** sempre em `app/calculos/`, **um arquivo por
> assunto**. São funções **puras** (não importam FastAPI nem o solver), então podem
> ser editadas e testadas isoladamente com `pytest tests/calculos` — sem subir a API.

### Direção das dependências

```
api  ──►  nucleo  ──►  modelo  ──►  calculos  ──►  schemas
                          └──────────►  calculos
```

As dependências apontam **sempre para dentro**, das camadas voláteis (API) para as
estáveis (cálculos/schemas). Em particular:

- `calculos/` e `modelo/` **não importam FastAPI** → são testáveis sem servidor.
- `modelo/` consome `calculos/` (para custear cada obra), mas não o contrário.
- O `Contexto` (`app/modelo/contexto.py`) é o objeto que carrega tudo que as etapas
  do modelo compartilham: o solver, os dados já filtrados, os parâmetros e as
  variáveis de decisão criadas.

---

## 3. Anatomia de uma requisição

O caminho de `POST /otimizar` até a resposta passa por estas peças (o detalhe com
números reais está em [`FLUXO_EXEMPLO.md`](FLUXO_EXEMPLO.md)):

```
HTTP POST /otimizar
   │
   ▼
[api/rotas.py]        valida o corpo contra OtimizacaoRequest e delega
   │
   ▼
[nucleo/orquestrador.py]  montar_contexto()  → filtros, obras obrigatórias, solver
   │                      ├─ modelo/variaveis.criar_variaveis(ctx)
   │                      ├─ modelo/restricoes.adicionar_restricoes(ctx)
   │                      ├─ modelo/objetivo.definir_objetivo(ctx)
   │                      └─ modelo/solver.resolver(ctx)  → resolve e extrai
   │
   ▼
PlanoResposta (JSON)   cronograma + não selecionadas + indicadores
```

O `orquestrador` é o "maestro": monta o `Contexto` e chama as etapas do modelo
**sempre na mesma ordem** — variáveis → restrições → objetivo → solver.

---

## 4. Endpoints (contrato externo)

| Método/rota | Para que serve | Arquivo |
|---|---|---|
| `POST /otimizar` | Recebe `{unidade, precos_capex, sistemas, sub_bacias, parametros}` e devolve o plano | `api/rotas.py` |
| `POST /analise/custo-obra-obrigatoria?sub_bacia=SBxx` | What-if: quanto custa (em VPL) e quanto rende (em cobertura) **impor** uma obra | `api/rotas.py` → `nucleo/analise.py` |
| `GET /health` | Health check (para o App Service) | `api/rotas.py` |
| `GET /` | Identificação do serviço + link para `/docs` | `main.py` |

A documentação interativa (Swagger) sobe automaticamente em `/docs` (FastAPI).

---

## 5. Tecnologias e por quê

| Peça | Escolha | Motivo |
|---|---|---|
| Web framework | **FastAPI** | validação automática via Pydantic, OpenAPI/Swagger grátis, ASGI assíncrono |
| Validação/contrato | **Pydantic** | rejeita payload malformado **antes** do cálculo (HTTP 422), tipos explícitos |
| Otimização | **OR-Tools** (`pywraplp`) | API única para vários solvers; já traz o **SCIP** embutido (sem licença) |
| Solver padrão | **SCIP** | open source, exato, suficiente para a escala atual (Águas do Rio) |
| Solver alternativo | **HiGHS / Gurobi** | trocáveis por variável de ambiente para benchmark/escala — **não muda o resultado**, só o desempenho |
| Servidor ASGI | **uvicorn/gunicorn** | produção no App Service |
| Container | **Dockerfile** | deploy reproduzível |

> **Por que MILP exato (e não heurística)?** O solver (SCIP/HiGHS/Gurobi) é **exato**:
> quando resolve até o fim, o resultado é **determinístico**, vem com **prova de
> otimalidade** (`status: OTIMO`) e é **explicável** — três propriedades que importam
> quando o plano vai justificar uma decisão de investimento perante a holding.
> Se o `OTIMIZADOR_TIMEOUT_S` expirar antes da prova, ele devolve a melhor solução
> factível encontrada com `status: VIAVEL` (sem prova de ótimo).

---

## 6. Configuração (variáveis de ambiente)

O serviço lê **apenas duas** variáveis em `app/nucleo/config.py`
(`OTIMIZADOR_SOLVER` e `OTIMIZADOR_TIMEOUT_S`); as demais são de **deploy**
(gunicorn / App Service — ver `README.md`):

| Variável | Default | Lida em | Para que serve |
|---|---|---|---|
| `OTIMIZADOR_SOLVER` | `SCIP` | `config.py` | Solver: `SCIP`, `HIGHS` ou `GUROBI` |
| `OTIMIZADOR_TIMEOUT_S` | `60` | `config.py` | Tempo máximo do solver (mantenha **bem abaixo de 230s**) |
| `WEB_CONCURRENCY` | `2` | deploy | Nº de workers (otimização é CPU-bound) |
| `GUNICORN_TIMEOUT` | `240` | deploy | Timeout do worker (> timeout do solver) |

**Trocar de solver = mudar uma string.** O código de criação do solver
(`app/modelo/solver.py`) só recebe o nome; o resto do modelo não muda.

---

## 7. Restrições operacionais de deploy

- **Limite de ~230s do App Service:** o load balancer derruba requests acima
  disso. Por isso `OTIMIZADOR_TIMEOUT_S` deve ficar baixo e, em problemas grandes,
  prefira `modo="anual"` (mais rápido) ou processe via fila (Service Bus).
- **Health check:** configurar o *Health check path* do App Service para `/health`.
- **Worker correto:** usar o worker **uvicorn** no gunicorn (ASGI) — o gunicorn WSGI
  padrão mata requests em 30s.

---

## 8. Qualidade — testes como blindagem da arquitetura

`tests/` tem **um teste por fórmula** (rodam sem solver) e testes do modelo que
blindam invariantes de negócio:

| Teste | O que protege |
|---|---|
| `tests/calculos/test_calculos.py` | as fórmulas puras de `app/calculos/` |
| `tests/modelo/test_otimizar.py` | a otimização ponta a ponta |
| `tests/modelo/test_cascata.py` | o invariante da **cascata** (não coletar sem o caminho até a ETE) |
| `tests/modelo/test_expansao_ete.py` | a **expansão modular** da ETE (pacotes inteiros) |

Como `calculos/` e `modelo/` não dependem de FastAPI, a suíte roda rápido e localmente
(`pytest`), dando uma rede de segurança para a parte que mais muda (as fórmulas).
