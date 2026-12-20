from datetime import date
from decimal import Decimal

from tabela_precos.adapters.heuristica.estruturador import interpretar_notas
from tabela_precos.domain.modelos import TipoCorrecao


def test_interpreta_as_tres_erratas_do_exemplo_e_guarda_o_resto() -> None:
    notas = [
        "Poltrona Cambará (CAM-01), couro: R$ 7.940,00.",
        "Mesa lateral Quartzo em Travertino (QUA-45) sai de linha em 31/03/2027.",
        "Banqueta Alecrim 65 cm em Freijó (ALE-65): promoção até 31/01/2027; "
        "depois volta a valer R$ 1.650,00.",
        "Prazo de entrega de 45 dias.",
    ]
    correcoes, livres = interpretar_notas(notas)
    assert [(c.codigo, c.tipo) for c in correcoes] == [
        ("CAM-01", TipoCorrecao.NOVO_PRECO),
        ("QUA-45", TipoCorrecao.SAI_DE_LINHA),
        ("ALE-65", TipoCorrecao.PROMOCAO),
    ]
    assert correcoes[0].preco == Decimal("7940.00") and correcoes[0].variacao_contem == "couro"
    assert correcoes[1].data == date(2027, 3, 31)
    assert correcoes[2].preco_apos == Decimal("1650.00")
    assert livres == ["Prazo de entrega de 45 dias."]
