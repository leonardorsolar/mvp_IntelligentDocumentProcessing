"""Ponta a ponta com PDFs reais de teste (sem LLM): leitor pdfplumber + heurística + regras."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from tabela_precos.adapters.heuristica import EstruturadorHeuristico
from tabela_precos.adapters.leitor_pdfplumber import LeitorPdfplumber
from tabela_precos.adapters.planilha_xlsx import exportar
from tabela_precos.application.pipeline import ProcessarTabela
from tabela_precos.application.portas import TipoPagina

DADOS = Path(__file__).resolve().parents[2] / "dados" / "testes"
pytestmark = pytest.mark.skipif(not DADOS.exists(), reason="conjunto de testes não encontrado")


def test_leitor_classifica_pagina_digital() -> None:
    paginas = LeitorPdfplumber().paginas(str(DADOS / "teste1_textil_serra_azul.pdf"))
    assert [p.tipo for p in paginas] == [TipoPagina.DIGITAL]
    assert any(p.texto == "SA-1001" for p in paginas[0].palavras)


def test_teste2_pega_o_56_e_sugere_560(tmp_path: Path) -> None:
    r = ProcessarTabela(LeitorPdfplumber(), EstruturadorHeuristico()).executar(
        str(DADOS / "teste2_luminarias_farol.pdf")
    )
    assert len(r.tabela.itens) == 15
    [suspeito] = r.roteamento.para_revisar
    assert suspeito.preco == Decimal("56.00")
    assert any(a.sugestao == Decimal("560.00") for a in suspeito.alertas)
    exportar(r, str(tmp_path / "saida.xlsx"))
    assert (tmp_path / "saida.xlsx").stat().st_size > 0


def test_linha_de_comando(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from tabela_precos.cli import main

    saida = tmp_path / "t1.xlsx"
    assert main(["extrair", str(DADOS / "teste1_textil_serra_azul.pdf"), str(saida)]) == 0
    assert "11 linhas, 0 para revisão" in capsys.readouterr().out
