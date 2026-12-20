"""Base comum dos adaptadores de LLM: mede tempo e custo e converte para o domínio."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

from ...application.portas import Pagina, ResultadoPagina, Uso
from .esquema import SaidaLLM, para_dominio


@dataclass(frozen=True)
class PrecoModelo:
    """US$ por milhão de tokens (fonte: página de preços de cada provedor, em motores.yaml)."""

    entrada: float
    saida: float

    def custo(self, tokens_entrada: int, tokens_saida: int) -> float:
        return (tokens_entrada * self.entrada + tokens_saida * self.saida) / 1_000_000


class ExtracaoRecusada(RuntimeError):
    """O provedor recusou ou não devolveu JSON válido."""


class MotorLLM(ABC):
    """Serve às duas portas: ExtratorDireto (imagem) e Estruturador (só texto)."""

    def __init__(self, nome: str, modelo: str, preco: PrecoModelo) -> None:
        self.nome = nome
        self.modelo = modelo
        self.preco = preco

    @abstractmethod
    def _chamar(self, pagina: Pagina, imagem_png: bytes | None) -> tuple[SaidaLLM, int, int]:
        """Faz a chamada ao provedor e devolve (saída validada, tokens de entrada, tokens de saída)."""

    def extrair(self, imagem_png: bytes, pagina: Pagina) -> ResultadoPagina:
        return self._executar(pagina, imagem_png, sufixo="imagem")

    def estruturar(self, pagina: Pagina) -> ResultadoPagina:
        return self._executar(pagina, None, sufixo="texto")

    def _executar(self, pagina: Pagina, imagem_png: bytes | None, sufixo: str) -> ResultadoPagina:
        inicio = time.perf_counter()
        saida, t_in, t_out = self._chamar(pagina, imagem_png)
        uso = Uso(
            motor=f"{self.nome}/{sufixo}",
            tokens_entrada=t_in,
            tokens_saida=t_out,
            segundos=time.perf_counter() - inicio,
            custo_usd=self.preco.custo(t_in, t_out),
        )
        return ResultadoPagina(para_dominio(saida, pagina.numero, uso.motor), [uso])
