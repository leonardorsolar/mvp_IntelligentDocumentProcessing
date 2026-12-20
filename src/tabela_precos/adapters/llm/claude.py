"""Adaptador Claude (SDK oficial `anthropic`, saída estruturada com Pydantic).

Credenciais: `ant auth login` ou ANTHROPIC_API_KEY no .env (nunca no código).
"""

from __future__ import annotations

import base64
from typing import Any

from ...application.portas import Pagina
from .esquema import INSTRUCOES, SaidaLLM, mensagem_usuario
from .motor_base import ExtracaoRecusada, MotorLLM, PrecoModelo

PRECO_OPUS = PrecoModelo(4.0, 20.0)  # US$/MTok, claude-opus-5-5


class MotorClaude(MotorLLM):
    def __init__(
        self,
        modelo: str = "claude-opus-5-5",
        preco: PrecoModelo = PRECO_OPUS,
        cliente: Any | None = None,
        max_tokens: int = 16000,
    ) -> None:
        super().__init__("claude", modelo, preco)
        if cliente is None:
            import anthropic

            cliente = anthropic.Anthropic()
        self._cliente: Any = cliente
        self._max_tokens = max_tokens

    def _chamar(self, pagina: Pagina, imagem_png: bytes | None) -> tuple[SaidaLLM, int, int]:
        conteudo: list[dict[str, Any]] = []
        if imagem_png is not None:
            conteudo.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": base64.standard_b64encode(imagem_png).decode(),
                    },
                }
            )
        conteudo.append({"type": "text", "text": mensagem_usuario(pagina, com_texto=True)})
        resp = self._cliente.beta.messages.parse(
            model=self.modelo,
            max_tokens=self._max_tokens,
            system=INSTRUCOES,
            messages=[{"role": "user", "content": conteudo}],
            output_format=SaidaLLM,
            # se a política do modelo recusar, a própria API refaz a chamada num modelo de reserva
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            raise ExtracaoRecusada(f"Claude não devolveu saída válida (stop_reason={resp.stop_reason})")
        return resp.parsed_output, resp.usage.input_tokens, resp.usage.output_tokens
