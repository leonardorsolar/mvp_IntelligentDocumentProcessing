"""Leitura de preços no formato brasileiro, com alertas quando o formato é suspeito."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from .modelos import Alerta, Status

_SOB_CONSULTA = re.compile(r"consulta|cotar|a combinar|lan[cç]amento", re.I)
_INDISPONIVEL = re.compile(r"^(?:—|–|-|n/?d|x|esgotad[oa]|indispon[ií]vel|fora de linha)$", re.I)
_COM_CENTAVOS = re.compile(r"(\d{1,3}(?:[.\s]\d{3})*|\d+)[.,](\d{2})")
_SEM_CENTAVOS_MILHAR = re.compile(r"\d{1,3}(?:\.\d{3})+")
_INTEIRO = re.compile(r"\d+")
_VARIOS = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}")


@dataclass(frozen=True)
class LeituraPreco:
    valor: Decimal | None
    status: Status = Status.ATIVO
    alertas: list[Alerta] = field(default_factory=list)


def ler_preco(texto: str) -> LeituraPreco:
    """Interpreta o texto de uma célula de preço.

    >>> ler_preco("R$ 12.950,00").valor
    Decimal('12950.00')
    """
    bruto = texto.strip()
    t = re.sub(r"(?i)^r\$\s*", "", bruto).strip().rstrip(".;")
    if not t:
        return LeituraPreco(None, Status.ATIVO, [Alerta(regra="P01", mensagem="Preço vazio")])
    if _INDISPONIVEL.match(t):
        return LeituraPreco(None, Status.INDISPONIVEL)
    if _SOB_CONSULTA.search(t):
        return LeituraPreco(None, Status.SOB_CONSULTA)
    if m := _COM_CENTAVOS.fullmatch(t):
        inteiro = re.sub(r"[.\s]", "", m.group(1))
        return LeituraPreco(Decimal(f"{inteiro}.{m.group(2)}"))
    if _SEM_CENTAVOS_MILHAR.fullmatch(t):
        valor = Decimal(t.replace(".", "")).quantize(Decimal("0.01"))
        return LeituraPreco(
            valor,
            alertas=[
                Alerta(
                    regra="P02", mensagem=f"Preço impresso sem centavos ('{bruto}'): conferir se é R$ {t},00"
                )
            ],
        )
    if len(varios := _VARIOS.findall(t)) > 1:
        ultimo = ler_preco(varios[-1])
        return LeituraPreco(
            ultimo.valor,
            alertas=[
                *ultimo.alertas,
                Alerta(
                    regra="P04", mensagem=f"Mais de um preço impresso ('{bruto}'): usado o último, conferir"
                ),
            ],
        )
    if _INTEIRO.fullmatch(t):
        return LeituraPreco(Decimal(t).quantize(Decimal("0.01")))
    return LeituraPreco(None, Status.ATIVO, [Alerta(regra="P03", mensagem=f"Preço ilegível: '{bruto}'")])


def formatar_brl(valor: Decimal | None) -> str:
    if valor is None:
        return "—"
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
