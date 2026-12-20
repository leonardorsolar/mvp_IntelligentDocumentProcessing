"""Pipeline testado com portas falsas: nenhuma dependência de PDF ou LLM."""

from __future__ import annotations

from decimal import Decimal

import pytest

from tabela_precos.application.pipeline import Caminho, ProcessarTabela
from tabela_precos.application.portas import Pagina, ResultadoPagina, TipoPagina, Uso
from tabela_precos.domain.modelos import Correcao, ItemPreco, TabelaExtraida, TipoCorrecao


class LeitorFalso:
    def __init__(self, tipos: list[TipoPagina]) -> None:
        self.tipos = tipos

    def paginas(self, caminho: str) -> list[Pagina]:
        return [Pagina(i, 595, 842, t) for i, t in enumerate(self.tipos, 1)]

    def imagem(self, caminho: str, numero: int, dpi: int = 200) -> bytes:
        return b"png"


class MotorFalso:
    def __init__(self, nome: str, por_pagina: dict[int, TabelaExtraida], falha_em: int | None = None) -> None:
        self.nome = nome
        self.por_pagina = por_pagina
        self.falha_em = falha_em
        self.chamadas: list[int] = []

    def _r(self, pagina: Pagina) -> ResultadoPagina:
        self.chamadas.append(pagina.numero)
        if pagina.numero == self.falha_em:
            raise RuntimeError("tempo esgotado")
        return ResultadoPagina(self.por_pagina.get(pagina.numero, TabelaExtraida()), [Uso(self.nome, custo_usd=0.01)])

    def estruturar(self, pagina: Pagina) -> ResultadoPagina:
        return self._r(pagina)

    def extrair(self, imagem_png: bytes, pagina: Pagina) -> ResultadoPagina:
        return self._r(pagina)


def it(cod: str, prod: str, var: str, preco: str) -> ItemPreco:
    return ItemPreco(codigo=cod, produto=prod, variacao=var, preco=Decimal(preco))


def test_auto_manda_digital_para_texto_e_escaneada_para_imagem() -> None:
    texto, visao = MotorFalso("texto", {}), MotorFalso("visao", {})
    ProcessarTabela(LeitorFalso([TipoPagina.DIGITAL, TipoPagina.ESCANEADA]), texto, visao).executar("x.pdf")
    assert texto.chamadas == [1] and visao.chamadas == [2]


def test_caminho_imagem_forcado_para_o_benchmark() -> None:
    texto, visao = MotorFalso("texto", {}), MotorFalso("visao", {})
    ProcessarTabela(LeitorFalso([TipoPagina.DIGITAL]), texto, visao, Caminho.IMAGEM).executar("x.pdf")
    assert texto.chamadas == [] and visao.chamadas == [1]


def test_sem_motor_de_visao_escaneada_cai_no_texto() -> None:
    texto = MotorFalso("texto", {})
    ProcessarTabela(LeitorFalso([TipoPagina.ESCANEADA]), texto).executar("x.pdf")
    assert texto.chamadas == [1]


def test_caminho_imagem_sem_motor_de_visao_e_erro_de_configuracao() -> None:
    p = ProcessarTabela(LeitorFalso([TipoPagina.DIGITAL]), MotorFalso("t", {}), None, Caminho.IMAGEM)
    with pytest.raises(ValueError):
        p.executar("x.pdf")


def test_errata_de_outra_pagina_e_aplicada_e_custo_somado() -> None:
    pag1 = TabelaExtraida(itens=[it("CAM-01", "Poltrona", "Couro", "7490")])
    pag2 = TabelaExtraida(
        correcoes=[
            Correcao(codigo="CAM-01", variacao_contem="couro", tipo=TipoCorrecao.NOVO_PRECO, preco=Decimal("7940"))
        ]
    )
    r = ProcessarTabela(LeitorFalso([TipoPagina.DIGITAL] * 2), MotorFalso("t", {1: pag1, 2: pag2})).executar("x")
    assert r.tabela.itens[0].preco == Decimal("7940")
    assert r.roteamento.para_revisar == r.tabela.itens
    assert r.custo_usd == pytest.approx(0.02)


def test_continuacao_herda_produto_da_pagina_anterior() -> None:
    pag1 = TabelaExtraida(itens=[it("IPE-01", "Sofá Ipê", "Grade 1", "100")])
    pag2 = TabelaExtraida(itens=[it("IPE-03", "", "Grade 1", "90"), it("MAR-01", "Mesa", "Única", "50")])
    r = ProcessarTabela(LeitorFalso([TipoPagina.DIGITAL] * 2), MotorFalso("t", {1: pag1, 2: pag2})).executar("x")
    assert [i.produto for i in r.tabela.itens] == ["Sofá Ipê", "Sofá Ipê", "Mesa"]


def test_falha_numa_pagina_vira_pendencia_e_nao_derruba_a_tabela() -> None:
    pag1 = TabelaExtraida(itens=[it("A-01", "Cadeira", "Única", "100")])
    r = ProcessarTabela(LeitorFalso([TipoPagina.DIGITAL] * 2), MotorFalso("t", {1: pag1}, falha_em=2)).executar("x")
    assert len(r.tabela.itens) == 2
    assert r.tabela.itens[1].alertas[0].regra == "X01"
    assert "falha" in r.log[-1]


def test_no_benchmark_a_falha_e_propagada() -> None:
    p = ProcessarTabela(LeitorFalso([TipoPagina.DIGITAL]), MotorFalso("t", {}, falha_em=1), tolerar_falhas=False)
    with pytest.raises(RuntimeError):
        p.executar("x")
