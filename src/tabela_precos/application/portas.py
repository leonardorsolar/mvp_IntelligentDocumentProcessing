"""Portas da arquitetura hexagonal (ADR 0001): o que o núcleo espera do mundo de fora."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from ..domain.modelos import TabelaExtraida


class TipoPagina(StrEnum):
    DIGITAL = "digital"  # tem camada de texto
    ESCANEADA = "escaneada"  # só imagem


@dataclass(frozen=True)
class Palavra:
    texto: str
    x0: float
    x1: float
    topo: float
    base: float
    fonte: str = ""
    tamanho: float = 0.0


@dataclass(frozen=True)
class Pagina:
    numero: int
    largura: float
    altura: float
    tipo: TipoPagina
    palavras: tuple[Palavra, ...] = ()
    texto: str = ""


@dataclass
class Uso:
    """Consumo de uma chamada: base do custo e do tempo no benchmark."""

    motor: str
    tokens_entrada: int = 0
    tokens_saida: int = 0
    segundos: float = 0.0
    custo_usd: float = 0.0


@dataclass
class ResultadoPagina:
    tabela: TabelaExtraida
    uso: list[Uso] = field(default_factory=list)


class LeitorDePdf(Protocol):
    """Lê o PDF: palavras com posição e fonte (página digital) e imagem da página."""

    def paginas(self, caminho: str) -> list[Pagina]: ...

    def imagem(self, caminho: str, numero: int, dpi: int = 200) -> bytes: ...


class Estruturador(Protocol):
    """Caminho B, etapa 2: texto da página → itens (heurística ou LLM de texto)."""

    nome: str

    def estruturar(self, pagina: Pagina) -> ResultadoPagina: ...


class ExtratorDireto(Protocol):
    """Caminho A: imagem da página → itens (LLM com visão). O texto, se houver, vai junto para conferência."""

    nome: str

    def extrair(self, imagem_png: bytes, pagina: Pagina) -> ResultadoPagina: ...
