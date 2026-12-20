from decimal import Decimal

import pytest

from tabela_precos.domain.modelos import Status
from tabela_precos.domain.precos import formatar_brl, ler_preco


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("12.950,00", Decimal("12950.00")),
        ("R$ 1.390,00", Decimal("1390.00")),
        ("R$1.650,00.", Decimal("1650.00")),  # ponto final de frase colado (errata)
        ("1890,00", Decimal("1890.00")),  # sem separador de milhar (teste 8)
        ("59,90", Decimal("59.90")),
        ("5.290.00", Decimal("5290.00")),  # OCR troca vírgula por ponto
        ("890", Decimal("890.00")),
    ],
)
def test_le_precos_brasileiros(texto: str, esperado: Decimal) -> None:
    leitura = ler_preco(texto)
    assert leitura.valor == esperado
    assert leitura.status is Status.ATIVO
    assert leitura.alertas == []


def test_preco_sem_centavos_e_lido_mas_alertado() -> None:
    leitura = ler_preco("R$ 2.350")  # QUA-45 Travertino no PDF de exemplo
    assert leitura.valor == Decimal("2350.00")
    assert [a.regra for a in leitura.alertas] == ["P02"]


@pytest.mark.parametrize(
    ("texto", "status"),
    [
        ("sob consulta", Status.SOB_CONSULTA),
        ("Sob Consulta", Status.SOB_CONSULTA),
        ("lançamento", Status.SOB_CONSULTA),
        ("—", Status.INDISPONIVEL),
        ("-", Status.INDISPONIVEL),
        ("esgotado", Status.INDISPONIVEL),
    ],
)
def test_textos_sem_preco_viram_status(texto: str, status: Status) -> None:
    leitura = ler_preco(texto)
    assert leitura.valor is None
    assert leitura.status is status


@pytest.mark.parametrize("texto", ["", "abc", "12,5"])
def test_texto_invalido_gera_alerta(texto: str) -> None:
    leitura = ler_preco(texto)
    assert leitura.valor is None
    assert leitura.alertas


def test_formatar_brl() -> None:
    assert formatar_brl(Decimal("13890")) == "R$ 13.890,00"
    assert formatar_brl(None) == "—"


def test_dois_precos_na_mesma_celula_usa_o_ultimo_e_alerta() -> None:
    leitura = ler_preco("R$ 1.650,00 R$ 1.390,00")  # ALE-65: preço cheio riscado + promocional
    assert leitura.valor == Decimal("1390.00")
    assert [a.regra for a in leitura.alertas] == ["P04"]
