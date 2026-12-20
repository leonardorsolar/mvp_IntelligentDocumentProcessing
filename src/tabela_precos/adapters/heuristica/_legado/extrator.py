#!/usr/bin/env python3
"""
Extrator GENÉRICO de tabelas de preço em PDF (qualquer fornecedor, qualquer layout).

Estratégia por página, da mais confiável para a mais geral:
  1. Template do fornecedor  -> parser dedicado, se o fornecedor já é conhecido (hoje: Oficina Modelo).
  2. LLM com visão           -> se houver ANTHROPIC_API_KEY: a página (imagem + texto) vira JSON num esquema fixo.
  3. Heurística genérica     -> sem chave: reconstrói linhas e colunas pelas coordenadas das palavras,
                                reconhece cabeçalhos por sinônimos (Preço, Cor, Medida, Grade...) e listas com pontilhado.
     Página escaneada sem chave -> OCR local + a mesma heurística, com revisão obrigatória.

Depois de extrair, TODAS as linhas passam pelas mesmas regras de validação, que não dependem do layout.

Uso:
  python extrator.py tabela.pdf saida.xlsx [--modo auto|heuristica|llm] [--anterior tabela_anterior.xlsx]
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import re
import statistics
import sys

import pdfplumber
from openpyxl import load_workbook

from . import extrair_tabela_precos as tpl  # template da Oficina Modelo + modelo de dados + planilha
_validar_base = tpl.validar
from .extrair_tabela_precos import Documento, Item, parse_preco, status_sem_preco, agrupar_linhas, fmt

# --------------------------------------------------------------------------- vocabulário

PRECO_TOKEN = re.compile(r"^(R\$\s*)?\d{1,3}(?:[.\s]\d{3})*(?:[.,]\d{2})$|^R\$\s*\d{1,3}(?:\.\d{3})+$")
CODIGO_TOKEN = re.compile(r"^[A-Z]{1,4}[-.]?\d{2,5}[A-Z]?$")
STATUS_TOKEN = re.compile(r"^(sob consulta|esgotado|indispon[ií]vel|—|–|-|n/d)$", re.I)
SIN = {
    "codigo": r"^(c[óo]d\.?|c[óo]digo|ref\.?|refer[êe]ncia|sku)$",
    "produto": r"^(produto|descri[çc][ãa]o|modelo|item|nome|lumin[áa]ria|artigo)$",
    "preco": r"(pre[çc]o|valor|r\$|unit)",
    "medida": r"(medida|dimens|tamanho \(cm\)|l\s*[x×]\s*p)",
    "variacao": r"^(cor|tamanho|medida.*|configura[çc][ãa]o|acabamento|tecido|vers[ãa]o|voltagem)$",
    "grade": r"^(grade\s*\d+|couro|tecido\s*\w+)$",
}
NOTA = re.compile(r"(corre[çc][õo]es|errata|promo[çc][ãa]o|v[áa]lid[ao]|sai de linha|substitui|vig[êe]ncia|^\*)", re.I)


def eh_preco(t: str) -> bool:
    return bool(PRECO_TOKEN.match(t.strip()))


# --------------------------------------------------------------------------- células

def celulas(linha: list[dict], gap: float) -> list[dict]:
    """Junta palavras vizinhas em células; um vão maior que `gap` separa colunas.
    Pontilhado de lista ('Freijó ....... R$ 6.850,00') também separa."""
    out: list[dict] = []
    for w in linha:
        t = w["text"].strip()
        if not t:
            continue
        if re.fullmatch(r"[.·…]{2,}", t):
            if out:
                out[-1]["fecha"] = True
            continue
        t = re.sub(r"\s*\.{3,}\s*$", "", t)
        if out and not out[-1].get("fecha") and w["x0"] - out[-1]["x1"] <= gap \
                and not (eh_preco(t) or eh_preco(out[-1]["text"])) and t != "R$":
            out[-1]["text"] += " " + t
            out[-1]["x1"] = w["x1"]
        elif out and out[-1]["text"] == "R$" and eh_preco("R$ " + t):
            out[-1]["text"] += " " + t
            out[-1]["x1"] = w["x1"]
        else:
            out.append({"text": t, "x0": w["x0"], "x1": w["x1"], "top": w["top"], "conf": w.get("conf", 1.0),
                        "bold": "bold" in str(w.get("fontname", "")).lower(), "size": w.get("size")})
    for c in out:
        c["text"] = re.sub(r"\s*\.{3,}.*$", "", c["text"]) if not eh_preco(c["text"]) else c["text"]
    return out


def papel(nome: str) -> str | None:
    n = nome.strip().lower()
    for k in ("codigo", "produto", "grade", "medida", "variacao", "preco"):
        if re.search(SIN[k], n):
            return k
    return None


# --------------------------------------------------------------------------- heurística genérica

def extrair_heuristica(words: list[dict], n_pagina: int, doc: Documento, categoria: str,
                       metodo: str, largura: float, altura: float, escala: float = 1.0):
    """escala = 1 para PDF em pontos; ~2.8 para imagem a 200 dpi."""
    # cabeçalho e rodapé corridos da página (nome do fornecedor, "Página 2 de 5") não são dados
    words = [w for w in words if altura * 0.06 < w["top"] < altura * 0.92]
    tol, gap = (3 if escala == 1 else 6.5) * escala, 7 * escala  # escaneado: tolera página torta
    linhas = [celulas(l, gap) for l in agrupar_linhas(words, tol=tol)]
    linhas = [l for l in linhas if l]
    n0 = len(doc.itens)

    # 1) cabeçalhos de tabela (linha sem preço com 2+ rótulos conhecidos); pode haver mais de uma tabela
    cabs = []
    for i, l in enumerate(linhas):
        papeis = [papel(c["text"]) if len(c["text"]) <= 30 else None for c in l]
        if len({p for p in papeis if p}) >= 2 and not any(eh_preco(c["text"]) for c in l):
            if any(any(eh_preco(c["text"]) or STATUS_TOKEN.match(c["text"]) for c in m) for m in linhas[i + 1:i + 4]):
                cabs.append(i)
    cab_idx = cabs[0] if cabs else None
    if cabs:
        for j, i in enumerate(cabs):
            fim = cabs[j + 1] if j + 1 < len(cabs) else len(linhas)
            _tabela(linhas[:fim], i, n_pagina, doc, categoria, metodo, continua=(j == 0))
    else:
        for parte in _dividir_colunas(linhas, largura):
            _lista(parte, n_pagina, doc, categoria, metodo)
    # 2) notas do fornecedor (errata, promoção, validade): nunca aplicadas às cegas
    em_errata = False
    for l in linhas:
        txt = re.sub(r"^\(cid:\d+\)\s*|^[•·]\s*", "", " ".join(c["text"] for c in l))
        if re.match(r"^(corre[çc][õo]es|errata|observa[çc][õo]es|notas)\b", txt, re.I) and not re.search(r"p[áa]gina\s*\d", txt, re.I):
            em_errata = True               # tudo abaixo do título "Correções/Errata" é nota
            continue
        if em_errata and len(txt) > 15:
            if txt not in doc.correcoes:
                doc.correcoes.append(txt)
            continue
        if NOTA.search(txt) and not any(eh_preco(c["text"]) for c in l if c["x0"] > largura * 0.6) and len(txt) > 25:
            if txt not in doc.correcoes:
                doc.correcoes.append(txt)
    doc.log.append(f"Página {n_pagina}: heurística genérica ({'tabela com cabeçalho' if cab_idx is not None else 'lista'}), "
                   f"{len(doc.itens) - n0} linhas")


def _tabela(linhas, cab_idx, n_pagina, doc, categoria, metodo, continua=True):
    cab = linhas[cab_idx]
    cols = [{"nome": re.sub(r"(?<=[A-Za-z])(?=\d)", " ", c["text"]), "x0": c["x0"], "x1": c["x1"], "papel": papel(c["text"])} for c in cab]
    dados = linhas[cab_idx + 1:]

    def coluna(c):  # célula -> coluna do cabeçalho (sobreposição; senão, borda mais próxima)
        sobre = [k for k in cols if min(c["x1"], k["x1"]) - max(c["x0"], k["x0"]) > 0]
        if sobre:
            return max(sobre, key=lambda k: min(c["x1"], k["x1"]) - max(c["x0"], k["x0"]))
        return min(cols, key=lambda k: min(abs(c["x1"] - k["x1"]), abs(c["x0"] - k["x0"])))

    # colunas de preço = as que recebem preços nos dados
    conta = {id(k): 0 for k in cols}
    for l in dados:
        for c in l:
            if eh_preco(c["text"]) or STATUS_TOKEN.match(c["text"]):
                conta[id(coluna(c))] += 1
    cols_preco = [k for k in cols if (conta[id(k)] >= 1 and k["papel"] in ("preco", "grade", None))
                  or (k["papel"] == "grade" and any(c["papel"] == "grade" and conta[id(c)] for c in cols))]
    matriz = len(cols_preco) > 1
    # tabela que continua da página anterior herda o último produto
    ult = doc.itens[-1] if (continua and doc.itens and doc.itens[-1].pagina == n_pagina - 1) else None
    produto, codigo, desc = (ult.produto, ult.codigo, ult.descricao) if ult else ("", "", "")
    for l in dados:
        if not l:
            continue
        por_col: dict[int, list[dict]] = {}
        for c in l:
            por_col.setdefault(id(coluna(c)), []).append(c)
        tem_preco = any(eh_preco(c["text"]) or STATUS_TOKEN.match(c["text"])
                        for k in cols_preco for c in por_col.get(id(k), []))
        txt = lambda k: " ".join(c["text"] for c in por_col.get(id(k), [])
                                 if not (k["papel"] in ("produto", None) and CODIGO_TOKEN.match(c["text"])))
        if not tem_preco:
            # linha só de texto sob a coluna de produto = descrição do item anterior
            if doc.itens and len(doc.itens) and any(k["papel"] == "produto" for k in cols):
                doc.itens[-1].descricao = (doc.itens[-1].descricao + " " + " ".join(c["text"] for c in l)).strip()
            continue
        for k in cols:
            if k["papel"] == "codigo" and txt(k):
                codigo = txt(k)
            if k["papel"] == "produto" and txt(k):
                produto, desc = txt(k), ""
        if not any(k["papel"] == "codigo" for k in cols):
            cod = next((c["text"] for c in l if CODIGO_TOKEN.match(c["text"])), None)
            if cod:
                codigo = cod
        if not any(k["papel"] == "produto" for k in cols):  # 1ª coluna de texto vira produto
            k0 = next((k for k in cols if k not in cols_preco and k["papel"] != "codigo"), None)
            if k0 is not None and txt(k0):
                produto = txt(k0)
        var_cols = [k for k in cols if k not in cols_preco and k["papel"] not in ("codigo", "produto")
                    and not (matriz and k["papel"] == "medida")]
        if not any(k["papel"] == "produto" for k in cols):
            var_cols = var_cols[1:] if var_cols and txt(var_cols[0]) == produto else var_cols
        variacao = " · ".join(txt(k) for k in var_cols if txt(k))
        medidas = " ".join(txt(k) for k in cols if k["papel"] == "medida")
        conf_linha = min(c["conf"] for c in l)
        for k in cols_preco:
            bruto = txt(k)
            st = status_sem_preco(bruto) if bruto else "indisponível"
            if bruto and STATUS_TOKEN.match(bruto) and not st:
                st = "indisponível"
            preco, alertas = (None, []) if st else parse_preco(bruto)
            if not bruto:
                alertas = ["Célula vazia: confirmar se o item não existe nesse acabamento"]
            doc.itens.append(Item(
                codigo=codigo, produto=produto, variacao=variacao, acabamento=k["nome"] if matriz else "",
                preco=preco, medidas=medidas, descricao=desc, categoria=categoria,
                preco_impresso=bruto or "(vazio)", status=st or "ativo", pagina=n_pagina, metodo=metodo,
                confianca="alta" if conf_linha >= 0.95 else "média" if conf_linha >= 0.85 else "baixa",
                alertas=alertas))


def _dividir_colunas(linhas, largura):
    """Layout em duas colunas (catálogo): procura um corredor vazio no meio da página."""
    if not linhas:
        return [linhas]
    ocup = [0] * 100
    for l in linhas:
        for c in l:
            for b in range(int(c["x0"] / largura * 100), min(99, int(c["x1"] / largura * 100)) + 1):
                ocup[b] += 1
    meio = [b for b in range(35, 66) if ocup[b] <= len(linhas) * 0.25]
    if not meio:
        return [linhas]
    corte = largura * (meio[len(meio) // 2] / 100)
    cruza = lambda l: any(c["x0"] < corte < c["x1"] for c in l)  # título, rodapé, caixa de errata
    corpo = [l for l in linhas if not cruza(l)]
    esq = [[c for c in l if c["x1"] <= corte] for l in corpo]
    dir_ = [[c for c in l if c["x0"] >= corte] for l in corpo]
    return [[l for l in esq if l], [l for l in dir_ if l]]


def _lista(linhas, n_pagina, doc, categoria, metodo):
    """Catálogo em lista: 'Título do produto' / 'COD · medidas' / 'Variação ..... R$ preço'.
    Com texto do PDF, usa a tipografia: negrito = nome do produto; fonte bem maior = título de seção."""
    produto, codigo, medidas, esperando = "", "", "", True
    tamanhos = sorted(c["size"] for l in linhas for c in l if c.get("size"))
    corpo = tamanhos[len(tamanhos) // 2] if tamanhos else None
    for l in linhas:
        textos = [c["text"] for c in l]
        precos = [c for c in l if eh_preco(c["text"]) or STATUS_TOKEN.match(c["text"])]
        if precos:
            rotulo = " ".join(c["text"] for c in l if c not in precos).strip()
            promo = rotulo.endswith("*")
            rotulo = rotulo.rstrip("* ").strip()
            vals = [parse_preco(c["text"])[0] for c in precos if eh_preco(c["text"])]
            st = None if vals else (status_sem_preco(precos[0]["text"]) or "indisponível")
            it = Item(codigo=codigo, produto=produto, variacao=medidas, acabamento=rotulo, preco=None,
                      medidas=medidas, categoria=categoria, preco_impresso=" ".join(c["text"] for c in precos),
                      status=st or "ativo", pagina=n_pagina, metodo=metodo)
            if vals:
                it.preco = vals[-1]
                _, it.alertas = parse_preco(precos[-1]["text"])
                if len(vals) > 1:
                    it.preco_apos_promocao = vals[0]
                    it.status = "promoção" if promo else "ativo"
                    it.alertas.append(f"Dois preços na linha ({' / '.join(fmt(v) for v in vals)}): confirmar qual vale e até quando")
            doc.itens.append(it)
            esperando = True
            continue
        m = re.match(r"^([A-Z]{1,4}[-.]?\d{2,5}[A-Z]?)\s*[·\-–:]\s*(.+)$", " ".join(textos))
        if m:
            codigo, medidas, esperando = m.group(1), m.group(2), True
            continue
        linha = " ".join(textos)
        if NOTA.search(linha) or linha.startswith(("Preços", "Documento")):
            continue
        if corpo:  # há tipografia
            tam = max(c["size"] or 0 for c in l)
            if tam > corpo * 1.4:
                continue                       # título de seção
            if all(c["bold"] for c in l):
                produto = linha                # nome do produto em negrito
            continue                           # texto normal = descrição
        if esperando:
            produto, esperando = linha, False


# --------------------------------------------------------------------------- LLM com visão (qualquer layout)

ESQUEMA = """Responda SOMENTE com JSON: {"itens": [...], "notas": [...]}.
Cada item: {"codigo": str|null, "produto": str, "variacao": str (cor, tamanho, configuração, medida...),
"acabamento": str|null (coluna de preço quando houver várias, ex. "Grade 2", "Couro"),
"preco_impresso": str (texto exato), "preco": number|null, "status": "ativo"|"sob consulta"|"indisponível",
"confianca": number 0-1}.
"notas": textos de errata, promoção, validade ou condição que alterem preços, copiados literalmente.
Uma linha por combinação produto x variação x acabamento. Não calcule nem corrija valores: copie o que está impresso."""


def extrair_llm(img_png: bytes, texto_pagina: str, n_pagina: int, doc: Documento, categoria: str):
    import anthropic
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=os.environ.get("MODELO_LLM", "claude-sonnet-5-5"), max_tokens=8000,
        system="Você extrai tabelas de preço de fornecedores de móveis e decoração para um sistema de cadastro.",
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(img_png).decode()}},
            {"type": "text", "text": f"Texto extraído da mesma página (pode estar vazio se for escaneada):\n{texto_pagina[:6000]}\n\n{ESQUEMA}"},
        ]}])
    t = msg.content[0].text
    dados = json.loads(t[t.find("{"): t.rfind("}") + 1])
    escaneada = not texto_pagina.strip()
    for d in dados.get("itens", []):
        c = float(d.get("confianca") or 0.5)
        it = Item(codigo=d.get("codigo") or "", produto=d.get("produto") or "", variacao=d.get("variacao") or "",
                  acabamento=d.get("acabamento") or "", preco=d.get("preco"), categoria=categoria,
                  preco_impresso=d.get("preco_impresso") or "", status=d.get("status") or "ativo", pagina=n_pagina,
                  metodo="LLM com visão" + (" (página escaneada)" if escaneada else ""),
                  confianca="alta" if c >= 0.95 and not escaneada else "média" if c >= 0.8 else "baixa")
        if it.preco_impresso and it.preco is not None:  # confere o número com o texto impresso
            p, alertas = parse_preco(it.preco_impresso)
            it.alertas += alertas
            if p is not None and abs(p - float(it.preco)) > 0.005:
                it.alertas.append(f"IA leu {fmt(float(it.preco))}, mas o texto impresso é '{it.preco_impresso}'")
        doc.itens.append(it)
    doc.correcoes += dados.get("notas", [])
    doc.log.append(f"Página {n_pagina}: LLM com visão, {len(dados.get('itens', []))} linhas")


# --------------------------------------------------------------------------- validação genérica

def validar_generico(doc: Documento, anterior: dict | None):
    _validar_base(doc)  # ordem de grades, sob consulta, duplicados, sem código...
    # V1: preço muito fora do padrão do mesmo produto (pega 56,00 entre 560 e 610; 1.389 entre 12.950 e 15.210)
    grupos: dict[str, list[Item]] = {}
    for it in doc.itens:
        if it.preco:
            grupos.setdefault(it.codigo or it.produto, []).append(it)
    for g in grupos.values():
        if len(g) < 3:
            continue
        med = statistics.median(i.preco for i in g)
        for it in g:
            r = it.preco / med
            if (r < 0.3 or r > 3.3) and not any("ordem das grades" in a for a in it.alertas):
                sug = next((it.preco * f for f in (10, 0.1, 100) if 0.5 < it.preco * f / med < 2), None)
                it.alertas.append(f"Preço {r:.2f}x a mediana do produto ({fmt(med)})." + (f" Provável {fmt(sug)}?" if sug else ""))
                it.confianca = "baixa"
    # V2: nota do fornecedor cita o item -> revisão (a nota nunca é aplicada às cegas)
    for nota in doc.correcoes:
        citados = [it for it in doc.itens if it.codigo and re.search(rf"\b{re.escape(it.codigo)}\b", nota)]
        # se a nota nomeia o acabamento (ex.: "couro", "Travertino"), sinaliza só essas linhas
        especificos = [it for it in citados if it.acabamento and re.search(rf"\b{re.escape(it.acabamento.split(',')[0])}\b", nota, re.I)]
        for it in (especificos or citados):
            if it.status not in ("corrigido", "promoção", "sai de linha") and not any(nota[:40] in a for a in it.alertas):
                it.alertas.append(f"Nota do fornecedor cita este item: {nota}")
    # V3: comparação com a tabela anterior do mesmo fornecedor
    if anterior:
        for it in doc.itens:
            ant = anterior.get((it.codigo, it.variacao, it.acabamento))
            if it.preco and ant:
                var = it.preco / ant - 1
                if abs(var) > 0.15:
                    it.alertas.append(f"Variação de {var:+.0%} sobre a tabela anterior ({fmt(ant)})")
            elif it.preco and it.codigo and anterior and not ant:
                it.alertas.append("Item novo (não estava na tabela anterior)")
    # V4: linha sem produto ou sem preço e sem status
    for it in doc.itens:
        if not it.produto:
            it.alertas.append("Linha sem nome de produto")
        if it.preco is None and it.status == "ativo":
            it.alertas.append("Preço não lido")
    doc.log.append(f"Validação genérica: {sum(i.precisa_revisao for i in doc.itens)} de {len(doc.itens)} linhas para revisão")


def ler_anterior(caminho: str) -> dict:
    ws = load_workbook(caminho)["Preços"]
    cab = [c.value for c in ws[1]]
    i = {n: cab.index(n) for n in ("Código", "Configuração", "Acabamento / grade", "Preço (R$)")}
    return {(r[i["Código"]] or "", r[i["Configuração"]] or "", r[i["Acabamento / grade"]] or ""): r[i["Preço (R$)"]]
            for r in ws.iter_rows(min_row=2, values_only=True) if r[i["Preço (R$)"]]}


# --------------------------------------------------------------------------- orquestração

def eh_oficina_modelo(pdf) -> bool:
    return "Oficina Modelo Móveis" in (pdf.pages[0].extract_text() or "")


def processar(pdf_path: str, saida: str, modo: str = "auto", anterior: str | None = None) -> Documento:
    with pdfplumber.open(pdf_path) as pdf:
        if modo == "auto" and eh_oficina_modelo(pdf):
            doc = Documento()
            doc.log.append("Fornecedor reconhecido: Oficina Modelo Móveis -> template dedicado")
            # reaproveita o template, mas a validação final é a genérica
            tpl.validar = _sem_validacao(tpl.validar)
            d = tpl.processar(pdf_path, os.devnull if os.name != "nt" else "NUL")
            doc = d
            validar_generico(doc, ler_anterior(anterior) if anterior else None)
            tpl.exportar_planilha(doc, saida)
            return doc
        doc = Documento()
        usar_llm = modo == "llm" or (modo == "auto" and os.environ.get("ANTHROPIC_API_KEY"))
        primeira = pdf.pages[0].extract_text() or ""
        doc.fornecedor = next((l.strip() for l in primeira.splitlines() if l.strip()), "")
        categoria = ""
        for n, pg in enumerate(pdf.pages, 1):
            texto = pg.extract_text() or ""
            escaneada = len(texto.strip()) < 30 and bool(pg.images)
            doc.log.append(f"Página {n}: {'escaneada' if escaneada else 'texto'}")
            if usar_llm:
                try:
                    extrair_llm(tpl.renderizar_pagina(pdf_path, n), texto, n, doc, categoria)
                    continue
                except Exception as e:
                    doc.log.append(f"Página {n}: LLM falhou ({e}); usando heurística")
            if escaneada:
                from rapidocr_onnxruntime import RapidOCR
                img = tpl.renderizar_pagina(pdf_path, n, dpi=200)
                res, _ = RapidOCR()(img)
                words = [{"x0": b[0][0], "x1": b[1][0], "top": (b[0][1] + b[2][1]) / 2, "text": t.strip(), "conf": float(c)}
                         for b, t, c in (res or [])]  # 'top' = centro da caixa
                antes = len(doc.itens)
                extrair_heuristica(words, n, doc, categoria, "OCR local + heurística (escaneada)",
                                   pg.width * 200 / 72, pg.height * 200 / 72, escala=200 / 72)
                for it in doc.itens[antes:]:
                    it.produto = re.sub(r"(?<=[a-zà-ú])(?=[A-ZÀ-Ú])", " ", it.produto)
                    it.alertas.insert(0, "Página escaneada lida por OCR: conferir com a imagem")
                    if it.confianca == "alta":
                        it.confianca = "média"
            else:
                extrair_heuristica(pg.extract_words(extra_attrs=["fontname", "size"]), n, doc, categoria,
                                   "heurística genérica (texto do PDF)", pg.width, pg.height)
    validar_generico(doc, ler_anterior(anterior) if anterior else None)
    tpl.exportar_planilha(doc, saida)
    return doc


def _sem_validacao(f):
    def nada(doc):  # a validação roda uma vez só, no final
        return None
    nada._original = f
    return nada


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf")
    ap.add_argument("saida")
    ap.add_argument("--modo", default="auto", choices=["auto", "heuristica", "llm"])
    ap.add_argument("--anterior", help="planilha gerada da tabela anterior do mesmo fornecedor")
    a = ap.parse_args()
    d = processar(a.pdf, a.saida, a.modo, a.anterior)
    rev = sum(i.precisa_revisao for i in d.itens)
    print(f"{len(d.itens)} linhas extraídas, {rev} para revisão -> {a.saida}")
