"""Modelos do domínio.

Os mesmos modelos geram o JSON Schema enviado aos LLMs (saída estruturada), então o contrato
entre o motor de extração e o resto do sistema é único.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Status(StrEnum):
    ATIVO = "ativo"
    SOB_CONSULTA = "sob consulta"
    INDISPONIVEL = "indisponível"
    PROMOCAO = "promoção"
    SAI_DE_LINHA = "sai de linha"


class Severidade(StrEnum):
    INFO = "info"  # registrado, não manda para revisão
    REVISAR = "revisar"  # a linha vai para a fila do revisor


class Alerta(BaseModel):
    model_config = ConfigDict(frozen=True)

    regra: str = Field(description="Identificador da regra que gerou o alerta, ex.: R03")
    mensagem: str
    severidade: Severidade = Severidade.REVISAR
    sugestao: Decimal | None = Field(default=None, description="Valor sugerido, quando a regra tem um palpite")


class ItemPreco(BaseModel):
    """Uma linha da planilha final: produto + variação + preço."""

    codigo: str = ""
    produto: str
    variacao: str = ""
    preco: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    status: Status = Status.ATIVO
    observacao: str = ""
    medidas: str = Field(default="", description="Dimensões do produto, quando não são opção de compra")
    preco_impresso: str = Field(default="", description="Texto exatamente como estava no PDF")
    pagina: int = Field(default=0, ge=0)
    origem: str = Field(default="", description="Motor/caminho que produziu a linha")
    confianca: float = Field(default=1.0, ge=0, le=1)
    valido_ate: date | None = None
    preco_apos_validade: Decimal | None = None
    alertas: list[Alerta] = Field(default_factory=list)

    @property
    def chave(self) -> tuple[str, str, str]:
        return (self.codigo, self.produto.casefold(), self.variacao.casefold())

    def alertar(self, alerta: Alerta) -> None:
        if alerta not in self.alertas:
            self.alertas.append(alerta)


class TipoCorrecao(StrEnum):
    NOVO_PRECO = "novo preço"
    SAI_DE_LINHA = "sai de linha"
    PROMOCAO = "promoção"


class Correcao(BaseModel):
    """Errata ou nota do fornecedor, já estruturada (o motor de extração faz a interpretação do texto)."""

    codigo: str
    variacao_contem: str = Field(default="", description="Trecho da variação afetada; vazio = todas do código")
    tipo: TipoCorrecao
    preco: Decimal | None = None
    data: date | None = None
    preco_apos: Decimal | None = None
    texto_original: str = ""


class TabelaExtraida(BaseModel):
    fornecedor: str = ""
    itens: list[ItemPreco] = Field(default_factory=list)
    correcoes: list[Correcao] = Field(default_factory=list)
    notas: list[str] = Field(default_factory=list, description="Notas do fornecedor não estruturadas")
