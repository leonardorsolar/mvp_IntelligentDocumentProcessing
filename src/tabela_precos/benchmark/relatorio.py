"""Relatório do benchmark: tabela Markdown (para a apresentação), CSV por caso e detalhes dos erros."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from .avaliacao import Avaliacao
from .executor import ResultadoConcorrente


def _pct(v: float) -> str:
    return f"{v:.1%}".replace(".", ",")


def tabela_markdown(resultados: list[ResultadoConcorrente]) -> str:
    linhas = [
        "| Concorrente | Acerto (dev) | Acerto (prova) | Faltando / a mais | Armadilhas sinalizadas "
        "| Sem revisão (STP) | Erros silenciosos | Erros de preço | Erros de produto / variação "
        "| US$ / página | s / página | Falhas |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]

    def acerto(a: Avaliacao) -> str:
        return _pct(a.acerto) if a.linhas_gabarito else "—"

    for r in resultados:
        t, dev, prova = r.total(), r.total("desenvolvimento"), r.total("prova")
        linhas.append(
            f"| {r.concorrente} | {acerto(dev)} | {acerto(prova)} "
            f"| {t.faltando} / {t.a_mais} | {t.revisar_pegos}/{t.revisar_gabarito} | {_pct(t.stp)} "
            f"| {t.erros_silenciosos} | {t.erros_preco} | {t.erros_produto} / {t.erros_variacao} "
            f"| {r.custo_por_pagina:.4f} | {r.segundos_por_pagina:.2f} | {r.falhas} |"
        )
    return "\n".join(linhas)


def gravar(resultados: list[ResultadoConcorrente], pasta: Path) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    md = pasta / "benchmark.md"
    partes = [
        f"# Benchmark de motores — {datetime.now():%d/%m/%Y %H:%M}",
        "",
        "Método Omni: acerto = 1 − campos divergentes / total (produto, variação, preço).",
        "Erro silencioso = linha errada (ou inventada) que saiu sem ir para revisão.",
        "",
        tabela_markdown(resultados),
        "",
        "## Detalhe por PDF",
        "",
    ]
    for r in resultados:
        partes.append(f"### {r.concorrente}")
        for c in r.casos:
            if c.erro:
                partes.append(f"- **{c.caso.nome}** ({c.caso.conjunto}): falhou — {c.erro}")
                continue
            assert c.avaliacao is not None
            a = c.avaliacao
            partes.append(
                f"- **{c.caso.nome}** ({c.caso.conjunto}): acerto {_pct(a.acerto)}, "
                f"faltando {a.faltando}, a mais {a.a_mais}, alertas {a.revisar_pegos}/{a.revisar_gabarito}, "
                f"erros silenciosos {a.erros_silenciosos}"
            )
            # detalhes dos erros só para o conjunto de desenvolvimento (a prova fica cega)
            if c.caso.conjunto == "desenvolvimento":
                partes += [f"  - `{d}`" for d in a.detalhes[:15]]
        partes.append("")
    md.write_text("\n".join(partes), encoding="utf-8")
    with open(pasta / "benchmark_casos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "concorrente",
                "caso",
                "conjunto",
                "acerto",
                "faltando",
                "a_mais",
                "alertas_pegos",
                "alertas_total",
                "stp",
                "erros_silenciosos",
                "erros_preco",
                "custo_usd",
                "segundos",
                "erro",
            ]
        )
        for r in resultados:
            for c in r.casos:
                av = c.avaliacao
                w.writerow(
                    [
                        r.concorrente,
                        c.caso.nome,
                        c.caso.conjunto,
                        f"{av.acerto:.4f}" if av else "",
                        av.faltando if av else "",
                        av.a_mais if av else "",
                        av.revisar_pegos if av else "",
                        av.revisar_gabarito if av else "",
                        f"{av.stp:.4f}" if av else "",
                        av.erros_silenciosos if av else "",
                        av.erros_preco if av else "",
                        f"{c.custo_usd:.6f}",
                        f"{c.segundos:.2f}",
                        c.erro,
                    ]
                )
    return md
