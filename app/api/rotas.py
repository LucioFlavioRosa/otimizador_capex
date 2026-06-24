"""Endpoints. Recebem o request, chamam o nucleo e devolvem o JSON."""
from fastapi import APIRouter, HTTPException
from app.api.schemas import OtimizacaoRequest, PlanoResposta
from app.nucleo import orquestrador, analise

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


@router.post("/otimizar", response_model=PlanoResposta)
def otimizar(req: OtimizacaoRequest):
    return orquestrador.otimizar(req)


@router.post("/analise/custo-obra-obrigatoria")
def custo_obra_obrigatoria(req: OtimizacaoRequest, sub_bacia: str):
    ids = {s.id for s in req.sub_bacias}
    if sub_bacia not in ids:
        raise HTTPException(status_code=404, detail=f"sub-bacia '{sub_bacia}' nao encontrada")
    return analise.custo_de_forcar_obra(req, sub_bacia)
