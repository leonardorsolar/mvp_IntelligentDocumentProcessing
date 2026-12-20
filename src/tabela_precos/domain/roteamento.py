"""Roteamento para revisão humana (ADR 0003): o humano vê só as exceções e aprova a tabela inteira."""

from __future__ import annotations

from dataclasses import dataclass

from .modelos import ItemPreco, Severidade, TabelaExtraida


def precisa_revisao(item: ItemPreco) -> bool:
    return any(a.severidade is Severidade.REVISAR for a in item.alertas)


@dataclass(frozen=True)
class Roteamento:
    prontas: list[ItemPreco]
    para_revisar: list[ItemPreco]

    @property
    def stp(self) -> float:
        """Straight-through processing: fração de linhas que dispensam revisão."""
        total = len(self.prontas) + len(self.para_revisar)
        return len(self.prontas) / total if total else 0.0


def rotear(tabela: TabelaExtraida) -> Roteamento:
    prontas = [it for it in tabela.itens if not precisa_revisao(it)]
    revisar = [it for it in tabela.itens if precisa_revisao(it)]
    return Roteamento(prontas, revisar)
