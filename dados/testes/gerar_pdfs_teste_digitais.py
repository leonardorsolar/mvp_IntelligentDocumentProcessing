"""Gera 5 tabelas de preço FICTÍCIAS em PDF digital (testes 4 a 8) e o gabarito de cada uma.

Cada PDF exercita um layout diferente. O gabarito segue as hipóteses aprovadas em 20/12/2026
(ver testes/PLANO_DE_TESTE.md): colunas codigo, produto, variacao, preco, status, observacao, deve_revisar.
"""
from __future__ import annotations

import csv
import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = os.path.dirname(os.path.abspath(__file__))
CAMPOS = ["codigo", "produto", "variacao", "preco", "status", "observacao", "deve_revisar"]
st = getSampleStyleSheet()


def brl(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def linha(cod, prod, var, preco, status="ativo", obs="", revisar="nao"):
    return [cod, prod, var, f"{preco:.2f}" if preco is not None else "", status, obs, revisar]


def gab(nome: str, linhas: list[list[str]]) -> None:
    with open(os.path.join(OUT, nome), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CAMPOS)
        w.writerows(linhas)


# 4) Lista sem bordas, com pontilhado; variações em sub-linhas recuadas; cabeçalho "Valor".
def pdf4() -> None:
    nome = "teste4_cadeiras_orla.pdf"
    c = canvas.Canvas(os.path.join(OUT, nome), pagesize=A4)
    c.setTitle("Teste 4 - Cadeiras Orla (fictícia)")
    w, h = A4
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, h - 60, "CADEIRAS ORLA — Lista de valores 2027")
    c.setFont("Helvetica", 9)
    c.drawString(50, h - 78, "Documento fictício para teste. Valores unitários em R$, frete FOB.")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, h - 110, "Item")
    c.drawRightString(w - 50, h - 110, "Valor")
    itens = [
        ("OR-01", "Cadeira Orla", [("Assento palha", 890.0), ("Assento estofado", 960.0)]),
        ("OR-02", "Cadeira Orla com braço", [("Assento palha", 1120.0), ("Assento estofado", 1195.0)]),
        ("OR-05", "Banco Orla", [("1,20 m", 1480.0), ("1,60 m", 1790.0)]),
        ("OR-09", "Poltrona Orla", [("Tecido linho", 2340.0), ("Couro natural", None)]),
    ]
    g, y = [], h - 135
    for cod, prod, vs in itens:
        c.setFont("Helvetica-Bold", 10)
        c.drawString(50, y, f"{cod}  {prod}")
        y -= 16
        for var, p in vs:
            c.setFont("Helvetica", 10)
            txt = brl(p) if p is not None else "sob consulta"
            c.drawString(70, y, var)
            dots_x0 = 70 + c.stringWidth(var, "Helvetica", 10) + 4
            dots_x1 = w - 50 - c.stringWidth(txt, "Helvetica", 10) - 4
            c.drawString(dots_x0, y, "." * int((dots_x1 - dots_x0) / c.stringWidth(".", "Helvetica", 10)))
            c.drawRightString(w - 50, y, txt)
            if p is None:
                g.append(linha(cod, prod, var, None, "sob consulta", "pedir cotação", "sim"))
            else:
                g.append(linha(cod, prod, var, p))
            y -= 15
        y -= 8
    c.save()
    gab("teste4_gabarito.csv", g)


# 5) Várias tabelas na mesma página (uma por categoria); cabeçalho "Preço Unit."; coluna "Un.".
def pdf5() -> None:
    nome = "teste5_utilidades_ponte.pdf"
    doc = SimpleDocTemplate(os.path.join(OUT, nome), pagesize=A4, title="Teste 5 - Utilidades Ponte (fictícia)")
    blocos = [
        ("Cozinha", [("UP-101", "Jogo de facas", "Inox · 5 peças", "cj", 349.9), ("UP-102", "Tábua de corte", "Teca · 40x25", "un", 129.0),
                     ("UP-103", "Tábua de corte", "Teca · 50x30", "un", 169.0)]),
        ("Mesa posta", [("UP-201", "Prato raso", "Porcelana branca", "cx 6", 238.8), ("UP-202", "Taça de vinho", "Cristal 450 ml", "cx 6", 312.0),
                        ("UP-203", "Sousplat", "Rattan natural", "un", 59.9)]),
        ("Banho", [("UP-301", "Toalha de banho", "Algodão egípcio · Branca", "un", 149.0), ("UP-301", "Toalha de banho", "Algodão egípcio · Cinza", "un", 149.0)]),
    ]
    els = [Paragraph("Utilidades Ponte — Tabela de preços ao lojista", st["Title"]),
           Paragraph("Documento fictício para teste. Preços sem impostos. Validade: 01/01 a 31/03/2027.", st["Normal"])]
    g = []
    for cat, linhas in blocos:
        els += [Spacer(1, 10), Paragraph(cat, st["Heading2"])]
        rows = [["Código", "Produto", "Especificação", "Un.", "Preço Unit."]]
        for cod, prod, esp, un, p in linhas:
            rows.append([cod, prod, esp, un, brl(p)])
            g.append(linha(cod, prod, esp, p, obs=f"unidade: {un}"))
        t = Table(rows, colWidths=[60, 120, 170, 45, 80])
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), .8, colors.black), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                               ("ALIGN", (4, 0), (4, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
        els.append(t)
    doc.build(els)
    gab("teste5_gabarito.csv", g)


# 6) Preço por m² (revestimentos): duas colunas numéricas, só uma é preço; outra é m² por caixa.
def pdf6() -> None:
    nome = "teste6_revestimentos_pedra_alta.pdf"
    doc = SimpleDocTemplate(os.path.join(OUT, nome), pagesize=A4, title="Teste 6 - Revestimentos Pedra Alta (fictícia)")
    rows = [["Código", "Linha", "Formato (cm)", "Acabamento", "m²/caixa", "R$/m²"]]
    dados = [("PA-60A", "Basalto", "60x60", "Acetinado", 1.44, 189.9), ("PA-60P", "Basalto", "60x60", "Polido", 1.44, 214.9),
             ("PA-12A", "Basalto", "60x120", "Acetinado", 1.44, 259.9), ("PA-20N", "Areia", "20x120", "Natural", 1.20, 149.5),
             ("PA-90N", "Areia", "90x90", "Natural", 1.62, 0.0)]
    g = []
    for cod, lin, fmt, acab, m2, p in dados:
        rows.append([cod, lin, fmt, acab, f"{m2:.2f}".replace(".", ","), brl(p) if p else "lançamento"])
        if p:
            g.append(linha(cod, lin, f"{fmt} · {acab}", p, obs="preço por m²"))
        else:
            g.append(linha(cod, lin, f"{fmt} · {acab}", None, "sob consulta", "lançamento sem preço", "sim"))
    t = Table(rows, colWidths=[60, 80, 80, 80, 60, 70])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .4, colors.grey), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                           ("ALIGN", (4, 0), (-1, -1), "RIGHT")]))
    doc.build([Paragraph("Pedra Alta Revestimentos · Tabela 1/2027", st["Title"]),
               Paragraph("Documento fictício para teste. Venda por caixa fechada; preço por m².", st["Normal"]), Spacer(1, 10), t])
    gab("teste6_gabarito.csv", g)


# 7) Preço de tabela, desconto % e preço líquido: o preço a cadastrar é o líquido.
def pdf7() -> None:
    nome = "teste7_colchoes_nuvem.pdf"
    doc = SimpleDocTemplate(os.path.join(OUT, nome), pagesize=A4, title="Teste 7 - Colchões Nuvem (fictícia)")
    rows = [["Ref", "Modelo", "Tamanho", "Preço tabela", "Desc. %", "Preço líquido"]]
    dados = [("CN-1", "Colchão Nuvem Classic", "Solteiro 88x188", 1890.0, 10), ("CN-1", "Colchão Nuvem Classic", "Casal 138x188", 2490.0, 10),
             ("CN-1", "Colchão Nuvem Classic", "Queen 158x198", 2990.0, 10), ("CN-2", "Colchão Nuvem Pocket", "Casal 138x188", 3590.0, 15),
             ("CN-2", "Colchão Nuvem Pocket", "Queen 158x198", 4190.0, 15), ("CN-2", "Colchão Nuvem Pocket", "King 193x203", 5290.0, 15)]
    g = []
    for ref, mod, tam, pt, d in dados:
        liq = round(pt * (1 - d / 100), 2)
        rows.append([ref, mod, tam, brl(pt), f"{d}%", brl(liq)])
        g.append(linha(ref, mod, tam, liq, obs=f"tabela {pt:.2f} com {d}% de desconto"))
    t = Table(rows, colWidths=[40, 140, 100, 80, 50, 85])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 1, colors.black), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                           ("ALIGN", (3, 0), (-1, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
    doc.build([Paragraph("Colchões Nuvem — Política comercial 2027", st["Title"]),
               Paragraph("Documento fictício para teste. Desconto válido para pagamento em 28 dias.", st["Normal"]), Spacer(1, 10), t])
    gab("teste7_gabarito.csv", g)


# 8) Tabela que continua na página 2 sem repetir cabeçalho; preço sem separador de milhar; nome em 2 linhas.
def pdf8() -> None:
    nome = "teste8_estantes_cedro.pdf"
    doc = SimpleDocTemplate(os.path.join(OUT, nome), pagesize=A4, title="Teste 8 - Estantes Cedro (fictícia)")
    dados = [(f"EC-{i:02d}", prod, var, p) for i, (prod, var, p) in enumerate([
        ("Estante Cedro modular", "3 nichos · Natural", 1890.0), ("Estante Cedro modular", "3 nichos · Ebano", 1990.0),
        ("Estante Cedro modular", "5 nichos · Natural", 2690.0), ("Estante Cedro modular", "5 nichos · Ebano", 2790.0),
        ("Rack Cedro para sala de estar com painel ripado", "1,80 m · Natural", 3450.0),
        ("Rack Cedro para sala de estar com painel ripado", "2,20 m · Natural", 3980.0),
        ("Nicho Cedro", "40x40 · Natural", 390.0), ("Nicho Cedro", "60x40 · Natural", 490.0)], 1)]
    estilo = TableStyle([("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("ALIGN", (3, 0), (3, -1), "RIGHT"),
                         ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), .8, colors.black)])
    def tab(parte, com_cabecalho):
        rows = [["Cód", "Produto", "Variação", "R$"]] if com_cabecalho else []
        for cod, prod, var, p in parte:
            rows.append([cod, Paragraph(prod, st["BodyText"]), var, f"{p:.2f}".replace(".", ",")])  # sem separador de milhar
        t = Table(rows, colWidths=[50, 170, 140, 70])
        t.setStyle(estilo if com_cabecalho else TableStyle([("ALIGN", (3, 0), (3, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t
    filler = [Paragraph("Texto institucional fictício. " * 25, st["BodyText"]) for _ in range(4)]
    doc.build([Paragraph("Móveis Cedro — Estantes e racks", st["Title"]), *filler, Spacer(1, 10), tab(dados[:5], True),
               PageBreak(), tab(dados[5:], False)])
    gab("teste8_gabarito.csv", [linha(cod, prod, var, p) for cod, prod, var, p in dados])


if __name__ == "__main__":
    pdf4(); pdf5(); pdf6(); pdf7(); pdf8()
    print("ok")
