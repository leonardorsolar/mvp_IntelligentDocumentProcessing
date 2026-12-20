# Plano de teste — extração de tabelas de preço em PDF digital

Aprovado em 20/12/2026. Hipóteses declaradas (não há canal de dúvidas com a empresa).

## Hipóteses
1. **Saída:** codigo, produto, variacao, preco, status, observacao. Preço em número decimal. "sob consulta" → preço vazio, status `sob consulta`. "—" → status `indisponível`.
2. **Resposta certa:** vale o preço vigente depois da errata do fornecedor. Promoção entra com o preço promocional e a validade na observação. Quando o valor é só suspeita (ex.: 1.389 onde o padrão indica 13.890), o gabarito mantém o valor impresso e exige `deve_revisar = sim`.
3. **Variedade:** 7 layouts digitais (exemplo + testes 1, 2, 4 a 8). O teste 3 (escaneado) fica fora do foco.
4. **Desenvolvimento x prova:** o código só é ajustado olhando os PDFs de desenvolvimento. Os de prova entram apenas na medição, sem olhar o detalhe dos erros.
5. **Meta:** acerto ≥ 98% dos campos, 100% das armadilhas sinalizadas, zero erro publicado sem revisão.

Limitação declarada: os PDFs de teste foram gerados por nós. O ideal, no piloto, é usar tabelas reais de 3 fornecedores.

## Conjuntos
| Conjunto | PDF | Layout | Linhas |
|---|---|---|---|
| Desenvolvimento | Exemplo Novo Ambiente, págs. 1 a 4 (gabarito em `privado/`, não publicar) | Capa, matriz de grades, lista em 2 colunas com errata | 97 |
| Desenvolvimento | teste1 Têxtil Serra Azul | Grade com bordas, 1 SKU por linha | 11 |
| Desenvolvimento | teste2 Luminárias Farol | Matriz com acabamentos nas colunas; erro 56,00 | 15 |
| Desenvolvimento | teste4 Cadeiras Orla | Lista sem bordas com pontilhado; variações recuadas | 8 |
| Desenvolvimento | teste6 Revestimentos Pedra Alta | Preço por m² + coluna m²/caixa que não é preço | 5 |
| **Prova** | teste5 Utilidades Ponte | Várias tabelas na mesma página; "Preço Unit." e "Un." | 8 |
| **Prova** | teste7 Colchões Nuvem | Preço tabela, desconto % e preço líquido | 6 |
| **Prova** | teste8 Estantes Cedro | Tabela continua na pág. 2 sem cabeçalho; nome em 2 linhas; preço sem milhar | 8 |

## Medidas (método Omni + KPIs do passo 3)
- **Acerto** = 1 − campos divergentes / total (produto, variação, preço).
- **Faltando / a mais:** linhas não encontradas e linhas inventadas.
- **Cobertura de alertas:** linhas com `deve_revisar = sim` que o extrator sinalizou.
- **STP:** % de linhas que saíram sem revisão.
- No benchmark completo: custo e tempo por página, por motor.

Ferramenta: `python avaliar.py <gabarito.csv> <extraida.xlsx> [--detalhe]`.

## Linha de base (extrator v2 atual, modo heurística, 20/12/2026)
| PDF | Conjunto | Acerto | Faltando | A mais | Alertas | STP |
|---|---|---|---|---|---|---|
| Exemplo págs. 1–4 | Dev | 99,7% | 0 | 0 | 6/6 | 94% |
| teste1 | Dev | 100% | 0 | 0 | 0/0 | 100% |
| teste2 | Dev | 100% | 0 | 0 | 1/1 | 93% |
| teste4 | Dev | 0% | 8 | 8 | 0/1 | 0% |
| teste6 | Dev | 33,3% | 0 | 5 | 0/1 | 90% |
| teste5 | Prova | 66,7% | 0 | 0 | 0/0 | 100% |
| teste7 | Prova | 33,3% | 0 | 6 | 0/0 | 100% |
| teste8 | Prova | 0% | 8 | 3 | 0/0 | 0% |

Leitura: a heurística atual vai bem nos layouts para os quais foi pensada e cai nos novos. Esse é o ponto de partida que o código profissional e o benchmark de motores precisam superar.
