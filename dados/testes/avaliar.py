"""Compara uma planilha extraída (xlsx) com o gabarito, usando a mesma avaliação do benchmark.

Uso: python avaliar.py gabarito.csv extraida.xlsx [--detalhe]
"""
from __future__ import annotations

import argparse
from decimal import Decimal
from pathlib import Path

import openpyxl

from tabela_precos.benchmark.avaliacao import Linha, avaliar, ler_gabarito


def ler_xlsx(caminho: str) -> list[Linha]:
    ws = openpyxl.load_workbook(caminho, read_only=True)["Preços"]
    linhas = ws.iter_rows(values_only=True)
    cab = [str(c) for c in next(linhas)]
    out = []
    for row in linhas:
        r = dict(zip(cab, row, strict=False))
        preco = r.get("Preço (R$)")
        out.append(Linha(str(r.get("Código") or ""), str(r.get("Produto") or ""), str(r.get("Variação") or ""),
                         Decimal(str(preco)).quantize(Decimal("0.01")) if preco is not None else None,
                         str(r.get("Revisar?") or "").lower().startswith("s")))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("gabarito")
    ap.add_argument("extraida")
    ap.add_argument("--detalhe", action="store_true")
    a = ap.parse_args()
    r = avaliar(ler_gabarito(Path(a.gabarito)), ler_xlsx(a.extraida))
    if a.detalhe:
        print("\n".join(r.detalhes))
    print(f"acerto={r.acerto:.1%} faltando={r.faltando} a_mais={r.a_mais} "
          f"alertas={r.revisar_pegos}/{r.revisar_gabarito} stp={r.stp:.0%} erros_silenciosos={r.erros_silenciosos}")
