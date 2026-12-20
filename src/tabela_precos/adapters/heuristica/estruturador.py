"""Estruturador heurístico: reconstrói linhas e colunas pelas coordenadas das palavras.

Adaptador sobre a heurística do protótipo v2 (`_legado`). Converte a saída para o domínio e
deixa a leitura de preço e as regras de conferência com o núcleo, que é a única autoridade.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from ...application.portas import Pagina, ResultadoPagina, Uso
from ...domain.modelos import Correcao, ItemPreco, Status, TabelaExtraida, TipoCorrecao
from ...domain.precos import ler_preco
from ._legado import extrator as legado

_CONFIANCA = {"alta": 1.0, "média": 0.7, "baixa": 0.4}
_DATA = r"\d{2}/\d{2}/\d{4}"
_PRECO = r"R\$\s*(?P<p>[\d.,]+?)\.?(?:\s|$)"


class EstruturadorHeuristico:
    nome = "heuristica"

    def estruturar(self, pagina: Pagina) -> ResultadoPagina:
        doc = legado.Documento()
        palavras = [
            {
                "text": p.texto,
                "x0": p.x0,
                "x1": p.x1,
                "top": p.topo,
                "bottom": p.base,
                "fontname": p.fonte,
                "size": p.tamanho,
            }
            for p in pagina.palavras
        ]
        legado.extrair_heuristica(
            palavras, pagina.numero, doc, "", "heurística (texto do PDF)", pagina.largura, pagina.altura
        )
        itens = [self._item(it, pagina.numero) for it in doc.itens]
        correcoes, notas = interpretar_notas(doc.correcoes)
        return ResultadoPagina(TabelaExtraida(itens=itens, correcoes=correcoes, notas=notas), [Uso(self.nome)])

    @staticmethod
    def _item(it: legado.Item, pagina: int) -> ItemPreco:
        leitura = ler_preco(it.preco_impresso) if it.preco_impresso else None
        status = Status(it.status) if it.status in Status._value2member_map_ else Status.ATIVO
        if leitura and leitura.status is not Status.ATIVO:
            status = leitura.status
        partes = [p for p in (it.variacao, it.acabamento) if p]
        return ItemPreco(
            codigo=it.codigo,
            produto=it.produto,
            variacao=" · ".join(partes),
            preco=leitura.valor if leitura else None,
            status=status,
            medidas=it.medidas or "",
            preco_impresso=it.preco_impresso,
            pagina=pagina,
            origem="heuristica",
            confianca=_CONFIANCA.get(it.confianca, 0.7),
            alertas=list(leitura.alertas) if leitura else [],
        )


def _data(s: str) -> date:
    return datetime.strptime(s, "%d/%m/%Y").date()


def interpretar_notas(notas: list[str]) -> tuple[list[Correcao], list[str]]:
    """Transforma erratas em linguagem natural em correções estruturadas; o que não casa fica como nota."""
    correcoes: list[Correcao] = []
    livres: list[str] = []
    for nota in notas:
        achou = False
        for m in re.finditer(r"\((?P<cod>[A-Z]{2,4}-\d{2,3})\),\s*(?P<var>[^:]+):\s*" + _PRECO, nota):
            correcoes.append(
                Correcao(
                    codigo=m["cod"],
                    variacao_contem=m["var"].strip(),
                    tipo=TipoCorrecao.NOVO_PRECO,
                    preco=ler_preco(m["p"]).valor,
                    texto_original=nota,
                )
            )
            achou = True
        for m in re.finditer(
            r"em (?P<var>[\wÀ-ú ]+?) \((?P<cod>[A-Z]{2,4}-\d{2,3})\) sai de linha em (?P<d>" + _DATA + ")",
            nota,
        ):
            correcoes.append(
                Correcao(
                    codigo=m["cod"],
                    variacao_contem=m["var"].strip(),
                    tipo=TipoCorrecao.SAI_DE_LINHA,
                    data=_data(m["d"]),
                    texto_original=nota,
                )
            )
            achou = True
        for m in re.finditer(
            r"em (?P<var>[\wÀ-ú ]+?) \((?P<cod>[A-Z]{2,4}-\d{2,3})\):.*?(?:até|depois de) (?P<d>"
            + _DATA
            + r").*?volta a valer "
            + _PRECO,
            nota,
        ):
            correcoes.append(
                Correcao(
                    codigo=m["cod"],
                    variacao_contem=m["var"].strip(),
                    tipo=TipoCorrecao.PROMOCAO,
                    data=_data(m["d"]),
                    preco_apos=ler_preco(m["p"]).valor,
                    texto_original=nota,
                )
            )
            achou = True
        if not achou:
            livres.append(nota)
    return correcoes, livres
