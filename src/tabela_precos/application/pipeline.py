"""Orquestrador: classificar página → caminho A ou B → juntar → erratas → regras → roteamento.

Política padrão (ADR 0006): página digital vai pelo caminho B (texto); página escaneada pelo
caminho A (imagem). O benchmark força um caminho só para comparar.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import StrEnum

from ..domain.correcoes import aplicar_correcoes
from ..domain.modelos import Alerta, ItemPreco, Severidade, TabelaExtraida
from ..domain.regras import Contexto, conferir
from ..domain.roteamento import Roteamento, rotear
from .portas import Estruturador, ExtratorDireto, LeitorDePdf, Pagina, TipoPagina, Uso

log = logging.getLogger(__name__)


class Caminho(StrEnum):
    AUTO = "auto"  # B para digital, A para escaneada
    TEXTO = "texto"  # força B
    IMAGEM = "imagem"  # força A


@dataclass
class Resultado:
    tabela: TabelaExtraida
    roteamento: Roteamento
    uso: list[Uso] = field(default_factory=list)
    log: list[str] = field(default_factory=list)

    @property
    def custo_usd(self) -> float:
        return sum(u.custo_usd for u in self.uso)

    @property
    def segundos(self) -> float:
        return sum(u.segundos for u in self.uso)


class ProcessarTabela:
    def __init__(
        self,
        leitor: LeitorDePdf,
        estruturador: Estruturador,
        extrator_direto: ExtratorDireto | None = None,
        caminho: Caminho = Caminho.AUTO,
        contexto: Contexto | None = None,
        tolerar_falhas: bool = True,
    ) -> None:
        self.leitor = leitor
        self.estruturador = estruturador
        self.extrator_direto = extrator_direto
        self.caminho = caminho
        self.contexto = contexto or Contexto()
        # produção: página com falha vira pendência para o revisor; benchmark: a falha é do motor
        self.tolerar_falhas = tolerar_falhas

    def executar(self, pdf: str) -> Resultado:
        final = TabelaExtraida()
        uso: list[Uso] = []
        registro: list[str] = []
        for pagina in self.leitor.paginas(pdf):
            usar_imagem = self._usar_imagem(pagina)
            try:
                if usar_imagem:
                    assert self.extrator_direto is not None
                    r = self.extrator_direto.extrair(self.leitor.imagem(pdf, pagina.numero), pagina)
                else:
                    r = self.estruturador.estruturar(pagina)
            except Exception as erro:  # uma página com falha não derruba a tabela: vira pendência
                if not self.tolerar_falhas:
                    raise
                log.exception("Falha na página %s", pagina.numero)
                registro.append(f"Página {pagina.numero}: falha na extração ({erro}); revisar à mão")
                final.itens.append(_pendencia(pagina, str(erro)))
                continue
            registro.append(
                f"Página {pagina.numero} ({pagina.tipo}): {len(r.tabela.itens)} linhas via "
                f"{'imagem' if usar_imagem else 'texto'} [{r.uso[0].motor if r.uso else '-'}]"
            )
            _herdar_produto(final, r.tabela)
            final.itens += r.tabela.itens
            final.correcoes += r.tabela.correcoes
            final.notas += r.tabela.notas
            uso += r.uso
        for c in aplicar_correcoes(final):
            final.notas.append(c.texto_original or f"{c.tipo} {c.codigo}")
            registro.append(f"Errata sem linha correspondente: {c.codigo} ({c.tipo})")
        conferir(final, self.contexto)
        return Resultado(final, rotear(final), uso, registro)

    def _usar_imagem(self, pagina: Pagina) -> bool:
        if self.caminho is Caminho.TEXTO:
            return False
        if self.caminho is Caminho.IMAGEM or pagina.tipo is TipoPagina.ESCANEADA:
            if self.extrator_direto is None:
                if self.caminho is Caminho.IMAGEM:
                    raise ValueError("Caminho IMAGEM exige um extrator direto (LLM com visão)")
                return False
            return True
        return False


def _herdar_produto(final: TabelaExtraida, nova: TabelaExtraida) -> None:
    """Tabela que continua na página seguinte sem repetir o produto: as primeiras linhas sem produto
    herdam o produto da última linha da página anterior."""
    anterior = next((it.produto for it in reversed(final.itens) if it.produto), "")
    for it in nova.itens:
        if it.produto:
            break
        it.produto = anterior


def _pendencia(pagina: Pagina, erro: str) -> ItemPreco:
    item = ItemPreco(produto=f"(página {pagina.numero} não extraída)", pagina=pagina.numero, origem="falha")
    item.alertar(Alerta(regra="X01", mensagem=f"Falha na extração: {erro}", severidade=Severidade.REVISAR))
    return item
