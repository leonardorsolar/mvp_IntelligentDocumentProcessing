from decimal import Decimal

import pytest

from tabela_precos.domain.modelos import ItemPreco, TabelaExtraida

GRADES = ("Grade 1", "Grade 2", "Grade 3", "Grade 4", "Couro")


def item(codigo: str, variacao: str, preco: str | None, produto: str = "Produto", **kw: object) -> ItemPreco:
    return ItemPreco(
        codigo=codigo,
        produto=produto,
        variacao=variacao,
        preco=Decimal(preco) if preco is not None else None,
        **kw,
    )  # type: ignore[arg-type]


@pytest.fixture
def jat02() -> TabelaExtraida:
    """JAT-02 do PDF de exemplo: Grade 2 impressa 1.389,00 (o padrão indica 13.890,00)."""
    precos = ["12950", "1389", "15210", "16340", "19870"]
    return TabelaExtraida(
        itens=[
            item("JAT-02", f"3 lugares · {g}", p, "Sofá Jatobá") for g, p in zip(GRADES, precos, strict=True)
        ]
    )
