"""Compara linhas extraídas com o gabarito.

Medidas (plano de teste, hipóteses aprovadas em 20/12/2026):
- acerto por campo (produto, variação, preço) — método Omni;
- linhas faltando e linhas a mais (inventadas);
- cobertura de alertas: das linhas que o gabarito manda revisar, quantas foram sinalizadas;
- STP: fração de linhas extraídas que saíram sem revisão;
- erros silenciosos: linhas erradas que saíram SEM revisão (o risco de publicar erro).
"""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

CAMPOS = ("produto", "variacao", "preco")


@dataclass(frozen=True)
class Linha:
    codigo: str
    produto: str
    variacao: str
    preco: Decimal | None
    revisar: bool


@dataclass
class Avaliacao:
    linhas_gabarito: int = 0
    campos_errados: int = 0
    faltando: int = 0
    a_mais: int = 0
    revisar_gabarito: int = 0
    revisar_pegos: int = 0
    extraidas: int = 0
    sem_revisao: int = 0
    erros_silenciosos: int = 0
    erros_produto: int = 0
    erros_variacao: int = 0
    erros_preco: int = 0
    detalhes: list[str] = field(default_factory=list)

    @property
    def acerto(self) -> float:
        total = self.linhas_gabarito * len(CAMPOS)
        return 1 - self.campos_errados / total if total else 0.0

    @property
    def cobertura_alertas(self) -> float:
        return self.revisar_pegos / self.revisar_gabarito if self.revisar_gabarito else 1.0

    @property
    def stp(self) -> float:
        return self.sem_revisao / self.extraidas if self.extraidas else 0.0

    def somar(self, outra: Avaliacao) -> None:
        for nome in (
            "linhas_gabarito",
            "campos_errados",
            "faltando",
            "a_mais",
            "revisar_gabarito",
            "revisar_pegos",
            "extraidas",
            "sem_revisao",
            "erros_silenciosos",
            "erros_produto",
            "erros_variacao",
            "erros_preco",
        ):
            setattr(self, nome, getattr(self, nome) + getattr(outra, nome))


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def _decimal(v: str) -> Decimal | None:
    try:
        return Decimal(v).quantize(Decimal("0.01")) if v.strip() else None
    except InvalidOperation:
        return None


def ler_gabarito(caminho: Path) -> list[Linha]:
    with open(caminho, encoding="utf-8") as f:
        return [
            Linha(r["codigo"], r["produto"], r["variacao"], _decimal(r["preco"]), r["deve_revisar"] == "sim")
            for r in csv.DictReader(f)
        ]


def _parear(g: Linha, livres: list[Linha]) -> Linha | None:
    cand = (
        [e for e in livres if norm(e.codigo) == norm(g.codigo)]
        if g.codigo
        else [e for e in livres if norm(e.produto) == norm(g.produto)] or livres
    )
    if not cand:
        return None
    exato = [e for e in cand if norm(e.variacao) == norm(g.variacao)]
    if exato:
        return exato[0]
    alvo = set(re.findall(r"\w+", g.variacao.lower()))
    return max(cand, key=lambda e: len(alvo & set(re.findall(r"\w+", e.variacao.lower()))))


def avaliar(gabarito: list[Linha], extraidas: list[Linha]) -> Avaliacao:
    r = Avaliacao(
        linhas_gabarito=len(gabarito),
        extraidas=len(extraidas),
        revisar_gabarito=sum(g.revisar for g in gabarito),
        sem_revisao=sum(not e.revisar for e in extraidas),
    )
    livres = list(extraidas)
    for g in gabarito:
        e = _parear(g, livres)
        if e is None:
            r.faltando += 1
            r.campos_errados += len(CAMPOS)
            r.detalhes.append(f"FALTA   {g.codigo} {g.produto} | {g.variacao}")
            continue
        livres.remove(e)
        difs = []
        if norm(e.produto) != norm(g.produto):
            difs.append(f"produto '{e.produto}' ≠ '{g.produto}'")
            r.erros_produto += 1
        if norm(e.variacao) != norm(g.variacao):
            difs.append(f"variação '{e.variacao}' ≠ '{g.variacao}'")
            r.erros_variacao += 1
        if e.preco != g.preco:
            difs.append(f"preço {e.preco} ≠ {g.preco}")
            r.erros_preco += 1
        r.campos_errados += len(difs)
        if g.revisar:
            r.revisar_pegos += e.revisar
            if not e.revisar:
                difs.append("NÃO sinalizou para revisão")
        if difs and not e.revisar:
            r.erros_silenciosos += 1
        if difs:
            r.detalhes.append(f"ERRO    {g.codigo} {g.variacao}: " + "; ".join(difs))
    r.a_mais = len(livres)
    r.erros_silenciosos += sum(not e.revisar for e in livres)
    r.detalhes += [f"A MAIS  {e.codigo} {e.produto} | {e.variacao} | {e.preco}" for e in livres]
    return r
