"""Adaptadores de LLM testados com clientes falsos (sem rede, sem chave)."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest

from tabela_precos.adapters.llm.claude import MotorClaude
from tabela_precos.adapters.llm.esquema import SaidaLLM, para_dominio
from tabela_precos.adapters.llm.motor_base import ExtracaoRecusada, PrecoModelo
from tabela_precos.adapters.llm.openai_compativel import MotorOpenAICompativel
from tabela_precos.application.portas import Pagina, TipoPagina
from tabela_precos.domain.modelos import Status, TipoCorrecao

SAIDA = {
    "itens": [
        {
            "codigo": "JAT-02",
            "produto": "Sofá Jatobá",
            "variacao": "3 lugares · Grade 2",
            "preco_texto": "1.389,00",
            "observacao": "",
            "confianca": 0.6,
        },
        {
            "codigo": "IPE-01",
            "produto": "Sofá Ipê",
            "variacao": "Módulo de canto · Couro",
            "preco_texto": "sob consulta",
            "observacao": "",
            "confianca": 1.0,
        },
    ],
    "correcoes": [
        {
            "codigo": "ALE-65",
            "variacao_contem": "Freijó",
            "tipo": "promoção",
            "preco_texto": "1.390,00",
            "data": "31/01/2027",
            "preco_apos_texto": "R$ 1.650,00",
            "texto_original": "...",
        }
    ],
    "notas": [],
}
for _linha in SAIDA["itens"]:  # type: ignore[attr-defined]
    _linha.setdefault("medidas", "")
PAGINA = Pagina(2, 595, 842, TipoPagina.DIGITAL, texto="JAT-02 ... 1.389,00")


def test_para_dominio_converte_preco_com_regra_do_dominio() -> None:
    t = para_dominio(SaidaLLM.model_validate(SAIDA), pagina=2, origem="x")
    assert t.itens[0].preco == Decimal("1389.00") and t.itens[0].confianca == 0.6
    assert t.itens[1].preco is None and t.itens[1].status is Status.SOB_CONSULTA
    c = t.correcoes[0]
    assert (c.tipo, c.preco, c.data, c.preco_apos) == (
        TipoCorrecao.PROMOCAO,
        Decimal("1390.00"),
        date(2027, 1, 31),
        Decimal("1650.00"),
    )


class AnthropicFalso:
    def __init__(self, stop_reason: str = "end_turn") -> None:
        self.kwargs: dict[str, Any] = {}
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))
        self.stop_reason = stop_reason

    def _parse(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        parsed = None if self.stop_reason == "refusal" else SaidaLLM.model_validate(SAIDA)
        return SimpleNamespace(
            parsed_output=parsed,
            stop_reason=self.stop_reason,
            usage=SimpleNamespace(input_tokens=2000, output_tokens=500),
        )


def test_claude_envia_imagem_e_texto_e_calcula_custo() -> None:
    cli = AnthropicFalso()
    r = MotorClaude("claude-opus-5-5", PrecoModelo(4, 20), cliente=cli).extrair(b"\x89PNG", PAGINA)
    conteudo = cli.kwargs["messages"][0]["content"]
    assert [c["type"] for c in conteudo] == ["image", "text"]
    assert "1.389,00" in conteudo[1]["text"]  # texto do PDF vai junto para conferência
    assert cli.kwargs["output_format"] is SaidaLLM
    assert len(r.tabela.itens) == 2
    assert r.uso[0].motor == "claude/imagem"
    assert r.uso[0].custo_usd == pytest.approx((2000 * 4 + 500 * 20) / 1e6)


def test_claude_so_texto_no_caminho_b() -> None:
    cli = AnthropicFalso()
    MotorClaude(cliente=cli).estruturar(PAGINA)
    assert [c["type"] for c in cli.kwargs["messages"][0]["content"]] == ["text"]


def test_claude_recusa_vira_excecao() -> None:
    with pytest.raises(ExtracaoRecusada):
        MotorClaude(cliente=AnthropicFalso("refusal")).estruturar(PAGINA)


class OpenAIFalso:
    def __init__(self, resposta: str) -> None:
        self.kwargs: dict[str, Any] = {}
        self.resposta = resposta
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        msg = SimpleNamespace(content=self.resposta)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=msg)],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50),
        )


def test_openai_compativel_modo_json_simples_para_deepseek() -> None:
    cli = OpenAIFalso(json.dumps(SAIDA))
    m = MotorOpenAICompativel(
        "deepseek", "deepseek-chat", PrecoModelo(0.28, 0.42), json_schema_estrito=False, cliente=cli
    )
    r = m.extrair(b"png", PAGINA)
    assert cli.kwargs["response_format"] == {"type": "json_object"}
    assert "esquema" in cli.kwargs["messages"][0]["content"]
    assert cli.kwargs["messages"][1]["content"][0]["type"] == "image_url"
    assert r.uso[0].motor == "deepseek/imagem"


def test_openai_compativel_json_invalido_vira_excecao() -> None:
    m = MotorOpenAICompativel("grok", "grok-4", PrecoModelo(3, 15), cliente=OpenAIFalso('{"itens": "x"}'))
    with pytest.raises(ExtracaoRecusada):
        m.estruturar(PAGINA)


class GeminiFalso:
    def __init__(self) -> None:
        self.kwargs: dict[str, Any] = {}
        self.models = SimpleNamespace(generate_content=self._gen)

    def _gen(self, **kwargs: Any) -> Any:
        self.kwargs = kwargs
        return SimpleNamespace(
            text=json.dumps(SAIDA),
            usage_metadata=SimpleNamespace(prompt_token_count=1000, candidates_token_count=200),
        )


def test_gemini_pede_json_no_esquema_e_mede_tokens() -> None:
    from tabela_precos.adapters.llm.gemini import MotorGemini

    cli = GeminiFalso()
    r = MotorGemini("gemini-x", PrecoModelo(1, 10), cliente=cli).extrair(b"\x89PNG", PAGINA)
    assert cli.kwargs["config"].response_schema is SaidaLLM
    assert len(cli.kwargs["contents"]) == 2  # imagem + texto
    assert (r.uso[0].tokens_entrada, r.uso[0].tokens_saida) == (1000, 200)


class Erro503(Exception):
    code = 503


def test_retentativa_em_erro_transitorio_e_desiste_em_erro_definitivo() -> None:
    chamadas = {"n": 0}

    class Instavel(AnthropicFalso):
        def _parse(self, **kwargs: Any) -> Any:
            chamadas["n"] += 1
            if chamadas["n"] < 3:
                raise Erro503("high demand")
            return super()._parse(**kwargs)

    m = MotorClaude(cliente=Instavel())
    m.espera_inicial = 0
    assert len(m.estruturar(PAGINA).tabela.itens) == 2 and chamadas["n"] == 3

    class Definitivo(AnthropicFalso):
        def _parse(self, **kwargs: Any) -> Any:
            chamadas["n"] += 1
            raise ValueError("chave inválida")

    chamadas["n"] = 0
    m = MotorClaude(cliente=Definitivo())
    m.espera_inicial = 0
    with pytest.raises(ValueError):
        m.estruturar(PAGINA)
    assert chamadas["n"] == 1


def test_medidas_tem_campo_proprio() -> None:
    dados = {**SAIDA, "itens": [{**SAIDA["itens"][0], "medidas": "220 × 95 × 80"}]}  # type: ignore[dict-item]
    t = para_dominio(SaidaLLM.model_validate(dados), pagina=2, origem="x")
    assert t.itens[0].medidas == "220 × 95 × 80" and t.itens[0].variacao == "3 lugares · Grade 2"
