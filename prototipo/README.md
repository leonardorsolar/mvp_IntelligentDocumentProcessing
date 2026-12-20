# Protótipo: tabela de preços em PDF → planilha conferível

Lê a tabela de preços do fornecedor (PDF) e gera `xlsx` com **produto, variação e preço**,
marcando em amarelo/vermelho as linhas que precisam de conferência humana e o motivo.

```bash
pip install -r requirements.txt
python extrair_tabela_precos.py Case_IA_Tabela_de_Precos_Exemplo.pdf tabela_precos_27_extraida.xlsx
# opcional: páginas escaneadas lidas por modelo com visão (Claude)
ANTHROPIC_API_KEY=... python extrair_tabela_precos.py tabela.pdf saida.xlsx
```

## Etapas (espelham o BPMN TO-BE)
1. **Classificar páginas**: texto nativo (matriz de grades ou lista com pontilhado) ou imagem escaneada.
2. **Extrair**: parser por coordenadas para layouts conhecidos; página escaneada vai para LLM com visão
   (se houver chave) ou OCR local (RapidOCR), sempre com revisão obrigatória.
3. **Normalizar**: `12.950,00` → 12950.00; `sob consulta` e `—` viram status sem preço.
4. **Aplicar errata** do próprio PDF guardando o valor impresso (CAM-01 couro, QUA-45, ALE-65).
5. **Validar** com regras de negócio: ordem das grades (pega o 1.389,00 → provável 13.890,00),
   preço sem centavos, sob consulta, duplicados, linha sem código, razão Couro/Grade 1.
6. **Exportar**: abas Preços, Revisão, Condições (condições gerais, grades, errata) e Log.

## Limitações conhecidas
- O caminho com LLM (`extrair_imagem_llm`) está escrito, mas não foi executado neste ambiente (sem chave de API).
  O resultado entregue usa o OCR local na página 5.
- O OCR local perde espaços e acentos nos nomes ("Mesadecentro Calcario"); por isso a página inteira vai para revisão.
- A interpretação da errata usa padrões de texto; errata que não casa com os padrões vai para revisão manual.
