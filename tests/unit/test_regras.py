from decimal import Decimal

from tabela_precos.domain.modelos import Severidade, Status, TabelaExtraida
from tabela_precos.domain.regras import (
    Completude,
    ConfiancaBaixa,
    Contexto,
    ForaDoPadraoDoProduto,
    LinhaDuplicada,
    NotaDoFornecedorCitaItem,
    OrdemDasVariacoes,
    SemPreco,
    VariacaoSobreTabelaAnterior,
    conferir,
)
from tabela_precos.domain.roteamento import precisa_revisao, rotear

from .conftest import GRADES, item


def regras_de(it: object) -> list[str]:
    return [a.regra for a in it.alertas]  # type: ignore[attr-defined]


def test_r01_sob_consulta_e_preco_nao_lido() -> None:
    t = TabelaExtraida(
        itens=[
            item("IPE-01", "Couro", None, status=Status.SOB_CONSULTA),
            item("JUC-01", "Grade 4", None, status=Status.INDISPONIVEL),
            item("X-1", "Única", None),
        ]
    )
    SemPreco().aplicar(t, Contexto())
    assert [regras_de(i) for i in t.itens] == [["R01"], [], ["R01"]]


def test_r02_pega_erro_de_casa_decimal_com_sugestao() -> None:
    # teste 2: LF-11 Branco impresso 56,00 entre 610 e 560
    t = TabelaExtraida(
        itens=[item("LF-11", v, p) for v, p in [("Latão", "610"), ("Preto", "560"), ("Branco", "56")]]
    )
    ForaDoPadraoDoProduto().aplicar(t, Contexto())
    assert regras_de(t.itens[2]) == ["R02"]
    assert t.itens[2].alertas[0].sugestao == Decimal("560")
    assert not t.itens[0].alertas and not t.itens[1].alertas


def test_r02_ignora_produto_com_poucas_linhas() -> None:
    t = TabelaExtraida(itens=[item("A", "1", "10"), item("A", "2", "1000")])
    ForaDoPadraoDoProduto().aplicar(t, Contexto())
    assert all(not i.alertas for i in t.itens)


def test_r03_aponta_so_o_culpado_e_sugere_13890(jat02: TabelaExtraida) -> None:
    OrdemDasVariacoes().aplicar(jat02, Contexto(ordem_variacoes=GRADES))
    com_alerta = [i for i in jat02.itens if i.alertas]
    assert [i.variacao for i in com_alerta] == ["3 lugares · Grade 2"]
    assert com_alerta[0].alertas[0].sugestao == Decimal("13890")


def test_r03_desligada_sem_escala_do_fornecedor(jat02: TabelaExtraida) -> None:
    OrdemDasVariacoes().aplicar(jat02, Contexto())
    assert all(not i.alertas for i in jat02.itens)


def test_r03_sequencia_correta_nao_alerta() -> None:
    t = TabelaExtraida(
        itens=[
            item("JAT-01", f"2 lugares · {g}", p)
            for g, p in zip(GRADES, ["9870", "10540", "11320", "12100", "14800"], strict=True)
        ]
    )
    OrdemDasVariacoes().aplicar(t, Contexto(ordem_variacoes=GRADES))
    assert all(not i.alertas for i in t.itens)


def test_r04_duplicada() -> None:
    t = TabelaExtraida(itens=[item("A", "Azul", "10"), item("A", "azul", "10")])
    LinhaDuplicada().aplicar(t, Contexto())
    assert regras_de(t.itens[1]) == ["R04"] and not t.itens[0].alertas


def test_r05_sem_codigo_so_registra() -> None:
    t = TabelaExtraida(itens=[item("", "1,60 x 2,30", "1290", "Tapete Duna")])
    Completude().aplicar(t, Contexto())
    assert t.itens[0].alertas[0].severidade is Severidade.INFO
    assert not precisa_revisao(t.itens[0])


def test_r06_nota_cita_codigo() -> None:
    t = TabelaExtraida(
        itens=[item("ARD-160", "Laca", "4000"), item("ARD-120", "Laca", "3000")],
        notas=["O ARD-160 em laca terá novo prazo de entrega."],
    )
    NotaDoFornecedorCitaItem().aplicar(t, Contexto())
    assert regras_de(t.itens[0]) == ["R06"] and not t.itens[1].alertas


def test_r07_tabela_anterior() -> None:
    t = TabelaExtraida(
        itens=[item("A", "1", "120", "P"), item("A", "2", "105", "P"), item("B", "1", "50", "Q")]
    )
    anterior = {("A", "p", "1"): Decimal("100"), ("A", "p", "2"): Decimal("100")}
    VariacaoSobreTabelaAnterior().aplicar(t, Contexto(tabela_anterior=anterior))
    assert regras_de(t.itens[0]) == ["R07"] and precisa_revisao(t.itens[0])
    assert not t.itens[1].alertas
    assert t.itens[2].alertas[0].severidade is Severidade.INFO  # item novo


def test_r08_confianca_baixa() -> None:
    t = TabelaExtraida(itens=[item("A", "1", "10", confianca=0.6), item("A", "2", "10", confianca=0.95)])
    ConfiancaBaixa().aplicar(t, Contexto(limiar_confianca=0.8))
    assert regras_de(t.itens[0]) == ["R08"] and not t.itens[1].alertas


def test_conferir_e_rotear_tabela_limpa_tem_stp_100() -> None:
    t = TabelaExtraida(
        itens=[item("SA-1001", f"Areia · {m}", p) for m, p in [("45x45", "189.90"), ("60x60", "239.90")]]
    )
    conferir(t)
    assert rotear(t).stp == 1.0


def test_conferir_jat02_manda_so_uma_linha_para_revisao(jat02: TabelaExtraida) -> None:
    conferir(jat02, Contexto(ordem_variacoes=GRADES))
    r = rotear(jat02)
    assert [i.variacao for i in r.para_revisar] == ["3 lugares · Grade 2"]
    assert r.stp == 0.8
