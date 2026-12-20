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

## Registro de rodadas com LLM
- **Rodada 1 (20/12):** Claude, OpenAI e DeepSeek com 100% na prova. Únicos erros: teste2, medidas do produto
  ("Ø30 x 25") dentro da variação.
- **Rodada 2 (20/12):** acrescentada ao prompt a "regra 8" (atributo único do produto sai da variação). Corrigiu o
  teste2, mas a prova caiu para 67–86%: os modelos passaram a cortar atributos que o gabarito mantém (ex.: teste1).
  **Ajuste de prompt feito em cima de um caso de desenvolvimento piorou a prova (sobreajuste).** Regra 8 revertida.
- **Questão de especificação em aberto:** o que entra em "variação" (dimensões do produto entram ou não?) é decisão
  do time de Cadastro/ERP, a levantar no discovery. Até lá, o gabarito segue a hipótese 1: entram os atributos que
  aparecem como colunas da linha vendável (cor, tamanho, acabamento, grade, formato).
- **Rodada 3 (20/12, com o exemplo da empresa):** Claude, OpenAI e DeepSeek: 97% na prova e **9/9 armadilhas**.
  Quase todos os erros de desenvolvimento são o mesmo padrão nos 4 modelos: medidas do produto dentro da variação
  (exemplo: '2 lugares · 180 × 95 × 80 · Grade 1'). Os modelos concordam entre si e discordam do gabarito: o
  esquema não tinha lugar para as medidas. **Correção de esquema, não de prompt:** campo próprio `medidas`
  (havia coluna "Medidas" no protótipo v1). Também: valores sem o nome da coluna ("Cor: Areia"), e retentativa
  com espera exponencial para 429/5xx (Gemini falhou 5 de 8 casos com 503).
- **Rodada 4 (20/12):** com o campo `medidas`, a prova caiu de novo (Claude 90,9%, OpenAI 81,8%, DeepSeek 77,3%).
  Os modelos passaram a tirar da variação medidas que SÃO opção de compra (BAS-180 "180 × 90 × 76 cm"; racks do
  teste8) e a tratar "Módulo chaise" como produto. **Conclusão: cada regra só desloca o erro, porque a fronteira
  variação × medidas × produto é ambígua no negócio, não no modelo.** Campo `medidas` retirado do esquema do LLM;
  esquema congelado na versão da rodada 3 (melhor prova medida: 97%). A definição vai para o discovery.
- **Risco novo observado:** DeepSeek deslocou preços entre grades no PER-01 (cada preço na grade vizinha). A
  sequência continua crescente, então R03 não pega: erro de preço silencioso. Mitigação proposta: conferência
  cruzada entre dois extratores (divergência de preço → revisão).
- **Contaminação da prova:** a prova foi consultada em 4 rodadas. Antes da apresentação, criar 3 PDFs de prova
  novos, nunca vistos, para a medição final.
