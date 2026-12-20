"""Gera 3 tabelas de preço FICTÍCIAS, de fornecedores e layouts diferentes,
e o gabarito de cada uma (CSV), para testar o extrator fora do PDF de exemplo."""
import csv, io, os, random
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

OUT = os.path.dirname(os.path.abspath(__file__))
st = getSampleStyleSheet()
def brl(v): return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
def gab(nome, linhas):
    with open(os.path.join(OUT, nome), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["codigo", "produto", "variacao", "preco", "status", "observacao", "deve_revisar"])
        w.writerows(l + [""] * (7 - len(l)) if len(l) < 7 else l for l in linhas)

# 1) Tabela simples com grade de linhas: uma linha por SKU (cor e tamanho em colunas)
def pdf1():
    rows = [["Cód.", "Descrição", "Cor", "Tamanho", "Preço unit. (R$)"]]
    g = []
    itens = [("SA-1001", "Almofada Trama", [("Areia", "45x45", 189.9), ("Areia", "60x60", 239.9), ("Grafite", "45x45", 189.9), ("Grafite", "60x60", 239.9)]),
             ("SA-1002", "Manta Tricô", [("Off-white", "130x170", 349.0), ("Terracota", "130x170", 349.0)]),
             ("SA-1003", "Cortina Linho", [("Natural", "2,00x2,50", 899.0), ("Natural", "3,00x2,50", 1249.0), ("Cinza", "2,00x2,50", None)]),
             ("SA-1004", "Jogo Americano (4 un.)", [("Mostarda", "Único", 159.5), ("Verde", "Único", 159.5)])]
    for cod, desc, vs in itens:
        for cor, tam, p in vs:
            rows.append([cod, desc, cor, tam, brl(p) if p else "esgotado"])
            g.append([cod, desc, f"{cor} · {tam}", f"{p:.2f}" if p else "", "ativo" if p else "indisponível", "" if p else "esgotado", "nao"])
    doc = SimpleDocTemplate(os.path.join(OUT, "teste1_textil_serra_azul.pdf"), pagesize=A4, title="Teste 1 - Têxtil Serra Azul (fictícia)")
    t = Table(rows, colWidths=[60, 160, 80, 80, 100])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3b5a")),
                           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("ALIGN", (4, 1), (4, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 9)]))
    doc.build([Paragraph("Têxtil Serra Azul — Lista de preços jan/2027", st["Title"]),
               Paragraph("Documento fictício para teste. Valores com IPI incluso. Pedido mínimo R$ 1.500,00.", st["Normal"]), Spacer(1, 12), t])
    gab("teste1_gabarito.csv", g)

# 2) Matriz paisagem: acabamentos nas colunas, com um erro de digitação proposital
def pdf2():
    acab = ["Latão escovado", "Preto fosco", "Branco"]
    rows = [["Ref.", "Luminária", "Medidas"] + acab]
    dados = [("LF-10", "Pendente Cúpula P", "Ø30 x 25", [420.0, 380.0, 380.0]),
             ("LF-11", "Pendente Cúpula G", "Ø45 x 32", [610.0, 560.0, 56.0]),   # 56,00: erro proposital (deveria 560,00)
             ("LF-20", "Arandela Disco", "Ø20 x 8", [295.0, 260.0, 260.0]),
             ("LF-30", "Abajur Cone", "Ø25 x 50", [None, 340.0, 340.0]),
             ("LF-40", "Coluna Haste", "Ø28 x 160", [1180.0, 990.0, 990.0])]
    g = []
    for ref, nome, med, ps in dados:
        rows.append([ref, nome, med] + [brl(p) if p else "—" for p in ps])
        for a, p in zip(acab, ps):
            g.append([ref, nome, a, f"{p:.2f}" if p else "", "ativo" if p else "indisponível", "" if p else "—", "nao"])
    doc = SimpleDocTemplate(os.path.join(OUT, "teste2_luminarias_farol.pdf"), pagesize=landscape(A4), title="Teste 2 - Luminárias Farol (fictícia)")
    t = Table(rows, colWidths=[50, 150, 80, 110, 110, 110])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 1, colors.black), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                           ("ALIGN", (3, 0), (-1, -1), "RIGHT"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f2f2")])]))
    doc.build([Paragraph("LUMINÁRIAS FAROL · Tabela 2027/1", st["Title"]),
               Paragraph("Documento fictício para teste. Preços em reais, sem IPI. Lâmpadas não inclusas.", st["Normal"]), Spacer(1, 10), t])
    # hipótese 2: valor suspeito fica como impresso e a linha deve ser sinalizada
    g[5][5], g[5][6] = "provável 560,00 (fora do padrão da linha)", "sim"
    gab("teste2_gabarito.csv", g)

# 3) Página escaneada (imagem levemente torta e com ruído): tapetes por medida
def pdf3():
    from PIL import Image, ImageFilter
    import pypdfium2 as pdfium
    rows = [["Modelo", "Medida (m)", "Preço (R$)"]]
    dados = [("Tapete Duna", "1,60 x 2,30", 1290.0), ("Tapete Duna", "2,00 x 2,50", 1790.0), ("Tapete Duna", "2,50 x 3,00", 2590.0),
             ("Tapete Mar", "1,60 x 2,30", 980.0), ("Tapete Mar", "2,00 x 3,00", 1540.0), ("Passadeira Rio", "0,70 x 2,50", 640.0)]
    g = []
    for i, (m, med, p) in enumerate(dados, 1):
        rows.append([m, med, brl(p)])
        g.append([f"TV-{i:02d}", m, med, f"{p:.2f}", "ativo", "página escaneada", "sim"])
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4)
    t = Table(rows, colWidths=[180, 120, 110])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), .5, colors.black), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("ALIGN", (2, 1), (2, -1), "RIGHT")]))
    doc.build([Paragraph("Tapetes Vale do Sol — preços de lojista", st["Title"]), Paragraph("Documento fictício para teste. Escaneado.", st["Normal"]), Spacer(1, 10), t])
    img = pdfium.PdfDocument(buf.getvalue())[0].render(scale=150 / 72).to_pil().convert("L")
    random.seed(1)
    img = img.rotate(0.8, expand=False, fillcolor=255).filter(ImageFilter.GaussianBlur(0.6))
    px = img.load()
    for _ in range(4000):
        x, y = random.randrange(img.width), random.randrange(img.height); px[x, y] = random.randint(120, 200)
    img.save(os.path.join(OUT, "teste3_tapetes_vale_escaneado.pdf"), "PDF", resolution=150)
    for r in g: r[0] = ""  # o PDF não tem código: o gabarito também não
    gab("teste3_gabarito.csv", g)

if __name__ == "__main__":
    pdf1(); pdf2(); pdf3(); print("ok")
