"""Adaptador para APIs no formato da OpenAI: OpenAI, Grok (xAI) e DeepSeek.

Grok e DeepSeek documentam oficialmente compatibilidade com o SDK `openai` trocando `base_url`.
Quando o provedor não aceita JSON Schema estrito, usa modo JSON simples e valida com Pydantic.
Credenciais: OPENAI_API_KEY, XAI_API_KEY, DEEPSEEK_API_KEY no .env.
"""

from __future__ import annotations

import base64
import json
import os
from typing import Any

from pydantic import ValidationError

from ...application.portas import Pagina
from .esquema import INSTRUCOES, SaidaLLM, mensagem_usuario
from .motor_base import ExtracaoRecusada, MotorLLM, PrecoModelo


class MotorOpenAICompativel(MotorLLM):
    def __init__(
        self,
        nome: str,
        modelo: str,
        preco: PrecoModelo,
        *,
        base_url: str | None = None,
        variavel_chave: str = "OPENAI_API_KEY",
        json_schema_estrito: bool = True,
        cliente: Any | None = None,
    ) -> None:
        super().__init__(nome, modelo, preco)
        if cliente is None:
            import openai

            cliente = openai.OpenAI(api_key=os.environ.get(variavel_chave), base_url=base_url)
        self._cliente: Any = cliente
        self._estrito = json_schema_estrito

    def _formato(self) -> dict[str, Any]:
        if self._estrito:
            return {
                "type": "json_schema",
                "json_schema": {"name": "tabela_precos", "schema": SaidaLLM.model_json_schema()},
            }
        return {"type": "json_object"}

    def _chamar(self, pagina: Pagina, imagem_png: bytes | None) -> tuple[SaidaLLM, int, int]:
        sistema = INSTRUCOES
        if not self._estrito:
            sistema += "\nResponda só com JSON neste esquema:\n" + json.dumps(SaidaLLM.model_json_schema())
        conteudo: list[dict[str, Any]] = [{"type": "text", "text": mensagem_usuario(pagina, com_texto=True)}]
        if imagem_png is not None:
            url = "data:image/png;base64," + base64.standard_b64encode(imagem_png).decode()
            conteudo.insert(0, {"type": "image_url", "image_url": {"url": url}})
        resp = self._cliente.chat.completions.create(
            model=self.modelo,
            messages=[{"role": "system", "content": sistema}, {"role": "user", "content": conteudo}],
            response_format=self._formato(),
        )
        texto = resp.choices[0].message.content or ""
        try:
            saida = SaidaLLM.model_validate_json(texto)
        except ValidationError as e:
            raise ExtracaoRecusada(f"{self.nome}: JSON fora do esquema ({e.error_count()} erros)") from e
        return saida, resp.usage.prompt_tokens, resp.usage.completion_tokens
