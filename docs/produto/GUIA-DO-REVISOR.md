# Guia do revisor

Escrito em 2026-09-06, para a primeira semana de uso. Tudo aqui é medido, não
suposto — os números vêm de revisões reais deste sistema.

**Este guia ensina DECISÃO**: o que aceitar, o que rejeitar e por quê. Quem
ensina o CAMINHO pelas telas — onde clicar, o que aparece em cada passo — é o
**TUTORIAL-DO-REVISOR.pdf**, na mesma pasta. Os dois se completam e não se
repetem.

*(Revisão de 2026-09-08: as telas foram repaginadas nessa data. Os nomes de
botão e os lugares citados abaixo foram conferidos contra a interface nova; o
que mudou está marcado no próprio parágrafo.)*

---

## 1. O que o sistema faz, em uma frase

Ele lê o texto do material, aponta problemas de linguagem com justificativa, e
— **quando você aceita** — grava a correção de volta no arquivo, para você
baixar o material já ajustado.

Ele **não** avalia se o curso funciona, se o botão clica ou se o vídeo toca.
Isso é outra coisa, e não está neste produto.

---

## 2. Como triar: marque tudo, leia, desmarque o que não concorda, aceite

O fluxo desenhado para a triagem (decisão de 2026-09-08):

1. **"Selecionar visíveis"** — tudo fica marcado.
2. **Leia a lista.** O que você **não** concorda, **desmarque**.
3. **"Aceitar selecionados"** — aceita tudo que ficou marcado, de uma vez.

**Aceitar não é o mesmo que gravar.** O que vai para o arquivo é decidido na
hora de gerar o pacote, e depende do tipo de apontamento.

*(Desde 2026-09-08 você não precisa mais decorar a tabela abaixo: cada
apontamento traz uma **etiqueta de destino** dizendo, antes do clique, se
aceitar significa "entra no arquivo" ou "correção manual". A tabela continua
aqui porque explica o porquê — a etiqueta diz o quê.)*

| Tipo | Aceito no lote? | Vai para o arquivo? |
|---|---|---|
| Regra do cliente com termo cadastrado; regra do Acordo Ortográfico | sim | **sim** |
| Ortografia, gramática, pontuação, terminologia vindas da IA | sim | **sim** |
| Clareza, tom, fluidez, coerência, repetição, sintaxe, qualidade instrucional | sim | **não** — ficam em "não aplicados — corrigir manualmente", com o motivo |
| Sem âncora (mesmo trecho repetido no mesmo slide) | sim | **não** — você corrige à mão |

**O risco que isso traz, dito com todas as letras:** uma correção objetiva
**errada** da IA entra no arquivo se você não a desmarcar. Aconteceu em
2026-09-06 (`tecnês → tecniquês`, gíria trocada por gíria). Por isso os passos
2 e a §4 (abrir o arquivo entregue) não são opcionais.

*(Até 2026-09-08 o lote recusava as correções da IA e exigia um clique por item;
o responsável decidiu trocar essa proteção pela leitura antes de aceitar.)*

**Mas não é um clique por ocorrência.** A caixa **"Agrupar repetições"** (ligada
por padrão, na barra de filtros) junta as ocorrências idênticas numa linha só — na primeira revisão
real, 228 linhas viraram 109 — e **um Aceitar decide todas as ocorrências
daquele texto**. Se você vê o mesmo trecho dez vezes, a caixa está desligada.

**Os números que você vai ver, e o que cada um é:**

| Onde | Exemplo | Significa |
|---|---|---|
| Cabeçalho | "228 apontamentos" | ocorrências no arquivo (com repetições) |
| Depois do lote | "194 não foram aceitos em lote" | continuam **pendentes**; você decide um a um ou por grupo |
| Painel "Decisão e entrega" | "Aceitos 85 · Entram no arquivo 66" | 85 você aceitou; 66 o sistema sabe onde escrever; os 19 restantes aparecem em "Não aplicados — corrigir à mão", agrupados por motivo |
| Motivo "sem âncora" | — | o mesmo trecho aparece mais de uma vez no **mesmo** slide e o sistema não sabe qual corrigir; você corrige à mão |

Um apontamento **pendente não vai para o arquivo**. Se você quer que entre,
ele precisa estar **Aceito**.

---

## 3. Dois apontamentos no mesmo trecho: aceite um só

Acontece de verdade — em **4 de 39** ajustes numa revisão real (10%). A IA
sugere reescrever a frase inteira **e** o corretor determinístico sugere trocar
uma palavra dentro dela. São instruções incompatíveis.

Se você aceitar as duas, **nada quebra**: o sistema aplica uma e devolve a
outra dizendo *"outro ajuste aprovado altera o mesmo trecho deste arquivo;
aplicar os dois escreveria um sobre o outro — escolha um dos dois e rejeite o
outro"*.

Mas quem escolhe é a ordem, não você — **vence o ajuste mais estreito**. Num
caso real o arquivo recebeu `gifs` em vez do `GIFs` com vírgula e ponto final
que o ajuste maior traria. **Se os dois aparecerem, prefira decidir você:**
aceite o que corrige mais e rejeite o outro.

---

## 4. "Auto-aplicável" não quer dizer "conferido"

Quer dizer *"o sistema sabe onde escrever isto com segurança"*. Não quer dizer
que a sugestão está certa.

**Caso real de 2026-09-06:** o sistema trocou `tecnês` por `tecniquês` no
arquivo do cliente, classificando como Ortografia. As duas são gírias, nenhuma
está em dicionário, e qual é "a certa" é julgamento — não ortografia.

**Por isso: abra o arquivo entregue e leia as mudanças antes de mandar ao
cliente.** É a única etapa que pega esse tipo de erro, e ela leva minutos.

---

## 4b. Apontamento que não propõe correção: rejeite, não aceite

Alguns apontamentos vêm **sem sugestão** — só a suspeita ("palavra fora do
dicionário", por exemplo). **Aceitar não muda nada no arquivo**, porque não há
o que escrever; só registra que você concordou com a suspeita. Se ela está
errada (um nome de pessoa, um termo do cliente), **Rejeitar** é a decisão
certa: é o que diz ao sistema "isto não é erro".

Desde 2026-09-07 o dicionário deixou de gerar esse tipo de apontamento — na
primeira revisão real ele apontou o nome de uma pessoa da equipe, e cadastrar
nomes próprios como regra não é caminho. Ele continua atuando por baixo: quando
a IA quer "corrigir" uma palavra que existe no dicionário, a correção perde a
aplicação automática e espera sua decisão.

## 5. Leia a faixa de cobertura antes da lista

Logo abaixo do nome do arquivo há três blocos — **Texto**, **Visual** e
**Parecer** — dizendo, em cada um, **se aquilo foi analisado, não foi, ou não
estava disponível**, com o motivo. "Ver detalhes" abre a lista completa do que
entrou e do que ficou de fora. Ele existe porque a leitura mais cara que este
sistema pode induzir é *"não apareceu nada, então está bom"*.

*(Até 2026-09-08 isto era um quadro único acima da tabela; virou faixa de três
blocos com a repaginação, e passou a distinguir "não analisado" de
"indisponível" — que não são a mesma coisa.)*

Dois exemplos de coisa que ele declara:

- **PPTX não tem análise gráfica.** Marcar a caixa "Telas" num PPTX não produz
  nada — o sistema não renderiza a apresentação. Alinhamento, sobreposição e
  corte de texto **não são vistos**.
- **Roteiro:** instruções de produção (`Nº Tela:`, `DG, usar uma foto...`) são
  descartadas antes da revisão, de propósito, e o quadro diz **quantas** saíram,
  com exemplos.

**Ausência de achado não é aprovação.** Se a seção diz que algo não foi
revisado, aquilo continua por conferir.

---

## 6. Prazos: 24 horas

O relatório e o material ficam disponíveis por **24 horas**. Depois disso são
apagados — é política de tratamento de dado de cliente, não limitação técnica.

**Baixe o pacote ajustado no mesmo dia.** Se o prazo passar, a revisão precisa
ser refeita, e refazer custa uma revisão paga nova.

A **Visão geral** (a tela em que você cai ao entrar) lista o que espera decisão
sua, com o prazo de cada revisão e quantos apontamentos faltam triar. A tela
**Revisar** traz a mesma lista, só das concluídas. É por ali que se volta a uma
revisão interrompida, sem refazer.

*(Até 2026-09-08 essa lista ficava embaixo da tela de envio.)*

---

## 7. Antes de enviar um material

1. **Escolha o cliente e o projeto certos — e, se o projeto não existe, crie.**
   Em **Nova revisão** são **dois campos**: escolha o **Cliente** primeiro, e o
   campo **Projeto** passa a mostrar só os projetos daquele cliente aos quais
   você tem acesso. Se ele disser "Nenhum projeto seu neste cliente", logo
   abaixo há **"Não está na lista? Criar
   projeto"**: escolha o cliente no menu ou digite um cliente novo, dê nome ao
   projeto (o curso, a trilha ou a frente de trabalho) e ele já aparece
   selecionado. **Você fica responsável pelo que criou** — a auditoria registra
   seu nome. Só o Admin renomeia ou desativa; isso é de propósito, porque
   desativar um cliente some com o trabalho de todo mundo. (Desde 2026-09-07;
   antes só o Admin criava.) Por que o cliente certo importa: em 2026-08-28 uma
   revisão real rodou no projeto "Cliente Demonstração" porque o cliente
   verdadeiro estava cadastrado sem projeto — e o resultado foi revisado **sem
   as regras dele**.
2. **Para receber o arquivo corrigido de volta, mande PPTX, DOCX, SRT ou SCORM
   (`.zip` com `imsmanifest.xml`).** Um `.zip` publicado para web sem manifesto
   gera **apenas relatório**: não há pacote corrigido para baixar.
3. **Marque só o que precisa.** Cada caixa tem custo, e ele aparece ao lado.
4. **Confira as regras do projeto — e acrescente as que faltarem.** Com o
   projeto escolhido aparece **"Regras deste projeto"**. Ali estão as regras de
   escrita que vão para a IA: as do projeto, as do cliente e os padrões da
   casa. Você **cria e desativa as do projeto**; as do cliente e da casa são só
   leitura, mantidas pelo Admin. Uma regra criada agora vale a partir da
   **próxima** revisão — não muda a que já rodou. (Desde 2026-09-08; antes era
   preciso pedir ao Admin, e por isso a §7.1 acima só falava em escolher o
   cliente certo.)

---

## 7b. Lista longa: existe um modo de fila

Na tela de triagem, o botão **"Modo fila"** mostra um apontamento por vez,
grande, com o trecho em volta, e decide por tecla: `A` aceita, `R` rejeita, `E`
edita, as setas andam e `Esc` volta à lista. É opcional e não muda nenhuma
regra — só o jeito de percorrer. (Desde 2026-09-08. Ainda não foi medido se
acelera de fato; se você usar, vale dizer se ajudou.)

---

## 8. Quando algo parecer errado

- **A revisão parou de andar:** a tela avisa "possivelmente travada" após 5
  minutos de silêncio. Pode voltar sozinha; se passar de 45 minutos, encerra.
- **"Concluído Parcial":** parte do material não pôde ser revisada, e **o
  motivo aparece no quadro de cobertura**. O relatório vale, mas não cobre tudo.
- **Falha com mensagem técnica:** copie a mensagem. Ela é específica de
  propósito (crédito, chave, limite, arquivo) e diz o que houve — não a
  descarte como "deu erro".

---

## 9. Sua senha é sua

O botão **"Minha senha"** troca a sua senha — pede a atual e a nova. Ele está
no menu do seu perfil: clique no **círculo com as suas iniciais**, no canto
superior direito. *(Até 2026-09-08 era um botão solto na barra do topo.)* O Admin define só a **senha inicial**; troque-a no primeiro
acesso. Trocar a senha encerra as suas outras sessões abertas (a atual
continua), então se alguém estiver usando o seu acesso, ele cai ali.

Se você esqueceu a senha, aí sim é o Admin que redefine.

*(Correção de 2026-09-06: a primeira versão deste guia dizia que trocar a
própria senha não existia. Existe desde 2026-09-01.)*

## 10. O que este guia não cobre

Revogação de **um** acesso específico sem derrubar as demais sessões da mesma
pessoa: em 2026-09-06 a alavanca é "derrubar sessões", que encerra todas. Está na
fila e a decisão é de quem opera o sistema.
