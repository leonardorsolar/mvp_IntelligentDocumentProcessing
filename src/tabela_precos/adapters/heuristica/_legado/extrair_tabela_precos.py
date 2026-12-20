#!/usr/bin/env python3
"""
Protótipo: lê uma tabela de preços de fornecedor em PDF e gera uma planilha
com produto, variação e preço, já marcando o que precisa de conferência humana.

Pipeline (cada etapa é uma função):
  1. classificar_paginas   -> página com texto nativo ou página escaneada (imagem)
  2. extrair_*             -> parser por layout (grade de tecidos, lista com pontilhado)
                              e, para imagem, LLM com visão (se houver chave) ou OCR local
  3. normalizar            -> número brasileiro -> decimal, "sob consulta", "—"
  4. aplicar_correcoes     -> errata do próprio PDF sobrescreve o valor impresso
  5. validar               -> regras de negócio que pegam erros que a confiança não pega
  6. exportar_planilha     -> abas Preços, Revisão, Condições e Log

Uso:
  pip install pdfplumber openpyxl rapidocr-onnxruntime pypdfium2   (anthropic é opcional)
  python extrair_tabela_precos.py tabela.pdf saida.xlsx
  ANTHROPIC_API_KEY=... python extrair_tabela_precos.py tabela.pdf saida.xlsx   # usa Claude nas páginas escaneadas
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime

import pdfplumber
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# --------------------------------------------------------------------------- modelo

CODIGO_RE = re.compile(r"^[A-Z]{3}-\d{2,3}$")
PRECO_RE = re.compile(r"\d{1,3}(?:[.\s]\d{3})*(?:[.,]\d{2})?")
DATA_RE = re.compile(r"\d{2}/\d{2}/\d{4}")


@dataclass
class Item:
    codigo: str
    produto: str
    variacao: str               # configuração / tamanho
    acabamento: str             # grade de tecido, madeira, pedra...
    preco: float | None
    medidas: str = ""
    descricao: str = ""
    categoria: str = ""
    preco_impresso: str = ""    # texto exatamente como estava no PDF
    status: str = "ativo"       # ativo | corrigido | promoção | sob consulta | indisponível | sai de linha
    preco_apos_promocao: float | None = None
    valido_ate: str = ""
    pagina: int = 0
    metodo: str = "texto do PDF"
    confianca: str = "alta"     # alta | média | baixa
    alertas: list[str] = field(default_factory=list)

    @property
    def precisa_revisao(self) -> bool:
        return bool(self.alertas) or self.confianca != "alta"


@dataclass
class Documento:
    fornecedor: str = ""
    numero_tabela: str = ""
    vigencia: str = ""
    substitui: str = ""
    condicoes: list[str] = field(default_factory=list)
    grades: dict[str, str] = field(default_factory=dict)
    correcoes: list[str] = field(default_factory=list)
    itens: list[Item] = field(default_factory=list)
    log: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- utilidades

def parse_preco(texto: str) -> tuple[float | None, list[str]]:
    """'12.950,00' -> 12950.0. Devolve também alertas de formato."""
    t = texto.strip().replace("R$", "").strip().rstrip(".;")
    if not t:
        return None, []
    alertas = []
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", t):          # "2.350" sem centavos
        alertas.append(f"Preço sem centavos no PDF ('{texto.strip()}'): conferir se é R$ {t},00")
        return float(t.replace(".", "")), alertas
    m = re.fullmatch(r"(\d{1,3}(?:[.\s]\d{3})*)[.,](\d{2})", t)
    if m:                                                  # tolera OCR que troca ',' por '.'
        return float(re.sub(r"[.\s]", "", m.group(1)) + "." + m.group(2)), alertas
    if re.fullmatch(r"\d+", t):
        return float(t), alertas
    return None, [f"Preço ilegível: '{texto}'"]


def status_sem_preco(texto: str) -> str | None:
    t = texto.strip().lower()
    if "consulta" in t:
        return "sob consulta"
    if t in {"—", "-", "–", "n/d", "x"}:
        return "indisponível"
    return None


def agrupar_linhas(words, tol=3):
    """Agrupa palavras na mesma linha comparando com a média da linha
    (tolera páginas escaneadas levemente tortas)."""
    linhas: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if linhas and abs(sum(p["top"] for p in linhas[-1]) / len(linhas[-1]) - w["top"]) <= tol:
            linhas[-1].append(w)
        else:
            linhas.append([w])
    return [sorted(l, key=lambda w: w["x0"]) for l in linhas]


# --------------------------------------------------------------------------- 1. classificar

def classificar_paginas(pdf) -> list[str]:
    tipos = []
    for pg in pdf.pages:
        texto = (pg.extract_text() or "").strip()
        if len(texto) < 30 and pg.images:
            tipos.append("imagem")
        elif re.search(r"Grade\s*1", texto) and re.search(r"Código", texto):
            tipos.append("matriz")
        elif re.search(r"\.{5,}\s*(R\$|sob consulta)", texto):
            tipos.append("lista")
        else:
            tipos.append("capa")
    return tipos


# --------------------------------------------------------------------------- 2a. capa

def extrair_capa(pg, doc: Documento):
    texto = pg.extract_text() or ""
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]
    doc.fornecedor = linhas[0].split("  ")[0] if linhas else ""
    if m := re.search(r"TABELA DE PREÇOS Nº\s*(\d+)", texto, re.I):
        doc.numero_tabela = m.group(1)
    if m := re.search(r"Vigência a partir de\s*(" + DATA_RE.pattern + ")", texto, re.I):
        doc.vigencia = m.group(1)
    if m := re.search(r"Substitui a tabela nº\s*(\d+)", texto, re.I):
        doc.substitui = m.group(1)
    for l in linhas:
        if m := re.match(r"^\d+\.\s+(.*)", l):
            doc.condicoes.append(m.group(1))
        if m := re.match(r"^(Grade \d|Couro)\s+(.+)$", l):
            doc.grades[m.group(1)] = m.group(2)
    fornecedor = re.match(r"^(.*?)\s{2,}|^(.*)$", linhas[0])
    doc.fornecedor = (fornecedor.group(1) or fornecedor.group(2)).strip() if fornecedor else ""


# --------------------------------------------------------------------------- 2b. matriz de grades

def extrair_matriz(pg, n_pagina: int, doc: Documento, categoria: str):
    words = pg.extract_words()
    linhas = agrupar_linhas(words)
    cab = next(l for l in linhas if any(w["text"] == "Código" for w in l))
    # colunas de preço: "Grade N" (duas palavras) ou "Couro"; preço é alinhado à direita
    colunas = []
    i = 0
    while i < len(cab):
        w = cab[i]
        if w["text"] == "Grade" and i + 1 < len(cab):
            colunas.append((f"Grade {cab[i+1]['text']}", cab[i + 1]["x1"]))
            i += 2
            continue
        if w["text"] == "Couro":
            colunas.append(("Couro", w["x1"]))
        i += 1
    x = {w["text"]: w["x0"] for w in cab}
    x_prod, x_conf, x_med = x["Produto"], x["Configuração"], x["Medidas"]
    x_precos = min(c[1] for c in colunas) - 45

    # produto continua da página anterior ("Estofados (continuação)")
    anterior = next((i for i in reversed(doc.itens) if i.categoria == categoria), None)
    produto_atual = anterior.produto if anterior else ""
    desc_atual = anterior.descricao if anterior else ""
    ultimo_item_codigo = None
    for l in linhas:
        if l[0]["top"] <= cab[0]["top"] + 2:
            continue
        cod = l[0]["text"] if CODIGO_RE.match(l[0]["text"]) else None
        if not cod:
            # linha de descrição logo abaixo do produto
            txt = " ".join(w["text"] for w in l if x_prod - 2 <= w["x0"] < x_conf)
            if ultimo_item_codigo and txt and l[0]["x0"] >= x_prod - 2 and not txt.startswith("continua"):
                desc_atual = txt
                for it in doc.itens:
                    if it.codigo == ultimo_item_codigo:
                        it.descricao = desc_atual
            continue
        prod = " ".join(w["text"] for w in l if x_prod - 2 <= w["x0"] < x_conf - 2)
        if prod:
            produto_atual, desc_atual = prod, ""
        conf = " ".join(w["text"] for w in l if x_conf - 2 <= w["x0"] < x_med - 2)
        med = " ".join(w["text"] for w in l if x_med - 2 <= w["x0"] < x_precos)
        celulas: dict[str, list[str]] = {c[0]: [] for c in colunas}
        for w in l:
            if w["x0"] < x_precos:
                continue
            alvo = min(colunas, key=lambda c: abs(c[1] - w["x1"]))
            celulas[alvo[0]].append(w["text"])
        for nome, _ in colunas:
            bruto = " ".join(celulas[nome]).strip()
            st = status_sem_preco(bruto) if bruto else "indisponível"
            preco, alertas = (None, []) if st else parse_preco(bruto)
            doc.itens.append(Item(
                codigo=cod, produto=produto_atual, variacao=conf, acabamento=nome,
                preco=preco, medidas=med, descricao=desc_atual, categoria=categoria,
                preco_impresso=bruto or "(vazio)", status=st or "ativo",
                pagina=n_pagina, alertas=alertas,
            ))
        ultimo_item_codigo = cod
    doc.log.append(f"Página {n_pagina}: matriz de grades, {len(colunas)} colunas de preço")


# --------------------------------------------------------------------------- 2c. lista com pontilhado

LINHA_PRECO_RE = re.compile(r"^(?P<var>.+?)\s*\.{3,}\s*(?P<precos>(?:R\$\s*[\d.,]+\s*)+|sob consulta)\s*$")
LINHA_COD_RE = re.compile(r"^(?P<cod>[A-Z]{3}-\d{2,3})\s*·\s*(?P<resto>.+)$")


def extrair_lista(pg, n_pagina: int, doc: Documento, categoria: str):
    # recorta a errata (caixa no rodapé) para tratá-la separadamente
    corte = pg.height - 40
    for w in pg.extract_words():
        if w["text"].startswith("Correções"):
            corte = w["top"] - 5
            errata = pg.crop((0, corte, pg.width, pg.height - 40)).extract_text() or ""
            for l in errata.splitlines()[1:]:
                l = re.sub(r"^\(cid:\d+\)\s*|^[•·]\s*", "", l).strip()
                if l:
                    doc.correcoes.append(l)
    metade = pg.width / 2
    for x0, x1 in ((0, metade), (metade, pg.width)):
        texto = pg.crop((x0, 70, x1, corte)).extract_text() or ""
        linhas = [l.strip() for l in texto.splitlines() if l.strip()]
        produto, descricao, cod, medidas = "", "", "", ""
        esperando_nome = True
        nota_promo = ""
        for l in linhas:
            if m := re.match(r"^\*\s*Promoção válida para pedidos até\s*(" + DATA_RE.pattern + ")", l):
                nota_promo = m.group(1)
                for it in doc.itens:
                    if it.status == "promoção" and not it.valido_ate and it.pagina == n_pagina:
                        it.valido_ate = nota_promo
                continue
            if l.startswith(("Mesas,", "Preços em")):
                continue
            if m := LINHA_COD_RE.match(l):
                cod, medidas = m.group("cod"), m.group("resto")
                esperando_nome = True
                continue
            if m := LINHA_PRECO_RE.match(l):
                var = m.group("var").strip()
                bruto = m.group("precos").strip()
                promo = var.endswith("*")
                var = var.rstrip("*").strip()
                st = status_sem_preco(bruto)
                valores = re.findall(r"R\$\s*([\d.,]+)", bruto)
                item = Item(codigo=cod, produto=produto, variacao=medidas, acabamento=var,
                            preco=None, medidas=medidas, descricao=descricao, categoria=categoria,
                            preco_impresso=bruto, status=st or "ativo", pagina=n_pagina)
                if not st:
                    if len(valores) == 2:   # "de R$ X por R$ Y"
                        de, _ = parse_preco(valores[0])
                        por, _ = parse_preco(valores[1])
                        item.preco, item.preco_apos_promocao = por, de
                        item.status = "promoção" if promo else "ativo"
                        if not promo:
                            item.alertas.append("Dois preços na mesma linha sem marcação de promoção")
                    else:
                        item.preco, item.alertas = parse_preco(valores[0])
                doc.itens.append(item)
                esperando_nome = True
                continue
            # texto livre: nome de produto ou descrição
            if esperando_nome and not cod_pendente(l):
                produto, descricao, esperando_nome = l, "", False
            else:
                descricao = (descricao + " " + l).strip()
    doc.log.append(f"Página {n_pagina}: lista com pontilhado em 2 colunas; errata com {len(doc.correcoes)} itens")


def cod_pendente(l: str) -> bool:
    return bool(LINHA_COD_RE.match(l))


# --------------------------------------------------------------------------- 2d. página escaneada

PROMPT_LLM = """Você recebe a imagem de uma página de tabela de preços de um fornecedor de móveis.
Extraia TODAS as linhas de preço. Responda só com JSON, uma lista de objetos com as chaves:
codigo, produto, variacao, acabamento, medidas, preco_impresso (texto exato da célula),
preco (número decimal ou null), status ("ativo", "sob consulta" ou "indisponível"),
confianca (0 a 1). Uma célula com "—" vira status "indisponível". Não invente valores."""


def extrair_imagem(pdf_path: str, n_pagina: int, doc: Documento, categoria: str):
    img = renderizar_pagina(pdf_path, n_pagina)
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return extrair_imagem_llm(img, n_pagina, doc, categoria)
        except Exception as e:  # cai para o OCR local
            doc.log.append(f"Página {n_pagina}: LLM falhou ({e}); usando OCR local")
    extrair_imagem_ocr(img, n_pagina, doc, categoria)


def renderizar_pagina(pdf_path: str, n_pagina: int, dpi: int = 200) -> bytes:
    import pypdfium2 as pdfium
    page = pdfium.PdfDocument(pdf_path)[n_pagina - 1]
    pil = page.render(scale=dpi / 72).to_pil()
    buf = io.BytesIO()
    pil.save(buf, format="PNG")
    return buf.getvalue()


def extrair_imagem_llm(img: bytes, n_pagina: int, doc: Documento, categoria: str):
    """Caminho de produção: modelo com visão lê a página inteira (melhor que OCR+parser
    segundo arXiv 2509.04469). Toda linha vinda daqui passa por conferência."""
    import anthropic
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=os.environ.get("MODELO_LLM", "claude-sonnet-5-5"),
        max_tokens=4000,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                         "data": base64.b64encode(img).decode()}},
            {"type": "text", "text": PROMPT_LLM},
        ]}],
    )
    texto = msg.content[0].text
    dados = json.loads(texto[texto.find("["): texto.rfind("]") + 1])
    for d in dados:
        conf = float(d.get("confianca", 0.5))
        doc.itens.append(Item(
            codigo=d.get("codigo", ""), produto=d.get("produto", ""), variacao=d.get("variacao", ""),
            acabamento=d.get("acabamento", ""), preco=d.get("preco"), medidas=d.get("medidas", ""),
            categoria=categoria, preco_impresso=d.get("preco_impresso", ""),
            status=d.get("status", "ativo"), pagina=n_pagina, metodo="LLM com visão (página escaneada)",
            confianca="alta" if conf >= 0.95 else "média" if conf >= 0.8 else "baixa",
            alertas=["Página escaneada: conferir com a imagem"],
        ))
    doc.log.append(f"Página {n_pagina}: imagem lida por LLM ({len(dados)} linhas)")


def extrair_imagem_ocr(img: bytes, n_pagina: int, doc: Documento, categoria: str):
    """Fallback sem chave de API: OCR local + reconstrução da tabela pelas coordenadas."""
    from rapidocr_onnxruntime import RapidOCR
    resultado, _ = RapidOCR()(img)
    caixas = [{"x0": b[0][0], "x1": b[1][0], "top": b[0][1], "text": t.strip(), "conf": float(c)}
              for b, t, c in (resultado or [])]
    linhas = agrupar_linhas(caixas, tol=18)
    i = 0
    n = 0
    while i < len(linhas):
        l = linhas[i]
        textos = [w["text"].replace(" ", "") for w in l]
        if "Produto" in textos:
            cab = l
            precos_cols = []
            for w in cab:
                t = w["text"].replace(" ", "")
                if re.fullmatch(r"Grade\d", t):
                    precos_cols.append((f"Grade {t[-1]}", w["x1"]))
                elif t in ("Couro", "Preço", "Preco"):
                    precos_cols.append((t.replace("Preco", "Preço"), w["x1"]))
            x_acab = next((w["x0"] for w in cab if w["text"].startswith("Acabamento")), None)
            x_med = next((w["x0"] for w in cab if w["text"].startswith("Medidas")), 0)
            j = i + 1
            produto, cod, med = "", "", ""
            while j < len(linhas) and not any(w["text"].replace(" ", "") == "Produto" for w in linhas[j]):
                lj = linhas[j]
                for w in lj:
                    t = w["text"]
                    if CODIGO_RE.match(t.replace(" ", "")):
                        cod = t.replace(" ", "")
                    elif re.search(r"\d+\s*[×xX]\s*\d+", t):
                        med = t
                    elif w["x0"] < x_med and not PRECO_RE.fullmatch(t) and len(t) > 3 and "Pagina" not in t:
                        produto = t
                precos = [w for w in lj if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})*[.,]\d{2}", w["text"].replace(" ", ""))]
                if not precos or not cod:
                    j += 1
                    continue
                conf_min = min(w["conf"] for w in lj)
                if x_acab is not None:  # tabela "Acabamento | Preço": uma linha por acabamento
                    acab = next((w["text"] for w in lj if abs(w["x0"] - x_acab) < 60), "")
                    for w in precos:
                        preco, alertas = parse_preco(w["text"])
                        doc.itens.append(_item_ocr(cod, produto, "", acab, preco, med, categoria,
                                                   w["text"], n_pagina, min(conf_min, w["conf"]), alertas))
                        n += 1
                else:                   # matriz de grades: posiciona cada preço na coluna mais próxima
                    usados = {}
                    for w in precos:
                        col = min(precos_cols, key=lambda c: abs(c[1] - w["x1"]))
                        usados[col[0]] = w
                    for nome, _ in precos_cols:
                        if nome in usados:
                            w = usados[nome]
                            preco, alertas = parse_preco(w["text"])
                            doc.itens.append(_item_ocr(cod, produto, "", nome, preco, med, categoria,
                                                       w["text"], n_pagina, w["conf"], alertas))
                        else:
                            it = _item_ocr(cod, produto, "", nome, None, med, categoria, "(vazio ou —)",
                                           n_pagina, 0.0, ["Célula sem leitura no OCR: provável '—' (indisponível), confirmar na imagem"])
                            it.status = "indisponível"
                            doc.itens.append(it)
                        n += 1
                j += 1
            i = j
            continue
        i += 1
    doc.log.append(f"Página {n_pagina}: imagem lida por OCR local ({n} linhas); toda a página vai para revisão")


def _item_ocr(cod, produto, variacao, acab, preco, med, categoria, bruto, pagina, conf, alertas):
    produto = re.sub(r"(?<=[a-zà-ú])(?=[A-ZÀ-Ú])", " ", produto)  # "PoltronaJucara" -> "Poltrona Jucara"
    return Item(codigo=cod, produto=produto, variacao=variacao or "Única", acabamento=acab, preco=preco,
                medidas=med, categoria=categoria, preco_impresso=bruto, pagina=pagina,
                metodo="OCR local (página escaneada)",
                confianca="média" if conf >= 0.85 else "baixa",
                alertas=["Página escaneada lida por OCR: conferir nome e preço com a imagem"] + alertas)


# --------------------------------------------------------------------------- 4. errata

def aplicar_correcoes(doc: Documento):
    for c in doc.correcoes:
        cod = re.search(r"\(([A-Z]{3}-\d{2,3})\)", c)
        cod = cod.group(1) if cod else None
        alvo = [it for it in doc.itens if it.codigo == cod]
        aplicada = False
        # a) novo preço para um acabamento: "(CAM-01), couro: R$ 7.940,00"
        if m := re.search(r"\),\s*(?P<acab>[^:]+):\s*R\$\s*(?P<p>[\d.,]+)", c):
            acab = m.group("acab").strip().lower()
            for it in alvo:
                if it.acabamento.lower() == acab:
                    novo, _ = parse_preco(m.group("p"))
                    it.alertas.append(f"Errata do fornecedor: impresso {it.preco_impresso}, corrigido para {m.group('p')}")
                    it.preco, it.status = novo, "corrigido"
                    aplicada = True
        # b) saída de linha: "... em Travertino (QUA-45) sai de linha em 31/03/2027"
        if m := re.search(r"em (?P<acab>[\wÀ-ú ]+?) \([A-Z]{3}-\d+\) sai de linha em (?P<d>" + DATA_RE.pattern + ")", c):
            for it in alvo:
                if it.acabamento.lower() == m.group("acab").strip().lower():
                    it.status, it.valido_ate = "sai de linha", m.group("d")
                    it.alertas.append(f"Sai de linha em {m.group('d')}: pedidos aceitos até essa data")
                    aplicada = True
        # c) fim de promoção: "65 cm em Freijó (ALE-65): depois de 31/01/2027, volta a valer R$ 1.650,00"
        if m := re.search(r"em (?P<acab>[\wÀ-ú ]+?) \([A-Z]{3}-\d+\): depois de (?P<d>" + DATA_RE.pattern + r"), volta a valer R\$\s*(?P<p>[\d.,]+)", c):
            for it in alvo:
                if it.acabamento.lower() == m.group("acab").strip().lower():
                    it.preco_apos_promocao, _ = parse_preco(m.group("p"))
                    it.valido_ate = it.valido_ate or m.group("d")
                    it.status = "promoção"
                    it.alertas.append(f"Promoção até {it.valido_ate}; depois volta a {fmt(it.preco_apos_promocao)}: confirmar vigência no cadastro")
                    aplicada = True
        doc.log.append(("Errata aplicada: " if aplicada else "ERRATA NÃO APLICADA (revisar à mão): ") + c)
        if not aplicada:
            for it in alvo:
                it.alertas.append(f"Errata não interpretada automaticamente: {c}")


# --------------------------------------------------------------------------- 5. validação

ORDEM_GRADES = ["Grade 1", "Grade 2", "Grade 3", "Grade 4", "Couro"]


def validar(doc: Documento):
    # R1: dentro do mesmo produto/variação, o preço sobe da Grade 1 até o Couro
    grupos: dict[tuple, list[Item]] = {}
    for it in doc.itens:
        if it.acabamento in ORDEM_GRADES:
            grupos.setdefault((it.codigo, it.variacao), []).append(it)
    for grupo in grupos.values():
        precos = sorted([it for it in grupo if it.preco is not None], key=lambda i: ORDEM_GRADES.index(i.acabamento))
        def crescente(seq):
            return all(a.preco < b.preco for a, b in zip(seq, seq[1:]))
        if crescente(precos):
            continue
        # quem quebra a ordem? o item cuja retirada deixa a sequência crescente
        culpados = [it for k, it in enumerate(precos) if crescente(precos[:k] + precos[k + 1:])] or precos
        if len(culpados) > 1:  # empate: fica o mais distante da mediana do grupo (escala log)
            mediana = sorted(i.preco for i in precos)[len(precos) // 2]
            culpados = [max(culpados, key=lambda i: abs(math.log(i.preco / mediana)))]
        for k, it in enumerate(precos):
            ant = precos[k - 1].preco if k > 0 else None
            prox = precos[k + 1].preco if k + 1 < len(precos) else None
            if it in culpados:
                sugestao = ""
                for fator in (10, 0.1, 100):
                    v = it.preco * fator
                    if (ant is None or v > ant) and (prox is None or v < prox):
                        sugestao = f" Provável erro de digitação: {fmt(v)}?"
                        break
                if it.status != "corrigido":
                    it.alertas.append(f"Fora da ordem das grades (anterior {fmt(ant)}, próxima {fmt(prox)}).{sugestao}")
                    it.confianca = "baixa"
        # R2: salto de Grade 4 / Couro muito diferente do padrão da tabela
    razoes = []
    for grupo in grupos.values():
        g = {it.acabamento: it.preco for it in grupo if it.preco}
        if g.get("Grade 1") and g.get("Couro"):
            razoes.append(g["Couro"] / g["Grade 1"])
    if razoes:
        razoes.sort()
        mediana = razoes[len(razoes) // 2]
        for grupo in grupos.values():
            g = {it.acabamento: it for it in grupo}
            if g.get("Grade 1") and g.get("Couro") and g["Grade 1"].preco and g["Couro"].preco:
                r = g["Couro"].preco / g["Grade 1"].preco
                if abs(r - mediana) / mediana > 0.15 and g["Couro"].status != "corrigido":
                    g["Couro"].alertas.append(f"Couro/Grade 1 = {r:.2f}, padrão da tabela ≈ {mediana:.2f}")
    # R3: preço sob consulta ou indisponível não pode ir com valor para o sistema
    for it in doc.itens:
        if it.status in ("sob consulta",) and not any("consulta" in a for a in it.alertas):
            it.alertas.append("Sem preço (sob consulta): não cadastrar valor; pedir cotação ao fornecedor")
    # R4: código duplicado com mesmo acabamento
    vistos = {}
    for it in doc.itens:
        chave = (it.codigo, it.variacao, it.acabamento)
        if chave in vistos:
            it.alertas.append("Linha duplicada")
        vistos[chave] = it
    # R5: completude
    sem_codigo = [it for it in doc.itens if not it.codigo]
    for it in sem_codigo:
        it.alertas.append("Linha sem código do fornecedor")
    doc.log.append(f"Validação: {sum(i.precisa_revisao for i in doc.itens)} de {len(doc.itens)} linhas para revisão")


def fmt(v):
    if v is None:
        return "—"
    return "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# --------------------------------------------------------------------------- 6. planilha

COLUNAS = [
    ("Código", "codigo", 10), ("Produto", "produto", 24), ("Variação", "variacao_completa", 34),
    ("Preço (R$)", "preco", 12), ("Status", "status", 13), ("Válido até", "valido_ate", 11),
    ("Preço após promoção (R$)", "preco_apos_promocao", 13), ("Configuração", "variacao", 20),
    ("Acabamento / grade", "acabamento", 18), ("Medidas (cm)", "medidas", 18), ("Categoria", "categoria", 22),
    ("Descrição", "descricao", 30), ("Preço impresso no PDF", "preco_impresso", 16), ("Página", "pagina", 7),
    ("Método de leitura", "metodo", 26), ("Confiança", "confianca", 10), ("Revisar?", "revisar", 9),
    ("Motivo da revisão", "motivos", 70),
]
AMARELO = PatternFill("solid", start_color="FFF4CC")
VERMELHO = PatternFill("solid", start_color="F9D6D5")
CINZA = PatternFill("solid", start_color="1F2937")


def linha(it: Item) -> dict:
    d = asdict(it)
    partes = [p for p in (it.variacao, it.acabamento) if p]
    d["variacao_completa"] = " · ".join(partes) if partes else it.acabamento
    d["revisar"] = "Sim" if it.precisa_revisao else "Não"
    d["motivos"] = " | ".join(it.alertas)
    return d


def escrever_aba(ws, itens):
    ws.append([c[0] for c in COLUNAS])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = CINZA
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for it in itens:
        d = linha(it)
        ws.append([d[c[1]] for c in COLUNAS])
        r = ws.max_row
        for col in (4, 7):
            ws.cell(r, col).number_format = '#,##0.00'
        if it.precisa_revisao:
            fill = VERMELHO if it.confianca == "baixa" else AMARELO
            for c in ws[r]:
                c.fill = fill
    for i, (_, _, w) in enumerate(COLUNAS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "D2"
    ws.auto_filter.ref = ws.dimensions


def exportar_planilha(doc: Documento, saida: str):
    wb = Workbook()
    ws = wb.active
    ws.title = "Preços"
    escrever_aba(ws, doc.itens)
    escrever_aba(wb.create_sheet("Revisão"), [i for i in doc.itens if i.precisa_revisao])

    wc = wb.create_sheet("Condições")
    for k, v in [("Fornecedor", doc.fornecedor), ("Tabela nº", doc.numero_tabela),
                 ("Vigência a partir de", doc.vigencia), ("Substitui a tabela nº", doc.substitui)]:
        wc.append([k, v])
    wc.append([])
    wc.append(["Condições gerais"])
    for c in doc.condicoes:
        wc.append(["", c])
    wc.append([])
    wc.append(["Grades de tecido"])
    for k, v in doc.grades.items():
        wc.append([k, v])
    wc.append([])
    wc.append(["Errata (Correções desta edição)"])
    for c in doc.correcoes:
        wc.append(["", c])
    wc.column_dimensions["A"].width = 24
    wc.column_dimensions["B"].width = 110
    for r in wc.iter_rows():
        if r[0].value in ("Condições gerais", "Grades de tecido", "Errata (Correções desta edição)"):
            r[0].font = Font(bold=True)

    wl = wb.create_sheet("Log")
    wl.append(["Processado em", datetime.now().strftime("%d/%m/%Y %H:%M")])
    total = len(doc.itens)
    rev = sum(i.precisa_revisao for i in doc.itens)
    wl.append(["Linhas extraídas", total])
    wl.append(["Linhas sem revisão (direto)", total - rev])
    wl.append(["Linhas para revisão humana", rev])
    wl.append([])
    for l in doc.log:
        wl.append(["", l])
    wl.column_dimensions["A"].width = 28
    wl.column_dimensions["B"].width = 120
    wb.save(saida)


# --------------------------------------------------------------------------- main

def processar(pdf_path: str, saida: str) -> Documento:
    doc = Documento()
    with pdfplumber.open(pdf_path) as pdf:
        tipos = classificar_paginas(pdf)
        categoria = ""
        for n, (pg, tipo) in enumerate(zip(pdf.pages, tipos), 1):
            titulo = ""
            txt = pg.extract_text() or ""
            for l in txt.splitlines()[1:4]:
                if l.strip() and not l.startswith(("Oficina", "Preços", "Tabela")):
                    titulo = l.replace("(continuação)", "").strip()
                    break
            categoria = titulo or categoria
            doc.log.append(f"Página {n}: tipo '{tipo}'")
            if tipo == "capa":
                extrair_capa(pg, doc)
            elif tipo == "matriz":
                extrair_matriz(pg, n, doc, categoria)
            elif tipo == "lista":
                extrair_lista(pg, n, doc, categoria)
            elif tipo == "imagem":
                extrair_imagem(pdf_path, n, doc, "Lançamentos")
    aplicar_correcoes(doc)
    validar(doc)
    exportar_planilha(doc, saida)
    return doc


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    d = processar(sys.argv[1], sys.argv[2])
    rev = sum(i.precisa_revisao for i in d.itens)
    print(f"{len(d.itens)} linhas extraídas, {rev} para revisão -> {sys.argv[2]}")
