"""Roda cada concorrente sobre o conjunto de PDFs e avalia contra o gabarito.

Concorrente = motor + caminho. Exemplos: `heuristica:texto`, `claude:texto`, `claude:imagem`.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from ..adapters.fabrica import como_extrator_direto, criar_motor
from ..adapters.leitor_pdfplumber import LeitorPdfplumber
from ..application.pipeline import Caminho, ProcessarTabela, Resultado
from ..domain.roteamento import precisa_revisao
from .avaliacao import Avaliacao, Linha, avaliar, ler_gabarito

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CasoDeTeste:
    nome: str
    pdf: Path
    gabarito: Path
    conjunto: str  # desenvolvimento | prova
    paginas: int


@dataclass
class ResultadoCaso:
    caso: CasoDeTeste
    avaliacao: Avaliacao | None = None
    custo_usd: float = 0.0
    segundos: float = 0.0
    erro: str = ""


@dataclass
class ResultadoConcorrente:
    concorrente: str
    casos: list[ResultadoCaso] = field(default_factory=list)

    def total(self, conjunto: str | None = None) -> Avaliacao:
        t = Avaliacao()
        for c in self.casos:
            if c.avaliacao and (conjunto is None or c.caso.conjunto == conjunto):
                t.somar(c.avaliacao)
        return t

    @property
    def paginas(self) -> int:
        return sum(c.caso.paginas for c in self.casos if not c.erro)

    @property
    def custo_por_pagina(self) -> float:
        return sum(c.custo_usd for c in self.casos) / self.paginas if self.paginas else 0.0

    @property
    def segundos_por_pagina(self) -> float:
        return sum(c.segundos for c in self.casos) / self.paginas if self.paginas else 0.0

    @property
    def falhas(self) -> int:
        return sum(bool(c.erro) for c in self.casos)


def carregar_conjunto(manifesto: Path) -> list[CasoDeTeste]:
    base = manifesto.parent
    with open(manifesto, encoding="utf-8") as f:
        dados = yaml.safe_load(f)
    casos = []
    for c in dados["casos"]:
        pdf, gab = base / c["pdf"], base / c["gabarito"]
        if not (pdf.exists() and gab.exists()):
            log.warning("Caso %s ignorado: arquivo não encontrado (material privado?)", c["nome"])
            continue
        casos.append(CasoDeTeste(c["nome"], pdf, gab, c["conjunto"], int(c.get("paginas", 1))))
    return casos


def para_linhas(resultado: Resultado) -> list[Linha]:
    return [Linha(i.codigo, i.produto, i.variacao, i.preco, precisa_revisao(i)) for i in resultado.tabela.itens]


FabricaPipeline = Callable[[str], ProcessarTabela]


def pipeline_para(concorrente: str) -> ProcessarTabela:
    motor_nome, _, caminho = concorrente.partition(":")
    motor = criar_motor(motor_nome)
    caminho = caminho or "texto"
    if caminho == "imagem":
        visao = como_extrator_direto(motor)
        if visao is None:
            raise ValueError(f"{motor_nome} não lê imagem")
        return ProcessarTabela(LeitorPdfplumber(), motor, visao, Caminho.IMAGEM, tolerar_falhas=False)
    return ProcessarTabela(LeitorPdfplumber(), motor, None, Caminho.TEXTO, tolerar_falhas=False)


def executar(
    concorrentes: list[str], casos: list[CasoDeTeste], fabrica: FabricaPipeline = pipeline_para
) -> list[ResultadoConcorrente]:
    saida = []
    for nome in concorrentes:
        rc = ResultadoConcorrente(nome)
        try:
            pipeline = fabrica(nome)
        except Exception as e:  # sem chave, SDK ausente, configuração errada: registra e segue
            rc.casos = [ResultadoCaso(c, erro=f"não iniciou: {e}") for c in casos]
            saida.append(rc)
            continue
        for caso in casos:
            try:
                inicio = time.perf_counter()  # tempo de parede: inclui leitura do PDF e regras
                res = pipeline.executar(str(caso.pdf))
                segundos = time.perf_counter() - inicio
                avaliacao = avaliar(ler_gabarito(caso.gabarito), para_linhas(res))
                rc.casos.append(ResultadoCaso(caso, avaliacao, res.custo_usd, segundos))
            except Exception as e:
                log.warning("%s falhou em %s: %s", nome, caso.nome, e)
                rc.casos.append(ResultadoCaso(caso, erro=_descrever(e)))
        saida.append(rc)
    return saida


def _descrever(e: Exception) -> str:
    """Mensagem do erro com o corpo da resposta da API, quando houver (ex.: motivo de um HTTP 400)."""
    corpo = getattr(e, "body", None) or getattr(e, "message", None)
    texto = f"{type(e).__name__}: {e}"
    if corpo and str(corpo) not in texto:
        texto += f" | {corpo}"
    return texto[:500]
