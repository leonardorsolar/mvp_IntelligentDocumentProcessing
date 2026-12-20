import sys; sys.path.insert(0,'/tmp/bpmn')
from lib import *
HUM=("#0F6E56","#E1F5EE")
lanes=[("L_for","Fornecedor",110),("L_ia","Automação com IA (pipeline IDP)",210),("L_rev","Revisor de cadastro",140),("L_apr","Aprovador (precificação)",140),("L_erp","ERP (sistema de preços)",120)]
Y={"L_for":75,"L_ia":245,"L_rev":420,"L_apr":560,"L_erp":690}
el=[]
def a(*args,**kw): el.append(E(*args,**kw))
a("S","startEvent","Tabela enviada por e-mail",cx(0),Y["L_for"],"L_for")
a("A1","serviceTask","Capturar PDF da caixa dedicada",cx(1),Y["L_ia"],"L_ia",AUTO,"Automação: lê a caixa precos@, guarda o PDF, identifica fornecedor e número da tabela, abre um registro com prazo.")
a("A2","serviceTask","Classificar páginas (texto, escaneada, layout)",cx(2),Y["L_ia"],"L_ia",AUTO,"Regra: página sem texto vira imagem; layout conhecido usa parser; layout novo vai para o modelo com visão.")
a("A3","serviceTask","Extrair linhas (parser ou LLM com visão)",cx(3),Y["L_ia"],"L_ia",AUTO,"IA: modelo multimodal lê a página como imagem e devolve JSON (código, produto, variação, preço, confiança, página).")
a("A4","serviceTask","Normalizar e aplicar errata e promoções",cx(4),Y["L_ia"],"L_ia",AUTO,"Converte 12.950,00 em número; trata 'sob consulta' e '—'; aplica correções que o próprio PDF informa, guardando o valor impresso.")
a("A5","serviceTask","Validar com regras e tabela anterior",cx(5),Y["L_ia"],"L_ia",AUTO,"Regras: ordem das grades, variação vs tabela anterior, código sem de-para, preço sem centavos, item novo ou fora de linha.")
gx=cx(6)
a("G1","exclusiveGateway","Linhas sinalizadas?",gx,Y["L_ia"],"L_ia",label=(gx+25,Y["L_ia"]+22,80,30))
a("H1","userTask","Revisar só as linhas sinalizadas (PDF ao lado)",cx(7),Y["L_rev"],"L_rev",HUM,"Humano: vê o valor, o trecho do PDF e o motivo do alerta. Corrige, confirma ou pergunta ao fornecedor.")
a("A8","serviceTask","Registrar correções (aprendizado)",cx(8),Y["L_ia"],"L_ia",AUTO,"Cada correção vira dado para ajustar regras, limites de confiança e o prompt.")
a("H2","userTask","Aprovar a tabela (resumo de variações)",cx(9),Y["L_apr"],"L_apr",HUM,"Humano: aprova a publicação vendo o resumo: quantos itens subiram, desceram, entraram e saíram.")
a("A7","serviceTask","Importar preços no ERP",cx(10),Y["L_erp"],"L_erp",AUTO,"Automação: gera o arquivo de importação ou chama a API do ERP, com vigência e histórico.")
a("End","endEvent","Preços vigentes no sistema",cx(11),Y["L_erp"],"L_erp")
flows=[("S","A1"),("A1","A2"),("A2","A3"),("A3","A4"),("A4","A5"),("A5","G1"),("G1","H1","vh_down","Sim"),("G1","H2","over","Não"),("H1","A8"),("A8","H2"),("H2","A7"),("A7","End")]
xml,ph=build("Atualização de tabelas de preço de fornecedores (proposta com IA e conferência humana)","Novo Ambiente",lanes,el,flows,cx(11)+120-POOL_X,"Process_Precos_ToBe")
open("/mnt/project-files/novo-ambiente-case/bpmn/Tabelas-Preco_TO-BE.bpmn","w",encoding="utf-8").write(xml)
open("/tmp/bpmn/tobe.xml","w").write(xml)
print(ph)
