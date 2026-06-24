"""Configuracoes do servico (via variaveis de ambiente)."""
import os


class Settings:
    solver: str = os.getenv("OTIMIZADOR_SOLVER", "SCIP")          # "SCIP" | "HIGHS" | "GUROBI"
    timeout_s: float = float(os.getenv("OTIMIZADOR_TIMEOUT_S", "60"))


settings = Settings()
