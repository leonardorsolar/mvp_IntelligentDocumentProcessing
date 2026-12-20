"""Regras de conferência (motor de regras).

Cada regra é independente, testável e identificada (R01, R02...). Uma regra só acrescenta
alertas; quem decide se a linha vai para revisão é o roteador (ADR 0003).
"""

from __future__ import annotations

import itertools
import math
import re
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from .modelos import Alerta, ItemPreco, Severidade, Status, TabelaExtraida
from .precos import formatar_brl


@dataclass(frozen=True)
class Contexto:
    """Informação de fora da tabela que algumas regras usam."""

    ordem_variacoes: Sequence[str] = ()  # ex.: Grade 1 < Grade 2 < ... < Couro
    tabela_anterior: Mapping[tuple[str, str, str], Decimal] = field(default_factory=dict)
    variacao_maxima_anterior: float = 0.15
    limiar_confianca: float = 0.8


class Regra(Protocol):
    codigo: str

    def aplicar(self, tabela: TabelaExtraida, ctx: Contexto) -> None: ...


def _alerta(
    it: ItemPreco, regra: str, msg: str, sev: Severidade = Severidade.REVISAR, sugestao: Decimal | None = None
) -> None:
    it.alertar(Alerta(regra=regra, mensagem=msg, severidade=sev, sugestao=sugestao))


class SemPreco:
    """R01: linha ativa sem preço lido; sob consulta precisa de cotação antes do cadastro."""

    codigo = "R01"

    def aplicar(self, tabela: TabelaExtraida, ctx: Contexto) -> None:
        for it in tabela.itens:
            if it.status is Status.SOB_CONSULTA:
                _alerta(it, self.codigo, "Sob consulta: não cadastrar valor; pedir cotação ao fornecedor")
            elif it.preco is None and it.status is not Status.INDISPONIVEL:
                _alerta(it, self.codigo, "Preço não lido")


class ForaDoPadraoDoProduto:
    """R02: preço muito distante da mediana do mesmo produto; sugere erro de casa decimal (×10, ÷10)."""

    codigo = "R02"
    minimo, maximo = 0.3, 3.3

    def aplicar(self, tabela: TabelaExtraida, ctx: Contexto) -> None:
        grupos: dict[str, list[ItemPreco]] = defaultdict(list)
        for it in tabela.itens:
            if it.preco:
                grupos[it.codigo or it.produto.casefold()].append(it)
        for grupo in grupos.values():
            if len(grupo) < 3:
                continue
            med = statistics.median(it.preco for it in grupo if it.preco)
            for it in grupo:
                assert it.preco is not None
                razao = it.preco / med
                if self.minimo <= razao <= self.maximo:
                    continue
                sug = next(
                    (
                        it.preco * f
                        for f in (Decimal(10), Decimal("0.1"), Decimal(100))
                        if Decimal("0.5") < it.preco * f / med < 2
                    ),
                    None,
                )
                _alerta(
                    it,
                    self.codigo,
                    f"Preço {razao:.2f}× a mediana do produto ({formatar_brl(med)})"
                    + (f"; provável {formatar_brl(sug)}" if sug else ""),
                    sugestao=sug,
                )


class OrdemDasVariacoes:
    """R03: quando o fornecedor tem uma escala (Grade 1 < ... < Couro), o preço deve subir na escala.

    Aponta só o culpado: o item cuja retirada deixa a sequência crescente; empate vai para o
    mais distante da mediana (escala log).
    """

    codigo = "R03"

    def aplicar(self, tabela: TabelaExtraida, ctx: Contexto) -> None:
        if not ctx.ordem_variacoes:
            return
        posicao = {nome.casefold(): i for i, nome in enumerate(ctx.ordem_variacoes)}

        def nivel(it: ItemPreco) -> tuple[str, int] | None:
            for nome, i in posicao.items():
                if re.search(rf"(?:^|·\s*|\b){re.escape(nome)}$", it.variacao.casefold()):
                    return it.variacao.casefold()[: -len(nome)], i
            return None

        grupos: dict[tuple[str, str], list[tuple[int, ItemPreco]]] = defaultdict(list)
        for it in tabela.itens:
            if it.preco and (n := nivel(it)):
                grupos[(it.codigo, n[0])].append((n[1], it))
        for grupo in grupos.values():
            seq = [it for _, it in sorted(grupo, key=lambda p: p[0])]
            if _crescente(seq):
                continue
            culpados = [it for k, it in enumerate(seq) if _crescente(seq[:k] + seq[k + 1 :])] or seq
            if len(culpados) > 1:
                med = statistics.median(float(it.preco or 0) for it in seq)
                culpados = [max(culpados, key=lambda it: abs(math.log(float(it.preco or 1) / med)))]
            for it in culpados:
                k = seq.index(it)
                ant = seq[k - 1].preco if k else None
                prox = seq[k + 1].preco if k + 1 < len(seq) else None
                assert it.preco is not None
                sug = next(
                    (
                        it.preco * f
                        for f in (Decimal(10), Decimal("0.1"), Decimal(100))
                        if (ant is None or it.preco * f > ant) and (prox is None or it.preco * f < prox)
                    ),
                    None,
                )
                _alerta(
                    it,
                    self.codigo,
                    f"Fora da ordem da escala (anterior {formatar_brl(ant)}, próxima {formatar_brl(prox)})"
                    + (f"; provável {formatar_brl(sug)}" if sug else ""),
                    sugestao=sug,
                )


def _crescente(seq: Sequence[ItemPreco]) -> bool:
    return all((a.preco or 0) < (b.preco or 0) for a, b in itertools.pairwise(seq))


class LinhaDuplicada:
    """R04: mesmo código, produto e variação mais de uma vez."""

    codigo = "R04"

    def aplicar(self, tabela: TabelaExtraida, ctx: Contexto) -> None:
        vistos: set[tuple[str, str, str]] = set()
        for it in tabela.itens:
            if it.chave in vistos:
                _alerta(it, self.codigo, "Linha duplicada")
            vistos.add(it.chave)


class Completude:
    """R05: produto obrigatório; código ausente só é registrado (há fornecedores sem código)."""

    codigo = "R05"

    def aplicar(self, tabela: TabelaExtraida, ctx: Contexto) -> None:
        for it in tabela.itens:
            if not it.produto.strip():
                _alerta(it, self.codigo, "Linha sem nome de produto")
            if not it.codigo:
                _alerta(it, self.codigo, "Linha sem código do fornecedor", Severidade.INFO)


class NotaDoFornecedorCitaItem:
    """R06: nota livre do fornecedor que cita o código do item manda a linha para revisão."""

    codigo = "R06"

    def aplicar(self, tabela: TabelaExtraida, ctx: Contexto) -> None:
        for nota in tabela.notas:
            for it in tabela.itens:
                if it.codigo and re.search(rf"\b{re.escape(it.codigo)}\b", nota):
                    _alerta(it, self.codigo, f"Nota do fornecedor cita este item: {nota}")


class VariacaoSobreTabelaAnterior:
    """R07: variação acima do limite contra a tabela anterior do mesmo fornecedor, ou item novo."""

    codigo = "R07"

    def aplicar(self, tabela: TabelaExtraida, ctx: Contexto) -> None:
        if not ctx.tabela_anterior:
            return
        for it in tabela.itens:
            if it.preco is None:
                continue
            ant = ctx.tabela_anterior.get(it.chave)
            if ant is None:
                _alerta(it, self.codigo, "Item novo (não estava na tabela anterior)", Severidade.INFO)
            elif abs(float(it.preco / ant) - 1) > ctx.variacao_maxima_anterior:
                _alerta(
                    it,
                    self.codigo,
                    f"Variação de {float(it.preco / ant) - 1:+.0%} sobre a tabela anterior "
                    f"({formatar_brl(ant)})",
                )


class ConfiancaBaixa:
    """R08: o motor de extração declarou confiança abaixo do limiar (ex.: OCR, leitura duvidosa)."""

    codigo = "R08"

    def aplicar(self, tabela: TabelaExtraida, ctx: Contexto) -> None:
        for it in tabela.itens:
            if it.confianca < ctx.limiar_confianca:
                _alerta(it, self.codigo, f"Confiança da leitura {it.confianca:.0%} abaixo do limiar")


REGRAS_PADRAO: tuple[Regra, ...] = (
    SemPreco(),
    ForaDoPadraoDoProduto(),
    OrdemDasVariacoes(),
    LinhaDuplicada(),
    Completude(),
    NotaDoFornecedorCitaItem(),
    VariacaoSobreTabelaAnterior(),
    ConfiancaBaixa(),
)


def conferir(
    tabela: TabelaExtraida, ctx: Contexto | None = None, regras: Iterable[Regra] = REGRAS_PADRAO
) -> None:
    ctx = ctx or Contexto()
    for regra in regras:
        regra.aplicar(tabela, ctx)
