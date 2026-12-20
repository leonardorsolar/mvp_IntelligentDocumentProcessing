"""Adaptador Gemini (SDK oficial `google-genai`, resposta em JSON com esquema).

Credenciais: GEMINI_API_KEY no .env (chave gratuita do Google AI Studio serve para o protótipo).
"""

from __future__ import annotations

from typing import Any

from ...application.portas import Pagina
from .esquema import INSTRUCOES, SaidaLLM, mensagem_usuario
from .motor_base import ExtracaoRecusada, MotorLLM, PrecoModelo


class MotorGemini(MotorLLM):
    def __init__(self, modelo: str, preco: PrecoModelo, cliente: Any | None = None) -> None:
        super().__init__("gemini", modelo, preco)
        if cliente is None:
            from google import genai

            cliente = genai.Client()
        self._cliente: Any = cliente

    def _chamar(self, pagina: Pagina, imagem_png: bytes | None) -> tuple[SaidaLLM, int, int]:
        from google.genai import types

        partes: list[Any] = []
        if imagem_png is not None:
            partes.append(types.Part.from_bytes(data=imagem_png, mime_type="image/png"))
        partes.append(mensagem_usuario(pagina, com_texto=True))
        resp = self._cliente.models.generate_content(
            model=self.modelo,
            contents=partes,
            config=types.GenerateContentConfig(
                system_instruction=INSTRUCOES, response_mime_type="application/json", response_schema=SaidaLLM
            ),
        )
        if not resp.text:
            raise ExtracaoRecusada("Gemini não devolveu texto")
        uso = resp.usage_metadata
        return (
            SaidaLLM.model_validate_json(resp.text),
            int(getattr(uso, "prompt_token_count", 0) or 0),
            int(getattr(uso, "candidates_token_count", 0) or 0),
        )
