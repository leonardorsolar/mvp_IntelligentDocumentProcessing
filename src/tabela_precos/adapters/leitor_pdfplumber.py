"""Leitor de PDF com pdfplumber (licença MIT) e renderização com pypdfium2."""

from __future__ import annotations

import io

import pdfplumber
import pypdfium2

from ..application.portas import Pagina, Palavra, TipoPagina

MIN_CARACTERES_DIGITAL = 30


class LeitorPdfplumber:
    def paginas(self, caminho: str) -> list[Pagina]:
        out: list[Pagina] = []
        with pdfplumber.open(caminho) as pdf:
            for n, pg in enumerate(pdf.pages, 1):
                palavras = tuple(
                    Palavra(
                        texto=w["text"],
                        x0=float(w["x0"]),
                        x1=float(w["x1"]),
                        topo=float(w["top"]),
                        base=float(w["bottom"]),
                        fonte=str(w.get("fontname", "")),
                        tamanho=float(w.get("size", 0.0)),
                    )
                    for w in pg.extract_words(extra_attrs=["fontname", "size"])
                )
                texto = pg.extract_text() or ""
                tipo = (
                    TipoPagina.DIGITAL
                    if len(texto.strip()) >= MIN_CARACTERES_DIGITAL
                    else TipoPagina.ESCANEADA
                )
                out.append(Pagina(n, float(pg.width), float(pg.height), tipo, palavras, texto))
        return out

    def imagem(self, caminho: str, numero: int, dpi: int = 200) -> bytes:
        doc = pypdfium2.PdfDocument(caminho)
        try:
            img = doc[numero - 1].render(scale=dpi / 72).to_pil()
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
        finally:
            doc.close()
