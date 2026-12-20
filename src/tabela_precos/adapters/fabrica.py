"""Monta motores a partir de config/motores.yaml (composição: o único lugar que conhece os adaptadores)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from ..application.portas import Estruturador, ExtratorDireto
from .heuristica import EstruturadorHeuristico
from .llm.motor_base import MotorLLM, PrecoModelo

CONFIG_PADRAO = Path(__file__).resolve().parents[3] / "config" / "motores.yaml"


def carregar_config(caminho: Path = CONFIG_PADRAO) -> dict[str, dict[str, Any]]:
    with open(caminho, encoding="utf-8") as f:
        dados: dict[str, dict[str, dict[str, Any]]] = yaml.safe_load(f)
    return dados["motores"]


def criar_motor(nome: str, config: dict[str, dict[str, Any]] | None = None) -> Estruturador | MotorLLM:
    cfg = (config or carregar_config())[nome]
    tipo = cfg["tipo"]
    if tipo == "heuristica":
        return EstruturadorHeuristico()
    preco = PrecoModelo(**cfg["preco"])
    if tipo == "claude":
        from .llm.claude import MotorClaude

        return MotorClaude(cfg["modelo"], preco)
    if tipo == "gemini":
        from .llm.gemini import MotorGemini

        return MotorGemini(cfg["modelo"], preco)
    if tipo == "openai_compativel":
        from .llm.openai_compativel import MotorOpenAICompativel

        return MotorOpenAICompativel(
            nome,
            cfg["modelo"],
            preco,
            base_url=cfg.get("base_url"),
            variavel_chave=cfg.get("variavel_chave", "OPENAI_API_KEY"),
            json_schema_estrito=cfg.get("json_schema_estrito", True),
        )
    raise ValueError(f"Tipo de motor desconhecido: {tipo}")


def como_extrator_direto(motor: Estruturador | MotorLLM) -> ExtratorDireto | None:
    return motor if isinstance(motor, MotorLLM) else None
