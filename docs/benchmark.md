# Como rodar o benchmark de motores

Método do Omni OCR Benchmark: cada concorrente lê os mesmos PDFs e o resultado é comparado com o
gabarito. Acerto = 1 − campos divergentes / total (produto, variação, preço).

## Concorrentes
`motor:caminho`, com os motores de `config/motores.yaml`:
- `heuristica:texto`: texto do PDF + heurística (custo zero)
- `<llm>:texto`: texto do PDF + LLM estrutura o JSON (caminho B)
- `<llm>:imagem`: imagem da página + LLM com visão (caminho A, controle)

## Passo a passo (no seu computador)
```bash
pip install -e ".[dev,llm]"
cp .env.example .env        # preencha só as chaves dos motores que vai rodar
# (opcional) PDF de exemplo da empresa: coloque em dados/testes/privado/
#   exemplo_p1a4.pdf e exemplo_p1a4_gabarito.csv  (pasta fora do Git)

tabela-precos benchmark --concorrentes heuristica:texto,claude:texto,claude:imagem,\
gemini:texto,gemini:imagem,openai:texto,openai:imagem,grok:texto,grok:imagem,deepseek:texto
```
Saída em `resultados/`: `benchmark.md` (tabela para a apresentação + detalhe por PDF) e
`benchmark_casos.csv`. Motor sem chave aparece como falha e não derruba os demais.

## Leitura da tabela
| Coluna | O que é |
|---|---|
| Acerto (dev / prova) | método Omni; "prova" são PDFs que não foram usados para ajustar o código |
| Faltando / a mais | linhas não extraídas / linhas inventadas |
| Armadilhas sinalizadas | linhas que o gabarito manda revisar e o sistema mandou |
| Sem revisão (STP) | linhas que saíram prontas |
| Erros silenciosos | linha errada ou inventada que saiu SEM revisão: o número que tem de ser zero |
| US$ / página, s / página | custo (tokens × preço do motores.yaml) e tempo de parede |

Antes de rodar, confira modelos e preços em `config/motores.yaml`: mudam com frequência.
