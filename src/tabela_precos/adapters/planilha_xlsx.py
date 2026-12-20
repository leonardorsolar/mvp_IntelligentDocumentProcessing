"""Exporta o resultado para xlsx: abas Preços (todas), Revisão (exceções) e Log."""

from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from ..application.pipeline import Resultado
from ..domain.modelos import ItemPreco
from ..domain.roteamento import precisa_revisao

COLUNAS: list[tuple[str, int]] = [
    ("Código", 11),
    ("Produto", 28),
    ("Variação", 34),
    ("Preço (R$)", 13),
    ("Status", 13),
    ("Medidas", 18),
    ("Observação", 36),
    ("Revisar?", 9),
    ("Motivos", 70),
    ("Preço impresso", 16),
    ("Página", 7),
    ("Origem", 18),
    ("Confiança", 10),
]
AMARELO = PatternFill("solid", start_color="FFF4CC")
CABECALHO = PatternFill("solid", start_color="1F2937")


def _linha(it: ItemPreco) -> list[object]:
    return [
        it.codigo,
        it.produto,
        it.variacao,
        float(it.preco) if it.preco is not None else None,
        str(it.status),
        it.medidas,
        it.observacao,
        "Sim" if precisa_revisao(it) else "Não",
        " | ".join(f"{a.regra}: {a.mensagem}" for a in it.alertas),
        it.preco_impresso,
        it.pagina,
        it.origem,
        round(it.confianca, 2),
    ]


def _aba(ws: Worksheet, itens: list[ItemPreco]) -> None:
    ws.append([c for c, _ in COLUNAS])
    for i, (_, largura) in enumerate(COLUNAS, 1):
        cel = ws.cell(row=1, column=i)
        cel.font, cel.fill = Font(bold=True, color="FFFFFF"), CABECALHO
        ws.column_dimensions[get_column_letter(i)].width = largura
    for it in itens:
        ws.append(_linha(it))
        if precisa_revisao(it):
            for cel in ws[ws.max_row]:
                cel.fill = AMARELO
        ws.cell(row=ws.max_row, column=4).number_format = "#,##0.00"
        ws.cell(row=ws.max_row, column=COLUNAS.index(("Motivos", 70)) + 1).alignment = Alignment(
            wrap_text=True, vertical="top"
        )
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def exportar(resultado: Resultado, caminho: str) -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Preços"
    _aba(ws, resultado.tabela.itens)
    _aba(wb.create_sheet("Revisão"), resultado.roteamento.para_revisar)
    log = wb.create_sheet("Log")
    for linha in resultado.log + [f"Nota do fornecedor: {n}" for n in resultado.tabela.notas]:
        log.append([linha])
    log.append(
        [
            f"Linhas: {len(resultado.tabela.itens)} | revisar: {len(resultado.roteamento.para_revisar)}"
            f" | STP: {resultado.roteamento.stp:.0%} | custo US$ {resultado.custo_usd:.4f}"
        ]
    )
    log.column_dimensions["A"].width = 140
    wb.save(caminho)
