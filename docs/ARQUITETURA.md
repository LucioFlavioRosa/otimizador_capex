# Arquitetura

Três deploys independentes no Azure App Service:

```
[Front]  ──HTTP──▶  [Backend]  ──HTTP──▶  [Otimizador]  (este repo)
                       │ 1. busca tudo no banco          │
                       │ 2. monta o payload  ────────────▶ recebe dados, roda o MILP
                       │ 4. salva o resultado            │ 3. devolve o resultado
                       ◀────────────────────────────────── (stateless: sem banco)
                       5. responde ao Front
```

O **Otimizador é stateless**: não acessa banco nem disco. Recebe os dados prontos
(via `POST /otimizar`), calcula e devolve. Quem busca/persiste é o Backend.

## Camadas (pacote `app/`)

```
api/        contrato (schemas Pydantic) + rotas
calculos/   TODAS as formulas (puras, sem solver) — onde se mexe com frequencia
modelo/     o MILP (variaveis, restricoes, objetivo, solver) — muda pouco
nucleo/     config + orquestracao (orquestrador) + analise (what-if)
```

Direção das dependências: `api → nucleo → modelo/calculos → schemas`.
As camadas internas não importam FastAPI, então `calculos/` e `modelo/` são
testáveis sem subir a API.
