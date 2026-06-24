"""Entrypoint ASGI do Otimizador (App Service aponta para main:app).

Servico stateless: recebe os dados do backend, roda o MILP e devolve o plano.
A aplicacao (rotas, calculos, modelo, nucleo) fica no pacote app/.
"""
from fastapi import FastAPI
from app.api.rotas import router

app = FastAPI(
    title="Otimizador de CAPEX - Esgotamento Sanitario",
    version="1.0.0",
    description="Recebe os dados (do backend), roda o MILP e devolve o plano. Stateless.",
)
app.include_router(router)


@app.get("/")
def raiz():
    return {"servico": "otimizador-capex", "docs": "/docs"}
