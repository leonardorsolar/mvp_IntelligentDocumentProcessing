"""Linha de comando.

tabela-precos extrair tabela.pdf saida.xlsx [--motor heuristica] [--caminho auto|texto|imagem]
              [--visao claude] [--escala "Grade 1,Grade 2,Grade 3,Grade 4,Couro"]
"""

from __future__ import annotations

import argparse
import logging

from .adapters.fabrica import como_extrator_direto, criar_motor
from .adapters.leitor_pdfplumber import LeitorPdfplumber
from .adapters.planilha_xlsx import exportar
from .application.pipeline import Caminho, ProcessarTabela
from .domain.regras import Contexto


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tabela-precos", description="Tabela de preços em PDF → planilha conferível")
    sub = ap.add_subparsers(dest="comando", required=True)
    ex = sub.add_parser("extrair")
    ex.add_argument("pdf")
    ex.add_argument("saida")
    ex.add_argument("--motor", default="heuristica", help="estruturador de texto (caminho B), ver config/motores.yaml")
    ex.add_argument(
        "--visao",
        default=None,
        help="motor com visão para o caminho A (página escaneada ou --caminho imagem)",
    )
    ex.add_argument("--caminho", default="auto", choices=[c.value for c in Caminho])
    ex.add_argument("--escala", default="", help="ordem crescente de preço das variações, separada por vírgula")
    bm = sub.add_parser("benchmark", help="compara motores no conjunto de teste (método Omni)")
    bm.add_argument(
        "--concorrentes",
        default="heuristica:texto",
        help="lista separada por vírgula, ex.: heuristica:texto,claude:texto,claude:imagem",
    )
    bm.add_argument("--conjunto", default="dados/testes/conjunto.yaml")
    bm.add_argument("--saida", default="resultados")
    a = ap.parse_args(argv)

    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass
    logging.basicConfig(level=logging.WARNING)
    if a.comando == "benchmark":
        return _benchmark(a.concorrentes, a.conjunto, a.saida)

    estruturador = criar_motor(a.motor)
    visao = como_extrator_direto(criar_motor(a.visao)) if a.visao else None
    ctx = Contexto(ordem_variacoes=tuple(s.strip() for s in a.escala.split(",") if s.strip()))
    resultado = ProcessarTabela(LeitorPdfplumber(), estruturador, visao, Caminho(a.caminho), ctx).executar(a.pdf)
    exportar(resultado, a.saida)
    r = resultado.roteamento
    print(
        f"{len(resultado.tabela.itens)} linhas, {len(r.para_revisar)} para revisão (STP {r.stp:.0%}), "
        f"custo US$ {resultado.custo_usd:.4f} → {a.saida}"
    )
    return 0


def _benchmark(concorrentes: str, conjunto: str, saida: str) -> int:
    from pathlib import Path

    from .benchmark.executor import carregar_conjunto, executar
    from .benchmark.relatorio import gravar, tabela_markdown

    casos = carregar_conjunto(Path(conjunto))
    resultados = executar([c.strip() for c in concorrentes.split(",") if c.strip()], casos)
    md = gravar(resultados, Path(saida))
    print(tabela_markdown(resultados))
    print(f"\nRelatório completo: {md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
