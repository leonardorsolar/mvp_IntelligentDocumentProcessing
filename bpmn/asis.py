import sys; sys.path.insert(0,'/tmp/bpmn')
from lib import *
lanes=[("L_for","Fornecedor",120),("L_com","Compras",150),("L_cad","Cadastro (quem digita)",150),("L_conf","Conferência / precificação",150),("L_erp","ERP (sistema de preços)",120)]
Y={"L_for":80,"L_com":215,"L_cad":365,"L_conf":515,"L_erp":650}
el=[];d={}
def a(*args,**kw):
    e=E(*args,**kw); el.append(e); d[e.id]=e
a("S","startEvent","Nova tabela publicada",cx(0),Y["L_for"],"L_for")
a("T1","task","Enviar tabela em PDF por e-mail",cx(1),Y["L_for"],"L_for",None,"Cada fornecedor usa um layout próprio; alguns PDFs são escaneados.")
a("T2","task","Receber e-mail e repassar ao cadastro",cx(2),Y["L_com"],"L_com",WARN,"Dor provável: a caixa de e-mail funciona como fila, sem controle de prazo nem de status.")
a("T3","task","Abrir PDF e entender o layout",cx(3),Y["L_cad"],"L_cad",PAIN,"Dor: cada fornecedor num formato; grades de tecido, listas com pontilhado, páginas escaneadas.")
a("T4","task","Ler condições, errata e promoções",cx(4),Y["L_cad"],"L_cad",PAIN,"Dor: regras que mudam o preço ficam no rodapé ou em outra página (errata, promoção com prazo, sai de linha).")
a("T5","task","Achar o produto no ERP (código do fornecedor x interno)",cx(5),Y["L_cad"],"L_cad",WARN,"Dor provável: de-para de códigos feito de cabeça ou em planilha paralela.")
a("T6","task","Digitar preço por preço",cx(6),Y["L_cad"],"L_cad",PAIN,"Dor: trabalho repetitivo, sujeito a erro de digitação. Exemplo: 1.389,00 no lugar de 13.890,00.")
a("T7","task","Conferir digitado x PDF",cx(7),Y["L_conf"],"L_conf",WARN,"Dor provável: conferência linha a linha, lenta, sem foco no que é arriscado.")
gx=cx(8)
a("G1","exclusiveGateway","Resultado?",gx,Y["L_conf"],"L_conf",label=(gx-35,Y["L_conf"]+28,70,20))
a("T8","task","Corrigir digitação",cx(7),Y["L_cad"],"L_cad")
a("T9","task","Tirar dúvida com o fornecedor",cx(9),Y["L_com"],"L_com",WARN,"Dor provável: preço estranho ou 'sob consulta' trava a tabela até o fornecedor responder.")
a("T10","task","Atualizar tabela de preços",cx(10),Y["L_erp"],"L_erp")
a("End","endEvent","Preços vigentes no sistema",cx(11),Y["L_erp"],"L_erp")
flows=[("S","T1"),("T1","T2"),("T2","T3"),("T3","T4"),("T4","T5"),("T5","T6"),("T6","T7"),("T7","G1"),
("G1","T8","up_left","Erro de digitação"),("T8","T7","v"),("G1","T9","hv_up","Dúvida no PDF"),("T9","T8","hl_down"),("G1","T10","vh_down","OK"),("T10","End")]

xml,ph=build("Atualização de tabelas de preço de fornecedores (como é hoje, hipótese)","Novo Ambiente",lanes,el,flows,cx(11)+120-POOL_X,"Process_Precos_AsIs")
import os
os.makedirs("/mnt/project-files/novo-ambiente-case/bpmn",exist_ok=True)
open("/mnt/project-files/novo-ambiente-case/bpmn/Tabelas-Preco_AS-IS.bpmn","w",encoding="utf-8").write(xml)
open("/tmp/bpmn/asis.xml","w").write(xml)
print("ok",ph,cx(11)+140)
