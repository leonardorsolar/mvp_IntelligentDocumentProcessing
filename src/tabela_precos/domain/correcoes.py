"""Aplica erratas do fornecedor, já estruturadas, às linhas extraídas.

Hipótese 2 do plano de teste: vale o preço vigente depois da errata, e a linha alterada
vai para revisão com o valor impresso registrado (a errata nunca é aplicada às cegas).
"""

from __future__ import annotations

from .modelos import Alerta, Correcao, ItemPreco, Severidade, Status, TabelaExtraida, TipoCorrecao
from .precos import formatar_brl


def _alvos(itens: list[ItemPreco], c: Correcao) -> list[ItemPreco]:
    trecho = c.variacao_contem.casefold()
    return [it for it in itens if it.codigo == c.codigo and trecho in it.variacao.casefold()]


def aplicar_correcoes(tabela: TabelaExtraida) -> list[Correcao]:
    """Aplica as correções e devolve as que não acharam nenhuma linha (para o log e a revisão)."""
    nao_aplicadas: list[Correcao] = []
    for c in tabela.correcoes:
        alvos = _alvos(tabela.itens, c)
        if not alvos:
            nao_aplicadas.append(c)
            continue
        for it in alvos:
            match c.tipo:
                case TipoCorrecao.NOVO_PRECO:
                    anterior = it.preco
                    it.preco = c.preco
                    it.observacao = _juntar(
                        it.observacao, f"errata do fornecedor: impresso {formatar_brl(anterior)}"
                    )
                    msg = f"Errata aplicada: {formatar_brl(anterior)} → {formatar_brl(c.preco)}"
                case TipoCorrecao.SAI_DE_LINHA:
                    it.status, it.valido_ate = Status.SAI_DE_LINHA, c.data
                    it.observacao = _juntar(
                        it.observacao, f"sai de linha em {c.data:%d/%m/%Y}" if c.data else "sai de linha"
                    )
                    msg = "Item sai de linha: confirmar data limite de pedidos"
                case TipoCorrecao.PROMOCAO:
                    it.status, it.valido_ate, it.preco_apos_validade = Status.PROMOCAO, c.data, c.preco_apos
                    if c.preco is not None:
                        it.preco = c.preco
                    it.observacao = _juntar(
                        it.observacao,
                        (f"promoção até {c.data:%d/%m/%Y}" if c.data else "promoção")
                        + (f"; depois {formatar_brl(c.preco_apos)}" if c.preco_apos else ""),
                    )
                    msg = "Preço promocional: confirmar vigência no cadastro"
            it.alertar(
                Alerta(
                    regra="E01",
                    mensagem=f"{msg} ({c.texto_original or c.tipo})",
                    severidade=Severidade.REVISAR,
                )
            )
    return nao_aplicadas


def _juntar(atual: str, novo: str) -> str:
    return f"{atual}; {novo}" if atual else novo
