# Adendo v4.6 — O gabarito do Santander: a revisão passou a ser dupla, e descobrimos que mandávamos pedaços de frase para a IA

> **Data: 2026-08-28.** Pedido do responsável, com um gabarito real em mãos
> (`Santander/3929 - Onboarding Especialista B1/Ajustes`, com o arquivo original,
> o relatório da revisão #55 e o arquivo ajustado): *"Teve ajuste de texto
> sobreposto. Analise, pois o sistema não pegou esses ajustes. Quero melhorar e
> treinar a revisão do sistema. Foi feita uma revisão dupla? Já quero por padrão
> que seja feita uma revisão dupla. Usuário nem terá opção de escolher."*
>
> **Zero chamada de IA paga.** Uma migração (`passadas_json`), um módulo novo
> (`services/ooxml.py`), um script de teste novo (`testar_ooxml`), o cliente
> Santander cadastrado. **21 mutações aplicadas, 21 acusadas** — e uma delas
> passou verde na primeira tentativa, por defeito da minha própria asserção.

## 1. A pergunta direta primeiro: não, não houve revisão dupla

Conferido no código antes de qualquer análise. `_executar_lotes`
([tasks.py](../../app/worker/tasks.py)) chamava a IA **uma vez por lote**, com
retentativa apenas para erro transiente (429/5xx, o M18). Não havia nada de
"dupla" em `app/`: a *execução dupla* recomendada na v2.4 nunca saiu do papel, e
o `AcaoAuditoria.REVISAO_REPROCESSAR` seguia no enum desde julho com um único
consumidor (o reconciliador do M15).

## 2. O que o gabarito mostrou

O `-revisado.pptx` da pasta **deriva do nosso pacote** — isso foi provado, não
suposto: ele contém as 62 escritas que a revisão #55 aplicou. O que a Revvo fez
**a mais**, à mão, foram **87 edições**:

| O que | Quantas |
|---|---|
| `cliente` → `Cliente` / `clientes` → `Clientes` | **85** |
| `Now Now` → `Now` — desfazendo um **erro nosso** | 1 |
| quebra de linha inserida (slide 9) | 1 |

### 2.1 As 85 são uma regra só, e ela não existia

São **117 ocorrências** de `cliente`/`clientes` no deck, e o revisor deixou
**zero** em minúscula. A regra é incondicional; nada nela depende de contexto.

O motivo de não ter sido pega não foi a IA: **a #55 rodou no projeto 1, "Curso de
Integração" do cliente "Cliente Demonstração"** — a semeadura de DEV. O Santander
existia no cadastro (id 2) com **zero projetos e zero regras**, então o material
do Santander foi revisado contra as quatro regras fictícias da demonstração. É a
segunda metade do B1 da v4.5 aparecendo em uso real: o semeador de DEV não é só
uma credencial publicada, é um catálogo falso que o trabalho real acaba usando.

**Corrigido nesta rodada** (decisão do responsável): projeto
`3929 - Onboarding Especialista B1` e a regra `cliente` → `Cliente` cadastrados
sob o cliente Santander pelos **endpoints reais do Admin com auditoria**, como
foi feito com a GOL em 2026-08-18 — não por SQL, porque cadastro por SQL nasce
sem registro de quem fez.

**Ressalva registrada, e ela é do desenho atual:** quem aplica uma regra de
estilo é a **IA**, que a recebe pelo system prompt
([prompts.py](../../app/services/prompts.py)). Não existe camada determinística
que garanta as 117 ocorrências. Um casador de *"Termo Proibido com substituto
definido"* seria isso — e não existe: a tabela `regras_estilo` tem `termo` e
`recomendacao`, **não tem coluna de substituto**. Fica como recomendação com
número: para padronização mecânica de cliente, uma camada determinística no
molde do ORT-1 vale mais que qualquer prompt.

### 2.2 O `Now Now` foi escrito por nós, no pacote do cliente

Este é o achado que muda comportamento. No slide 52:

| | texto |
|---|---|
| original | `Consulte em: Hub de Conhecimento B1 e Now` |
| **nosso pacote** | `Consulte em: Hub de Conhecimento B1 e Now Now` |
| arquivo da Revvo | `Consulte em: Hub de Conhecimento B1 e Now` (desfeito à mão) |

A causa está no XML, e não é um descuido de quem revisou:

```xml
<a:r><a:rPr lang="pt-BR" sz="1200" dirty="0">…</a:rPr>
     <a:t>Consulte em: Hub de Conhecimento B1 e </a:t></a:r>
<a:r><a:rPr lang="pt-BR" sz="1200" dirty="0" err="1">…</a:rPr>
     <a:t>Now</a:t></a:r>
```

Os dois runs têm **a mesma formatação** (`sz="1200"`, mesma cor, mesma fonte). A
única diferença é `err="1"` — a marca do **corretor ortográfico do PowerPoint**,
que não conhece "Now" e por isso o colocou num run próprio.

E a extração deste sistema manda **um run por fragmento**
([tasks.py](../../app/worker/tasks.py), `_RE_PPTX_TEXTO`). Daí a cadeia inteira:

1. a IA recebeu **só o primeiro run** e disse, com razão, que *"o trecho termina
   de forma abrupta com a conjunção 'e'"* — um falso positivo que **a nossa
   fragmentação fabricou**;
2. a sugestão foi editada à mão (RF-035b) para completar com `Now` e aceita;
3. a aplicação gravou a frase inteira sobre o **primeiro** run; o segundo
   continuava com `Now`.

### 2.3 O tamanho do problema, medido no deck

| | |
|---|---|
| parágrafos com texto | 1.068 |
| runs enviados como fragmento | **1.360** |
| pares de runs **colados** (sem quebra de linha entre eles) | **256** |
| apontamentos nascidos de um pedaço de frase | **45 de 135 (33%)** |
| taxa de rejeição — fragmento cortado | **45%** |
| taxa de rejeição — fragmento inteiro | **21%** |

E o caso mais nítido: **15 apontamentos cujo trecho era exatamente uma palavra
que o PowerPoint marcou com `err="1"`** — `carteirizados`, `carteirizada`,
`carteirizadas`, `geocarteirização`, `Superforms`, `Pronampe`, `Getpay`,
`Finimp`, `chatbot`, `UseImóvel`, `Pgto`. **11 dos 15 foram rejeitados.** Era o
corretor do PowerPoint decidindo o que a nossa IA revisava fora de contexto.

É a mesma decisão que o `.srt` tomou ao contrário, e por escrito, na Fase 1: *"a
unidade extraída é o bloco inteiro, não a linha — legenda é quebrada em duas
linhas por largura de tela, no meio da frase, e revisar meia frase daria revisão
ruim"*. PPTX e DOCX nunca receberam esse tratamento.

## 3. O "texto sobreposto": o sistema não pega, e já dizia isso

Para PPTX, `_montar_telas` devolve **lista vazia** — só o DOCX de tradução do
Storyline (que traz os prints) e o pacote publicado (renderizado) geram telas. A
#55 tinha `escopo_json = {"texto": true, "telas": true}`: **a caixa "Telas" foi
marcada, custou zero e não fez nada.** Os 135 apontamentos são 134 `Texto` + 1
`Interface`, zero `Visual`.

E a cobertura declarou isso, com a palavra exata:

> *"A aparência dos slides (alinhamento, **sobreposição**, corte de texto):
> exigiria renderizar a apresentação, o que o sistema ainda não faz."*

**Tentei um detector estático de transbordo por geometria e ele não presta.**
Acusou 155 caixas num deck de 84 slides, dominadas por falso positivo (acusa
`SEJAM BEM-VINDOS` a 160 pt), e o parágrafo do slide 9 — o único lugar onde o
revisor mexeu no fluxo do texto — **não apareceu**. Fica registrado como
resposta negativa: transbordo e sobreposição não se estimam a partir do XML,
porque dependem de métrica de fonte e de renderização.

**O caminho é renderizar**, e há uma restrição de plataforma que decide a
ferramenta: esta máquina tem PowerPoint (`Office16`) e **não** tem LibreOffice, e
a produção vai para **VM Linux (GCP)**, onde PowerPoint não existe. Portanto o
alvo é `soffice --headless --convert-to`, não automação COM do Office — que
funcionaria aqui e morreria no deploy.

**Fica em aberto, e depende do responsável:** no arquivo ajustado a Revvo **não
moveu nem redimensionou nenhuma forma** — só inseriu uma quebra de linha no slide
9. Ou seja, não há como saber por leitura de arquivo qual slide tinha o texto
sobreposto. Com o número do slide, o detector pode ser calibrado contra um caso
real em vez de contra hipótese.

## 4. A revisão dupla

Decisão do responsável entre três alternativas apresentadas: **mesmo provedor
duas vezes, unindo os apontamentos** — não dois provedores diferentes. O motivo
pesou a v4.3: a OpenAI é a única que produz `objetivo_indevido` (3 em 2
execuções), e apontamento que nasce auto-aplicável por engano é **escrito** no
pacote do cliente.

**O que a duplicação compra está medido neste projeto, não suposto:** a v3.6
mediu que **27% dos casos perdidos mudam entre execuções idênticas** (mesmo
pacote, mesmo prompt, mesmo modelo), e o controle do MED-9 variou 8,7 pontos de
recall entre duas rodadas iguais. A IA não perde sempre o mesmo erro.

- **Não é opção de quem envia.** A tela não pergunta; não há campo no
  `escopo_json`. `IA_PASSADAS_TEXTO` é a alavanca de **quem opera**, com a
  assimetria do MOD-1: ausência = 2 (o padrão da casa), valor fora da faixa 1–3
  ou não numérico **recusa a revisão antes da primeira chamada paga** — a mesma
  regra do PRO-1 para versão de prompt inexistente. Ela existe por dois motivos
  concretos: o Sonnet 5 sobe de US$ 2/10 para US$ 3/15 em 01/09/2026, e comparar
  uma passada com duas exige poder rodar as duas configurações.
- **A união colapsa a concordância EXATA** (categoria + trecho + sugestão
  normalizados, a mesma chave do `_chave_grupo`). Colapsar por
  (categoria, trecho) seria mais agressivo e erraria para o lado caro: um trecho
  longo pode ter dois erros de pontuação distintos, e o segundo desapareceria sem
  rastro. O preço da escolha — o mesmo problema descrito com outras palavras vira
  duas linhas na triagem — está declarado no campo `divergentes` do resumo.
- **Repetição dentro da MESMA passada não conta como concordância:** a IA que
  aponta o mesmo trecho duas vezes numa resposta não está confirmando nada, e
  contar isso infla a confiança com o ruído de uma passada só.
- **"Lote perdido" passou a ser perdido em TODAS as passadas.** Por isso
  `_executar_lotes` devolve agora o **conjunto** dos números de lote perdidos, e
  não uma contagem: com duas contagens de "1 perdido" é impossível distinguir
  *"o lote 3 nunca respondeu"* (parcial de verdade) de *"cada passada perdeu um
  lote diferente"* (nada ficou sem revisão). Os dois desfechos são opostos para
  quem lê o relatório, e nenhum aparece no log.
- **Lote com uma passada só não é "Parcial" — é declarado.** Ele FOI revisado,
  uma vez. Chamar de parcial afirmaria que parte do material não foi olhada, o
  que é falso; calar esconderia que ali a revisão é menos funda. Vai para a
  coluna do que não foi coberto por inteiro, com o número.
- **A segunda passada não isola o lote 1.** A primeira isola para gravar o cache
  do prompt; na segunda o cache já existe e o prefixo é byte a byte o mesmo, então
  isolar de novo custaria uma onda serial para comprar um desconto já comprado.
- **Migração `2f9513b8ad2c`: `revisoes_scorm.passadas_json`.** Nula em toda
  revisão anterior, sem preenchimento retroativo. Ela existe para o relatório
  poder **declarar** quantas vezes o texto foi olhado: sem registro, a cobertura
  teria de afirmar a constante *"sempre duas"* e passaria a mentir no dia em que
  alguém operasse com uma passada. Reversibilidade provada numa cópia (36
  revisões, 2.017 apontamentos e 366 logs preservados nos dois sentidos).

### 4.1 O que a revisão dupla custa, e o limite de tempo que ela consumiu

A #55 custou **US$ 1,0204** em uma passada; em duas, ~US$ 2. O gasto é
proporcional e foi aceito na decisão.

O efeito menos óbvio é no **tempo**, e ele obrigou a revisitar o M16. Aquele
bloco calibrou o soft time limit *"acima da tarefa legítima mais longa medida
(~55 min) com folga de ~2x"*. Com cada lote indo duas vezes à IA, a revisão mais
longa conhecida (a **#43, 55,7 min**) passa a ~**111 min**, e um soft de 2 h
deixaria 8 minutos de margem. Os três números subiram uma hora, mantendo a ordem
invariante:

```
soft (3 h)  <  hard (3 h 10)  <  visibility (4 h)
```

A verificação do M16 **amarra o limite ao número de passadas**: subir
`_PASSADAS_TEXTO_PADRAO` sem revisitar os limites fica vermelho no teste, em vez
de ser descoberto por uma revisão morta no limite.

### 4.2 O arnês de medição foi PINADO em uma passada, de propósito

`scripts/experimento_lote.py` chama `_revisar_fragmentos` diretamente, então
herdaria o padrão novo em silêncio. **Isso invalidaria toda a série de
baselines** — v3.5, v3.6 (MED-8/MED-9), a `BASELINE-PROMPT-V1` e a Etapa 8 da
v4.3 foram medidas com **uma** passada. Cada execução passaria a custar o dobro e
a comparação com aqueles números ficaria inválida **sem aviso**, que é exatamente
a armadilha que a regra do controle (*"comparação só vale dentro da mesma
rodada"*) existe para evitar.

Então: o padrão do arnês é **1**, o resultado **declara** `passadas`, e há
`--passadas 1,2` como dimensão nova — a **mais interna** do laço, porque comparar
uma passada com duas é tão sensível ao ruído de rodada quanto comparar prompts, e
o que reduz esse ruído é as duas configurações rodarem adjacentes no tempo. A
chave de configuração de **uma** passada sai idêntica à de antes, para quem
compara rodadas não precisar de tradutor.

## 5. A fusão de runs (`app/services/ooxml.py`)

O conserto da causa raiz da §2.2. Funde **apenas** runs que são vizinhos
imediatos no mesmo parágrafo e cuja formatação é byte a byte idêntica depois de
remover os atributos que **não são formatação**: `err`, `dirty`, `smtClean`,
`smtId`, `noProof` e os `w:rsid*` do Word — marcas de corretor e de
autossalvamento.

**Medido nos 84 slides do deck real:**

| | |
|---|---|
| slides alterados | 35 de 84 |
| runs (`<a:t>`) | **1.360 → 1.202** (158 fusões) |
| redução dos fragmentos enviados à IA | **−11,6%** |
| texto do parágrafo | **byte a byte idêntico** |
| XML válido, idempotente, texto por parágrafo na mesma ordem | sim |
| problemas | **nenhum** |

E o parágrafo do slide 52 virou **um run só, com a frase inteira** — o `Now Now`
deixa de ser possível pela raiz, não por remendo.

**O que a fusão recusa fazer** (é onde mora o risco, e por isso mais da metade
das 29 verificações confere isso):

- runs separados por **qualquer coisa** — `<a:br/>`, `<a:fld>`, um run vazio:
  colar textos que o Office renderiza em linhas diferentes inventaria um texto
  que ninguém vê;
- runs com formatação de verdade diferente — negrito, corpo, cor, fonte,
  **hiperlink** (o `<a:hlinkClick>` vive dentro do `rPr`, então entra na
  assinatura). **115 dos 256 pares (45%) são deste caso**, e fundi-los apagaria
  a ênfase do meio da frase;
- runs que contêm qualquer coisa além de `rPr` + **um** `<t>` — no Word um
  `<w:r>` pode conter `<w:br/>`, `<w:tab/>`, `<w:drawing>`, e a **ordem** dos
  filhos é o que desenha o parágrafo;
- e o `xml:space="preserve"` é **propagado** de qualquer run fundido: sem ele o
  Word comeria o espaço da borda e duas palavras virariam uma.

### 5.1 Por que reescrever o arquivo, e o preço declarado

A âncora deste sistema é um intervalo de **bytes** dentro de um `<t>`. Um
fragmento que atravessasse dois runs teria de ancorar sobre a marcação entre eles
(`</a:t></a:r><a:r>…<a:t>`), e escrever ali destruiria o XML. Fundir os runs **no
arquivo** mantém o modelo de ancoragem intacto — a peça deste sistema com o maior
custo de erro — e faz o fragmento coincidir com o que está no arquivo, que é a
condição para a aplicação acertar o lugar.

O preço está declarado: o PPTX que o cliente baixa tem os runs fundidos mesmo
onde nenhuma correção foi aplicada. É a mesma operação que o próprio PowerPoint
faz ao editar texto, o texto não muda e a formatação não muda — mas é mudança de
estrutura, e por isso está escrita no módulo em vez de acontecer em silêncio.

### 5.2 O defeito que eu quase entreguei, e onde a fusão tem de ficar

A primeira versão fundia dentro de `_extrair_de_pptx_slide`, ou seja, na
extração do **texto** — que só o caminho da **revisão** percorre. Estava errado,
e a suíte inteira ficava verde: 41 de 41 scripts, 1.926 verificações.

`pacote.gerar` **reextrai o zip original numa pasta de trabalho nova** antes de
aplicar os ajustes (`extrair=_validar_e_extrair_pacote`). O arquivo que recebe a
escrita seria, portanto, o **não fundido** — e todo intervalo de âncora depois da
primeira fusão estaria deslocado pelos bytes que a fusão removeu. O sintoma
apareceria como *"aceitei os ajustes e não veio nada no arquivo"*, que é
exatamente a família de 2026-08-02, ou pior: escrita no meio da marcação.

A fusão passou para `_validar_e_extrair_pacote`, o ponto que os **dois** caminhos
usam. Aí a idempotência deixa de ser uma propriedade elegante e passa a ser a
condição de correção: reextrair e fundir de novo tem de produzir **bytes
idênticos** aos que a revisão ancorou. A §4 do `testar_ooxml` extrai o mesmo
pacote **duas vezes**, compara os bytes e confere o intervalo da âncora na pasta
da aplicação; a mutação que devolve a fusão para a extração de texto é acusada em
três verificações.

**A lição é sobre onde eu procurei.** Eu tinha testado a âncora — mas contra o
arquivo da própria extração, que era o único que a fusão tocava. A pergunta que
faltava não era *"a âncora aponta para o texto certo?"*, era *"quem mais abre
este arquivo, e ele vê a mesma coisa?"*.

**Correção a uma afirmação que este adendo fez errada antes de ser conferida:**
escrevi que a fusão *"não cobre o DOCX de exportação de tradução do Storyline"*.
Cobre. O formato detectado para aquele arquivo é `docx`, então
`_normalizar_runs_da_pasta` funde os runs de `word/document.xml` do mesmo jeito
— o que muda é só qual extrator lê o resultado depois. E é seguro pelo mesmo
motivo do resto: `_extrair_de_traducao_storyline` ancora com **o mesmo intervalo
de bytes** naquele arquivo (`ancora_span` sobre `_ler_para_ancora`), e a
byte-identidade da reextração provada na §4 vale para a pasta inteira, não para
um arquivo escolhido. O efeito colateral é bem-vindo: a coluna `Translation`
também deixa de chegar à IA partida em pedaços.

O que **não** é coberto é outra coisa: a fusão só alcança `ppt/slides/slideN.xml`
e `word/document.xml`. Notas de slide (`notesSlideN.xml`), cabeçalho e rodapé do
Word não passam por ela — e também não são extraídos hoje, então não há
divergência; se um extrator novo alcançar esses arquivos, a lista de alvos tem de
crescer junto.

## 6. As três lições de método desta rodada

**(1) Mutação que passa verde por asserção fraca.** A verificação nova do M16
exigia `soft > passadas × 56 min` — e ficou **verde** com o soft de volta em 2 h,
porque 7.200 s são maiores que 6.720 s. O critério do M16 nunca foi "ficar
acima": era *"acima com folga"*. A asserção passou a reproduzir o critério
(`× 1,5`), e a mutação foi reaplicada e acusada. Décima-terceira aparição da
família *"verificação que afirma mais do que sabe"* — e a enésima em que o
tropeço é de quem mede.

**(2) Verifiquei a âncora contra o único arquivo que eu havia tocado.** É a
§5.2: a fusão no lugar errado passava por 1.926 verificações porque eu havia
testado a âncora contra o arquivo da extração da revisão, e não contra o da
pasta de trabalho da aplicação. *Toda verificação precisa provar que verificou* —
e aqui o que faltava provar era **quem mais abre o arquivo**.

**(2b) E afirmei, no próprio adendo, que a fusão não cobria o DOCX de tradução —
sem conferir.** Cobre: o formato daquele arquivo é `docx`. Corrigido na §5.1. É a
mesma forma das duas anteriores: **afirmar sobre o comportamento sem ir ver**, e
foi a terceira vez nesta rodada.

**(3) O meu primeiro levantamento inventou dois erros que não existiam.** Ao
medir a fragmentação, concluí que o deck tinha espaços faltando
(`deCLIENTESCOM`, `shareof wallet`). Não tinha: eram `<a:br/>` — quebras de
linha que o meu regex de `<a:t>` não capturava, então eu concatenava linhas
diferentes. Os números da §2.3 são os da medição corrigida. A regra que fica:
**ao ler OOXML, quebra de linha é conteúdo**; ignorá-la não perde informação
neutra, ela **fabrica** texto que não existe — exatamente o defeito que a fusão
recusa cometer.

## 7. Números

| | antes | depois |
|---|---|---|
| `testar_falhas` | 168 | **218** |
| `testar_e2e` | 127 | **139** |
| `testar_ooxml` | — | **36** (novo) |
| mutações aplicadas / acusadas | — | **21 / 21** |
| migração | `b53507dd5827` | **`2f9513b8ad2c`** |

## 8. Fica em aberto

- **Qual slide tinha o texto sobreposto** (§3) — sem isso o detector visual de
  PPTX não tem caso real para calibrar.
- **Renderização de PPTX por LibreOffice headless**, que é o que destrava
  sobreposição, alinhamento e corte de texto para o formato mais usado pelos
  clientes. Depende de `soffice` na VM.
- **Camada determinística para "Termo Proibido com substituto"** (§2.1): hoje a
  padronização de cliente depende de a IA lembrar. São 117 ocorrências num único
  material, e a GOL tem 33 regras da mesma natureza.
- **Medir a revisão dupla contra o gabarito** (`--passadas 1,2`, mesma rodada,
  com controle): o ganho está fundamentado na v3.6, mas **não foi medido nesta
  configuração**. Custa chamada paga e depende de autorização.
