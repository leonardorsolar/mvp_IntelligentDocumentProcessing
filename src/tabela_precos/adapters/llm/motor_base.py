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

    tentativas: int = 4
    espera_inicial: float = 2.0

    def _executar(self, pagina: Pagina, imagem_png: bytes | None, sufixo: str) -> ResultadoPagina:
        inicio = time.perf_counter()
        saida, t_in, t_out = self._com_retentativa(pagina, imagem_png)
        uso = Uso(
            motor=f"{self.nome}/{sufixo}",
            tokens_entrada=t_in,
            tokens_saida=t_out,
            segundos=time.perf_counter() - inicio,
            custo_usd=self.preco.custo(t_in, t_out),
        )
        return ResultadoPagina(para_dominio(saida, pagina.numero, uso.motor), [uso])

    def _com_retentativa(self, pagina: Pagina, imagem_png: bytes | None) -> tuple[SaidaLLM, int, int]:
        """Erros transitórios do provedor (429, 5xx, sobrecarga) são repetidos com espera exponencial."""
        for tentativa in range(1, self.tentativas + 1):
            try:
                return self._chamar(pagina, imagem_png)
            except Exception as e:
                if tentativa == self.tentativas or not erro_transitorio(e):
                    raise
                time.sleep(self.espera_inicial * 2 ** (tentativa - 1))
        raise AssertionError("inalcançável")


def erro_transitorio(e: Exception) -> bool:
    codigo = getattr(e, "status_code", None) or getattr(e, "code", None)
    return codigo in {408, 409, 429, 500, 502, 503, 504, 529}
