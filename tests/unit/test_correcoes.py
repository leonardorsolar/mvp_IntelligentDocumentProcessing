from datetime import date
from decimal import Decimal

from tabela_precos.domain.correcoes import aplicar_correcoes
from tabela_precos.domain.modelos import Correcao, Status, TabelaExtraida, TipoCorrecao
from tabela_precos.domain.roteamento import precisa_revisao

from .conftest import item


def test_errata_de_preco_aplica_valor_vigente_e_manda_revisar() -> None:
    t = TabelaExtraida(
        itens=[item("CAM-01", "Única · Grade 1", "5490"), item("CAM-01", "Única · Couro", "7490")],
        correcoes=[
            Correcao(
                codigo="CAM-01",
                variacao_contem="couro",
                tipo=TipoCorrecao.NOVO_PRECO,
                preco=Decimal("7940"),
                texto_original="Poltrona Cambará (CAM-01), couro: R$ 7.940,00",
            )
        ],
    )
    assert aplicar_correcoes(t) == []
    couro = t.itens[1]
    assert couro.preco == Decimal("7940")
    assert "impresso R$ 7.490,00" in couro.observacao
    assert precisa_revisao(couro)
    assert not t.itens[0].alertas  # Grade 1 não foi tocada


def test_sai_de_linha() -> None:
    t = TabelaExtraida(
        itens=[item("QUA-45", "Ø 45 × 55 cm · Travertino", "2350")],
        correcoes=[
            Correcao(
                codigo="QUA-45",
                variacao_contem="travertino",
                tipo=TipoCorrecao.SAI_DE_LINHA,
                data=date(2027, 3, 31),
            )
        ],
    )
    aplicar_correcoes(t)
    it = t.itens[0]
    assert it.status is Status.SAI_DE_LINHA and it.valido_ate == date(2027, 3, 31)
    assert it.preco == Decimal("2350") and "31/03/2027" in it.observacao


def test_promocao_guarda_preco_depois_da_validade() -> None:
    t = TabelaExtraida(
        itens=[item("ALE-65", "Assento a 65 cm · Freijó", "1650")],
        correcoes=[
            Correcao(
                codigo="ALE-65",
                variacao_contem="freijó",
                tipo=TipoCorrecao.PROMOCAO,
                preco=Decimal("1390"),
                data=date(2027, 1, 31),
                preco_apos=Decimal("1650"),
            )
        ],
    )
    aplicar_correcoes(t)
    it = t.itens[0]
    assert (it.preco, it.status, it.preco_apos_validade) == (
        Decimal("1390"),
        Status.PROMOCAO,
        Decimal("1650"),
    )
    assert precisa_revisao(it)


def test_correcao_sem_linha_correspondente_e_devolvida() -> None:
    c = Correcao(codigo="XYZ-99", tipo=TipoCorrecao.NOVO_PRECO, preco=Decimal("1"))
    t = TabelaExtraida(itens=[item("A", "1", "10")], correcoes=[c])
    assert aplicar_correcoes(t) == [c]
