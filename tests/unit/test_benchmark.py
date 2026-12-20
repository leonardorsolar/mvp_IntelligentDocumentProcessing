from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from tabela_precos.application.pipeline import ProcessarTabela
from tabela_precos.application.portas import TipoPagina
from tabela_precos.benchmark.avaliacao import Linha, avaliar
from tabela_precos.benchmark.executor import CasoDeTeste, executar
from tabela_precos.benchmark.relatorio import gravar, tabela_markdown
from tabela_precos.domain.modelos import ItemPreco, TabelaExtraida

from .test_pipeline import LeitorFalso, MotorFalso


def L(cod: str, var: str, preco: str | None, revisar: bool = False, prod: str = "P") -> Linha:
    return Linha(cod, prod, var, Decimal(preco) if preco else None, revisar)


def test_metodo_omni_conta_campos_divergentes() -> None:
    gab = [L("A", "Azul", "10.00"), L("A", "Verde", "12.00"), L("B", "Única", "56.00", revisar=True)]
    ext = [L("A", "azul", "10.00"), L("A", "Verde", "21.00"), L("B", "Única", "56.00", revisar=True)]
    r = avaliar(gab, ext)
    assert r.campos_errados == 1
    assert r.acerto == 1 - 1 / 9
    assert (r.revisar_pegos, r.revisar_gabarito) == (1, 1)
    assert r.erros_silenciosos == 1  # o 21,00 errado saiu sem revisão
    assert (r.erros_preco, r.erros_variacao, r.erros_produto) == (1, 0, 0)
    assert r.stp == 2 / 3


def test_linha_inventada_sem_revisao_e_erro_silencioso() -> None:
    r = avaliar([L("A", "Azul", "10.00")], [L("A", "Azul", "10.00"), L("Z", "?", "1.00")])
    assert (r.a_mais, r.erros_silenciosos, r.acerto) == (1, 1, 1.0)


def test_linha_faltando_conta_todos_os_campos() -> None:
    r = avaliar([L("A", "Azul", "10.00")], [])
    assert (r.faltando, r.acerto) == (1, 0.0)


def test_executor_registra_falha_de_inicializacao_sem_derrubar(tmp_path: Path) -> None:
    gab = tmp_path / "g.csv"
    gab.write_text(
        "codigo,produto,variacao,preco,status,observacao,deve_revisar\nA,P,Azul,10.00,ativo,,nao\n",
        encoding="utf-8",
    )
    caso = CasoDeTeste("t", tmp_path / "x.pdf", gab, "desenvolvimento", 1)
    tabela = TabelaExtraida(itens=[ItemPreco(codigo="A", produto="P", variacao="Azul", preco=Decimal("10"))])

    def fabrica(nome: str) -> ProcessarTabela:
        if nome == "sem-chave":
            raise RuntimeError("ANTHROPIC_API_KEY ausente")
        return ProcessarTabela(LeitorFalso([TipoPagina.DIGITAL]), MotorFalso("t", {1: tabela}))

    res = executar(["bom", "sem-chave"], [caso], fabrica)
    assert res[0].total().acerto == 1.0 and res[0].custo_por_pagina == 0.01
    assert res[1].falhas == 1 and "ausente" in res[1].casos[0].erro
    md = tabela_markdown(res)
    assert "| bom | 100,0% |" in md
    assert gravar(res, tmp_path / "out").exists()
