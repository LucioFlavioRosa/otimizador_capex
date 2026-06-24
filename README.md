# Otimizador de CAPEX — Esgotamento Sanitário

Serviço **stateless** (deploy isolado no Azure App Service): recebe os dados do
backend, roda o modelo de otimização (MILP) e devolve o plano. **Não acessa banco** —
quem busca e salva dados é o backend.

## Onde mexer (importante)

> Este código é uma **aproximação**: as fórmulas mudam com frequência.
> Toda regra de cálculo fica em **`app/calculos/`**, um arquivo por assunto:

| Mudou... | Edite |
|---|---|
| CAPEX / OPEX | `app/calculos/custos.py` |
| Faturamento, arrecadação, paridade, adimplência | `app/calculos/receitas.py` |
| Vazão de esgoto (componente ETE) | `app/calculos/vazao.py` |
| Incremento de cobertura | `app/calculos/cobertura.py` |
| Fluxo de caixa / VPL | `app/calculos/vpl.py` |

A **estrutura do problema** (variáveis, restrições, objetivo) fica em `app/modelo/`
e muda pouco. O **contrato** com o backend (o que entra e sai) está em
`app/api/schemas.py`.

## Estrutura

```
.
├── main.py             # entrypoint ASGI (App Service usa main:app)
├── app/
│   ├── api/            # rotas + schemas (contrato com o backend)
│   ├── calculos/       # TODAS as fórmulas (mexa aqui)
│   ├── modelo/         # o MILP (variáveis, restrições, objetivo, solver)
│   └── nucleo/         # config + orquestração + análise
├── docs/               # documentação (arquitetura + técnica)
├── tests/              # 1 teste por fórmula (roda sem solver)
├── .github/workflows/  # CI (pytest) e deploy (App Service)
├── Dockerfile  .gitignore  .dockerignore  startup.sh
├── requirements.txt  requirements-dev.txt  pytest.ini
└── exemplo_request.json
```

## Rodar local

```bash
pip install -r requirements.txt
uvicorn main:app --reload
# docs interativas: http://localhost:8000/docs
```

Exemplo de chamada:

```bash
curl -X POST http://localhost:8000/otimizar \
  -H "Content-Type: application/json" \
  -d @exemplo_request.json
```

## Endpoints

- `POST /otimizar` — recebe `{unidade, precos_capex, sistemas, sub_bacias, parametros}` e devolve o plano (selecionadas + não selecionadas + indicadores).
- `POST /analise/custo-obra-obrigatoria?sub_bacia=SB07` — custo de impor uma obra.
- `GET /health`.

## Trocar de solver (benchmark)

Defina a variável de ambiente `OTIMIZADOR_SOLVER` = `SCIP` (default), `HIGHS` ou `GUROBI`.
Não muda o resultado (todos exatos) — muda só o desempenho.

## Testes

```bash
pip install -r requirements-dev.txt
pytest
```

---

## Deploy no Azure App Service

O repositório deve ter **na raiz** os arquivos `requirements.txt`, `Dockerfile`,
`startup.sh` e a pasta `app/` (ou seja, o conteúdo de `otimizador/`, não a pasta
`otimizador/` aninhada).

### Opção A — Container (recomendada; usa o Dockerfile)
1. App Service → *Web App for Containers* (Linux).
2. Aponte para a imagem (ACR/GitHub Actions) construída a partir do `Dockerfile`.
3. App Setting `WEBSITES_PORT=8000` (porta que o container escuta).

### Opção B — Código (build Oryx)
1. App Service Linux, stack **Python 3.11**.
2. **Startup Command:** `bash startup.sh` (ou a linha gunicorn com `-k uvicorn.workers.UvicornWorker --timeout 240`).
   - Não use o gunicorn padrão sem o worker uvicorn: ele é WSGI e mata requests após 30s.

### Configurações (App Settings)
| Variável | Default | Para que serve |
|---|---|---|
| `OTIMIZADOR_SOLVER` | `SCIP` | Solver: `SCIP`, `HIGHS` ou `GUROBI`. |
| `OTIMIZADOR_TIMEOUT_S` | `60` | Tempo máximo do solver (mantenha **bem abaixo de 230s**, o limite do front-end do App Service). |
| `WEB_CONCURRENCY` | `2` | Nº de workers (otimização é CPU-bound; não exagere). |
| `GUNICORN_TIMEOUT` | `240` | Timeout do worker (> timeout do solver). |

### Notas importantes
- **Health check:** configure o *Health check path* do App Service para `/health`.
- **Limite de 230s:** o load balancer do App Service derruba requests acima de ~230s.
  Como o otimizador pode demorar na escala real, mantenha `OTIMIZADOR_TIMEOUT_S` baixo e,
  para problemas grandes, prefira `modo="anual"`/horizonte menor — ou processe via fila
  (Service Bus) se algum cenário passar disso.
- **Solver:** o `ortools` já traz o SCIP embutido (wheels Linux) — não precisa instalar nada além.
- **CORS:** não é necessário aqui, pois quem chama o otimizador é o **backend** (servidor→servidor),
  não o navegador.
- **Stateless:** o serviço não usa banco nem disco — pode escalar horizontalmente sem estado.
