"""Compara a planilha extraída com o gabarito (método Omni: acerto = 1 − campos divergentes / total).

Uso: python avaliar.py gabarito.csv extraida.xlsx [--detalhe]

Mede:
- acerto por campo (produto, variação, preço) nas linhas do gabarito;
- linhas faltando e linhas a mais;
- cobertura de alertas: das linhas que o gabarito manda revisar, quantas o extrator sinalizou;
- STP: % de linhas extraídas que saíram sem revisão.
"""
from __future__ import annotations

import argparse
import csv
import re
import unicodedata
from dataclasses import dataclass

import openpyxl

CAMPOS_AVALIADOS = ("produto", "variacao", "preco")


def norm(s: object) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def preco(v: object) -> float | None:
    if v in (None, ""):
        return None
    return round(float(v), 2)


@dataclass
class Resultado:
    linhas_gabarito: int
    campos_total: int
    campos_errados: int
    faltando: int
    a_mais: int
    revisar_gabarito: int
    revisar_pegos: int
    stp: float

    @property
    def acerto(self) -> float:
        return 1 - self.campos_errados / self.campos_total if self.campos_total else 0.0

    @property
    def cobertura_alertas(self) -> float:
        return self.revisar_pegos / self.revisar_gabarito if self.revisar_gabarito else 1.0


def ler_gabarito(caminho: str) -> list[dict[str, str]]:
    with open(caminho, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ler_extraida(caminho: str) -> list[dict[str, object]]:
    ws = openpyxl.load_workbook(caminho, read_only=True)["Preços"]
    linhas = ws.iter_rows(values_only=True)
    cab = [str(c) for c in next(linhas)]
    mapa = {"Código": "codigo", "Produto": "produto", "Variação": "variacao", "Preço (R$)": "preco", "Revisar?": "revisar"}
    out = []
    for row in linhas:
        r = dict(zip(cab, row))
        out.append({novo: r.get(velho) for velho, novo in mapa.items()})
    return out


def _parear(g: dict[str, str], candidatos: list[dict[str, object]]) -> dict[str, object] | None:
    if g["codigo"]:
        candidatos = [e for e in candidatos if norm(e["codigo"]) == norm(g["codigo"])]
    else:
        candidatos = [e for e in candidatos if norm(e["produto"]) == norm(g["produto"])] or candidatos
    if not candidatos:
        return None
    exato = [e for e in candidatos if norm(e["variacao"]) == norm(g["variacao"])]
    if exato:
        return exato[0]
    alvo = set(re.findall(r"\w+", str(g["variacao"]).lower()))
    return max(candidatos, key=lambda e: len(alvo & set(re.findall(r"\w+", str(e["variacao"] or "").lower()))))


def avaliar(gabarito: list[dict[str, str]], extraida: list[dict[str, object]], detalhe: bool = False) -> Resultado:
    livres = list(extraida)
    errados = faltando = pegos = 0
    for g in gabarito:
        e = _parear(g, livres)
        if e is None:
            faltando += 1
            errados += len(CAMPOS_AVALIADOS)
            if detalhe:
                print(f"  FALTA   {g['codigo']} {g['produto']} | {g['variacao']}")
            continue
        livres.remove(e)
        difs = []
        if norm(e["produto"]) != norm(g["produto"]):
            difs.append(f"produto '{e['produto']}' ≠ '{g['produto']}'")
        if norm(e["variacao"]) != norm(g["variacao"]):
            difs.append(f"variação '{e['variacao']}' ≠ '{g['variacao']}'")
        if preco(e["preco"]) != preco(g["preco"]):
            difs.append(f"preço {e['preco']} ≠ {g['preco']}")
        errados += len(difs)
        sinalizou = str(e["revisar"]).lower().startswith("s")
        if g["deve_revisar"] == "sim":
            pegos += sinalizou
            if detalhe and not sinalizou:
                difs.append("NÃO sinalizou para revisão")
        if detalhe and difs:
            print(f"  ERRO    {g['codigo']} {g['variacao']}: " + "; ".join(difs))
    if detalhe:
        for e in livres:
            print(f"  A MAIS  {e['codigo']} {e['produto']} | {e['variacao']} | {e['preco']}")
    sem_revisao = sum(not str(e["revisar"]).lower().startswith("s") for e in extraida)
    return Resultado(
        linhas_gabarito=len(gabarito),
        campos_total=len(gabarito) * len(CAMPOS_AVALIADOS),
        campos_errados=errados,
        faltando=faltando,
        a_mais=len(livres),
        revisar_gabarito=sum(g["deve_revisar"] == "sim" for g in gabarito),
        revisar_pegos=pegos,
        stp=sem_revisao / len(extraida) if extraida else 0.0,
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("gabarito")
    ap.add_argument("extraida")
    ap.add_argument("--detalhe", action="store_true")
    a = ap.parse_args()
    r = avaliar(ler_gabarito(a.gabarito), ler_extraida(a.extraida), a.detalhe)
    print(f"acerto={r.acerto:.1%} faltando={r.faltando} a_mais={r.a_mais} "
          f"alertas={r.revisar_pegos}/{r.revisar_gabarito} stp={r.stp:.0%}")


if __name__ == "__main__":
    main()
