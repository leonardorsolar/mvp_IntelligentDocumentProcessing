"""Contrato com os LLMs: esquema de saída, instruções e conversão para o domínio.

Decisão de projeto: o LLM **transcreve** o preço como texto ("12.950,00", "sob consulta") e o
domínio converte com `ler_preco`. Assim a normalização numérica é determinística e igual para
todos os motores, e o benchmark compara só a leitura de cada um.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from ...application.portas import Pagina
from ...domain.modelos import Correcao, ItemPreco, TabelaExtraida, TipoCorrecao
from ...domain.precos import ler_preco


class LinhaLLM(BaseModel):
    codigo: str = Field(description="Código/referência do fornecedor; vazio se não houver")
    produto: str = Field(description="Nome do produto, sem o código")
    variacao: str = Field(
        description=(
            "Opções de compra que diferenciam esta linha (cor, tamanho, formato, acabamento, grade, configuração), "
            "separadas por ' · ', na ordem do documento. Só os valores, como impressos, sem o nome da coluna "
            "(ex.: 'Areia · 45x45', não 'Cor: Areia')."
        )
    )
    medidas: str = Field(
        description=(
            "Dimensões físicas do produto (ex.: '180 × 95 × 80', 'Ø30 x 25') quando aparecem como informação do "
            "produto, e não como opção de compra; vazio se não houver"
        )
    )
    preco_texto: str = Field(
        description="Preço exatamente como impresso (ex.: '12.950,00', 'R$ 2.350', 'sob consulta', '—')"
    )
    observacao: str = Field(
        description="Unidade, desconto, validade ou outra condição desta linha; vazio se não houver"
    )
    confianca: float = Field(description="0 a 1: certeza da leitura desta linha")


class CorrecaoLLM(BaseModel):
    codigo: str
    variacao_contem: str = Field(description="Trecho da variação afetada; vazio = todas as linhas do código")
    tipo: Literal["novo preço", "sai de linha", "promoção"]
    preco_texto: str = Field(description="Novo preço ou preço promocional, como impresso; vazio se não houver")
    data: str = Field(description="Data no formato DD/MM/AAAA; vazio se não houver")
    preco_apos_texto: str = Field(description="Preço que volta a valer após a promoção; vazio se não houver")
    texto_original: str


class SaidaLLM(BaseModel):
    itens: list[LinhaLLM]
    correcoes: list[CorrecaoLLM] = Field(description="Erratas e notas do fornecedor que alteram itens")
    notas: list[str] = Field(description="Outras notas do fornecedor que citam itens")


INSTRUCOES = """Você extrai tabelas de preço de fornecedores de móveis e decoração.
Regras:
1. Uma linha de saída para cada combinação de produto + variação que tenha um preço (ou status) próprio.
   Em matrizes (ex.: grades ou acabamentos nas colunas), cada célula de preço vira uma linha.
2. Se houver preço de tabela, desconto e preço líquido, use o preço LÍQUIDO
   e registre o desconto em observacao.
3. Se houver duas colunas numéricas, só a de preço vai em preco_texto (ex.: m²/caixa não é preço).
4. Transcreva o preço exatamente como impresso; não corrija valores suspeitos, apenas reduza a confiança.
5. Não aplique erratas aos itens: devolva-as em correcoes.
6. Ignore cabeçalhos, rodapés, condições gerais e textos institucionais.
7. Uma tabela pode continuar de uma página para outra sem repetir o cabeçalho."""


def mensagem_usuario(pagina: Pagina, com_texto: bool) -> str:
    base = f"Página {pagina.numero} da tabela de preços."
    if com_texto and pagina.texto.strip():
        base += (
            "\nTexto extraído do PDF (use para conferir números; a fonte da verdade é o documento):\n" + pagina.texto
        )
    return base


def _data(s: str) -> date | None:
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def para_dominio(saida: SaidaLLM, pagina: int, origem: str) -> TabelaExtraida:
    itens = []
    for linha in saida.itens:
        leitura = ler_preco(linha.preco_texto)
        itens.append(
            ItemPreco(
                codigo=linha.codigo.strip(),
                produto=linha.produto.strip(),
                variacao=linha.variacao.strip(),
                preco=leitura.valor,
                status=leitura.status,
                observacao=linha.observacao.strip(),
                medidas=linha.medidas.strip(),
                preco_impresso=linha.preco_texto,
                pagina=pagina,
                origem=origem,
                confianca=min(max(linha.confianca, 0.0), 1.0),
                alertas=list(leitura.alertas),
            )
        )
    correcoes = [
        Correcao(
            codigo=c.codigo,
            variacao_contem=c.variacao_contem,
            tipo=TipoCorrecao(c.tipo),
            preco=ler_preco(c.preco_texto).valor if c.preco_texto else None,
            data=_data(c.data),
            preco_apos=ler_preco(c.preco_apos_texto).valor if c.preco_apos_texto else None,
            texto_original=c.texto_original,
        )
        for c in saida.correcoes
    ]
    return TabelaExtraida(itens=itens, correcoes=correcoes, notas=saida.notas)
