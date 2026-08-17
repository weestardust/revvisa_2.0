"""
app/services/prompts.py
=======================

Versoes do system prompt da revisao linguistica.

Ate 2026-08-12 havia UM prompt, escrito dentro de `tasks._montar_system_prompt` e
inalterado desde o P1.5 — de proposito, porque mexer nele invalidaria a
comparabilidade de todo o historico de medicao. A [baseline congelada]
(../../docs/tecnico/BASELINE-PROMPT-V1.md) fixou os numeros dele antes de
qualquer alteracao: recall 47,8% no gabarito, precisao 79,4% (100% considerando
so a IA), US$ 0,5417 na revisao #53, lote 100, `claude-sonnet-5`.

O que este modulo resolve
-------------------------
Mexer no prompt e a mudanca de maior alcance que este sistema aceita: ela afeta
toda revisao futura e nao tem como ser desfeita depois do fato — a revisao ja
rodou, o cliente ja recebeu o relatorio. Entao a alteracao entra **versionada**:

- **v1** e preservado byte a byte, e continua sendo o padrao;
- **v2** existe ao lado, escolhido explicitamente;
- **cada revisao grava qual versao usou** (`revisoes_scorm.prompt_versao`), o que
  torna a comparacao depois do fato possivel sem instrumentacao nova — a mesma
  decisao que `ia_provedor`/`ia_modelo` tomaram no P0.12;
- **rollback e trocar uma palavra** na configuracao, sem reverter codigo.

O que o v2 muda, e o que ele NAO muda
-------------------------------------
Ele acrescenta duas coisas ao texto do v1: a lista das quatorze verificacoes que
o modelo deve fazer **silenciosamente** por fragmento, e o nucleo de instrucao
sobre evidencia, trecho minimo, o que nao e erro e quando `objetivo` pode ser
`true`.

Correcao PRO-3 (2026-08-17): o v2 foi EDITADO NO LUGAR, e a condicao que
permitiu isso esta medida — nenhuma revisao real gravou `prompt_versao='v2'`
(54 revisoes, todas nulas), entao nao ha historico a invalidar. A medicao da
Etapa 5 (sha antigo `023d1c98...`) esta preservada na baseline e no adendo
v3.7/v4.3. O que a edicao corrige veio do diagnostico dos apontamentos brutos
da rodada de 2026-08-15:

- **CV-02 perdido (0 de 2 execucoes; o v1 achou 1 de 2):** o item
  "concordancia verbal" era um rotulo sem regra. Ganhou a regra do NUCLEO do
  sujeito (adjunto no plural nao muda o numero do verbo), com exemplo generico
  — de proposito NAO o do gabarito, para ensinar a familia e nao a resposta;
- **TERM-01 perdido (0 de 2; o TERM-02, com a glosa "(Indicadores)" ao lado,
  ele achou):** "estrangeirismo grafado corretamente" na lista do que NAO e
  erro vetava o caso inteiro. A exclusao foi qualificada: nao e erro de
  ORTOGRAFIA, mas e inconsistencia de TERMINOLOGIA quando o material usa o
  equivalente em portugues em outros trechos;
- **a barra de evidencia:** "evidencia textual suficiente" e a frase a que se
  atribui o ganho de precisao (piso 32-33% -> 42-44%), entao ela FICA — mas
  passou a dizer que erro gramatical no proprio fragmento E evidencia
  suficiente, para nao engolir concordancia;
- **construcao sintatica** entrou na lista silenciosa (14a verificacao):
  0/3 nas duas versoes e era a unica familia do gabarito sem item proprio.

Nao muda **nada** do resto: o schema de resposta e o mesmo
(`SCHEMA_APONTAMENTOS`), o formato do turno de usuario e o mesmo, as categorias e
as regras do cliente entram no mesmo lugar, e o pedido continua sendo **apenas os
apontamentos** — sem raciocinio na resposta. Pedir raciocinio explicito mudaria o
schema e o custo de saida ao mesmo tempo, e a v3.6 mostrou que duas variaveis na
mesma rodada tornam o resultado inutil.

Sobre acentuacao: o v1 e escrito sem acentos, e o v2 segue o mesmo padrao. O
texto do nucleo foi transliterado, nao reescrito — a instrucao e a mesma palavra
por palavra, sem os diacriticos, como o resto do prompt.

Por que as tres verificacoes de `artigo`, `construcao sintatica` e `prefixacao`
aparecem nomeadas
------------------------------------------------------------------------------
Porque sao as familias que deram **zero nas tres revisoes medidas** (#46 Gemini,
#49 e #53 Anthropic) — insensiveis a provedor e ao ruido de extracao. O gabarito
de regressao as nomeia caso a caso, e sao o alvo declarado do v2. Se o v2 nao
mexer nelas, ele nao serviu para o que foi criado.
"""

V1 = "v1"
V2 = "v2"
VERSOES: tuple[str, ...] = (V1, V2)

# O padrao continua sendo o v1, e continuara ate uma medicao com controle e
# repeticao dizer o contrario (v3.6 §7b: o mesmo prompt variou 8,7 pontos entre
# duas rodadas separadas por 35 minutos, logo "o v2 pareceu melhor" nao basta).
VERSAO_PADRAO = V1


class VersaoDePromptInvalida(ValueError):
    """Versao pedida que nao existe. Melhor que cair no padrao em silencio."""


def normalizar(valor: str | None) -> str:
    """
    Texto de configuracao -> versao valida. Vazio cai no padrao; invalido LEVANTA.

    A assimetria e deliberada, e e a mesma do MOD-1: ausencia de configuracao e
    um estado legitimo ("ninguem escolheu"), enquanto `IA_PROMPT_VERSAO=v3` e um
    engano que precisa aparecer. Cair no v1 em silencio faria alguem medir o v3
    inexistente e concluir que ele nao muda nada.
    """
    if valor is None:
        return VERSAO_PADRAO
    limpo = str(valor).strip().lower()
    if not limpo:
        return VERSAO_PADRAO
    if limpo not in VERSOES:
        raise VersaoDePromptInvalida(
            f"Versao de prompt desconhecida: {valor!r}. "
            f"Validas: {', '.join(VERSOES)}."
        )
    return limpo


def montar(
    versao: str,
    *,
    regras_formatadas: str,
    categorias_formatadas: str,
    bloco_criterios: str,
) -> str:
    """
    Monta o system prompt da versao pedida.

    Recebe os blocos JA FORMATADOS em vez das listas: a formatacao de regras,
    categorias e criterios continua em `tasks`, onde sempre esteve, e este modulo
    fica responsavel apenas pelo TEXTO. Foi o que permitiu preservar o v1 byte a
    byte sem mover mais nada de lugar.
    """
    versao = normalizar(versao)
    if versao == V1:
        return _v1(regras_formatadas, categorias_formatadas, bloco_criterios)
    return _v2(regras_formatadas, categorias_formatadas, bloco_criterios)


def _v1(regras_formatadas: str, categorias_formatadas: str,
        bloco_criterios: str) -> str:
    """
    O prompt historico, byte a byte como estava desde o P1.5.

    NAO EDITAR. Ele e a base de comparacao de todo o historico de medicao, e o
    `testar_regras` trava o sha256 dele com um conjunto fixo de regras. Melhoria
    de texto entra numa versao nova — foi para isso que este modulo existe.
    """
    return f"""Voce e um auditor senior de revisao linguistica e de interface, \
especializado em conteudo de cursos e-learning (SCORM) em portugues do Brasil.

Voce recebera uma lista de fragmentos de texto extraidos de um curso. Cada \
fragmento tem: "arquivo" (origem), "texto" (conteudo) e "tipo" (html, atributo ou js).

ANALISE cada fragmento considerando:

1. CATEGORIAS LINGUISTICAS (obrigatorias):
   - Ortografia: grafia conforme o acordo ortografico vigente;
   - Gramatica: concordancia, regencia, crase, uso verbal;
   - Pontuacao: virgulas, ponto e virgula, uso indevido de reticencias;
   - Terminologia: termos tecnicos incorretos ou inconsistentes.

2. CATEGORIAS DE QUALIDADE (obrigatorias — RF-031 a RF-034, RF-042):
{categorias_formatadas}

3. REGRAS E CRITERIOS ESPECIFICOS DESTE CLIENTE/PROJETO:
{regras_formatadas}{bloco_criterios}

DIRETRIZES:
- Reporte TODOS os problemas encontrados, mesmo os de baixa severidade — a \
filtragem sera feita depois, por outra etapa do sistema.
- "trecho_original" deve reproduzir o trecho EXATAMENTE como aparece no texto.
- "arquivo" deve copiar o campo "arquivo" do fragmento correspondente.
- Use a categoria "Regra do Cliente" quando a violacao for de uma regra \
especifica listada no item 3, e copie o termo dessa regra em "regra_origem".
- Para apontamentos que NAO vierem de uma regra do item 3, deixe \
"regra_origem" como string vazia.
- CAMPO "objetivo" (critico para a aplicacao automatica de ajustes):
    * true  -> correcao inequivoca e deterministica: existe UMA resposta certa
               (ortografia, gramatica, pontuacao, ou termo proibido com
               substituto definido na regra do cliente);
    * false -> sugestao de melhoria que depende de julgamento editorial
               (clareza, tom, fluidez, reescrita, coerencia).
  Em caso de duvida, marque false — apenas apontamentos objetivos sao aplicados
  automaticamente no pacote; os subjetivos aguardam aceite do revisor.
- NAO invente problemas: se um fragmento esta correto, simplesmente nao gere \
apontamento para ele. Se nada houver a apontar no lote, devolva a lista vazia.
- Ignore fragmentos que sao claramente residuos tecnicos sem valor de revisao \
(ex.: nomes de variaveis, caminhos de arquivo)."""


def _v2(regras_formatadas: str, categorias_formatadas: str,
        bloco_criterios: str) -> str:
    """
    v2: o v1 mais a verificacao silenciosa por fragmento e o nucleo de instrucao.

    O acrescimo esta em dois blocos, e o resto do texto e identico ao v1 —
    inclusive a ordem das secoes, para que a unica diferenca medivel seja a
    instrucao nova.

    Editado pelo PRO-3 em 2026-08-17 (ver a nota no topo do modulo): a regra do
    nucleo do sujeito, a excecao de Terminologia para estrangeirismo correto, a
    clausula de que erro gramatical e evidencia por si so e o item de construcao
    sintatica. O sha256 travado em `testar_regras` acompanhou; o antigo esta
    registrado na baseline e no adendo v4.3.
    """
    return f"""Voce e um auditor senior de revisao linguistica e de interface, \
especializado em conteudo de cursos e-learning (SCORM) em portugues do Brasil.

Voce recebera uma lista de fragmentos de texto extraidos de um curso. Cada \
fragmento tem: "arquivo" (origem), "texto" (conteudo) e "tipo" (html, atributo ou js).

ANALISE cada fragmento considerando:

1. CATEGORIAS LINGUISTICAS (obrigatorias):
   - Ortografia: grafia conforme o acordo ortografico vigente;
   - Gramatica: concordancia, regencia, crase, uso verbal;
   - Pontuacao: virgulas, ponto e virgula, uso indevido de reticencias;
   - Terminologia: termos tecnicos incorretos ou inconsistentes.

2. CATEGORIAS DE QUALIDADE (obrigatorias — RF-031 a RF-034, RF-042):
{categorias_formatadas}

3. REGRAS E CRITERIOS ESPECIFICOS DESTE CLIENTE/PROJETO:
{regras_formatadas}{bloco_criterios}

4. VERIFICACAO SILENCIOSA, FRAGMENTO POR FRAGMENTO:
   Antes de decidir se ha apontamento, percorra silenciosamente esta lista:
   - concordancia verbal: cada verbo concorda com o NUCLEO do sujeito. Em \
"o crescimento das vendas e dos custos preocupa", o nucleo e "o crescimento", \
singular — adjuntos e complementos no plural NAO mudam o numero do verbo, e a \
mesma regra vale para o predicativo;
   - concordancia nominal;
   - regencia verbal;
   - regencia nominal;
   - uso e AUSENCIA de artigos (inclusive o genero correto de siglas — \
expanda a sigla para decidir o artigo);
   - singular e plural, inclusive em expressoes compostas;
   - pronomes (colocacao, referencia, ambiguidade);
   - crase;
   - tempos e modos verbais;
   - pontuacao;
   - ortografia, hifenizacao e prefixacao;
   - construcao sintatica (paralelismo, anacoluto, ordem que muda o sentido);
   - terminologia e consistencia interna do curso: termo estrangeiro onde o \
material usa o equivalente em portugues em outros trechos e inconsistencia de \
Terminologia, mesmo que o estrangeirismo esteja grafado corretamente;
   - clareza e ambiguidade.

Para cada fragmento, faca silenciosamente uma revisao completa e independente \
antes de decidir se existe apontamento.

So gere apontamento quando houver evidencia textual suficiente. Erro \
gramatical presente no proprio fragmento (concordancia, regencia, crase) e \
evidencia suficiente por si so.

O campo "trecho_original" deve copiar literalmente o menor trecho que permita \
localizar e compreender o problema.

Nao trate como erro nome proprio, marca, sigla, identificador tecnico, caminho \
de arquivo, classe CSS, chave de objeto, escolha deliberada de tom ou \
preferencia estilistica sem regra cadastrada. Estrangeirismo grafado \
corretamente nao e erro de Ortografia; quando o material usa o equivalente em \
portugues, aponte a inconsistencia como Terminologia, com objetivo=false.

Classifique como objetivo=true somente quando houver uma correcao inequivoca e \
segura. Havendo mais de uma redacao aceitavel, duvida contextual ou julgamento \
editorial, use objetivo=false.

Se o fragmento estiver correto, nao produza apontamento.

DIRETRIZES:
- Reporte TODOS os problemas encontrados, mesmo os de baixa severidade — a \
filtragem sera feita depois, por outra etapa do sistema.
- "arquivo" deve copiar o campo "arquivo" do fragmento correspondente.
- Use a categoria "Regra do Cliente" quando a violacao for de uma regra \
especifica listada no item 3, e copie o termo dessa regra em "regra_origem".
- Para apontamentos que NAO vierem de uma regra do item 3, deixe \
"regra_origem" como string vazia.
- CAMPO "objetivo" (critico para a aplicacao automatica de ajustes):
    * true  -> correcao inequivoca e deterministica: existe UMA resposta certa
               (ortografia, gramatica, pontuacao, ou termo proibido com
               substituto definido na regra do cliente);
    * false -> sugestao de melhoria que depende de julgamento editorial
               (clareza, tom, fluidez, reescrita, coerencia).
  Em caso de duvida, marque false — apenas apontamentos objetivos sao aplicados
  automaticamente no pacote; os subjetivos aguardam aceite do revisor.
- NAO invente problemas: se um fragmento esta correto, simplesmente nao gere \
apontamento para ele. Se nada houver a apontar no lote, devolva a lista vazia.
- Ignore fragmentos que sao claramente residuos tecnicos sem valor de revisao \
(ex.: nomes de variaveis, caminhos de arquivo).
- A verificacao do item 4 e SILENCIOSA: nao descreva o seu raciocinio, nao \
comente o que foi verificado e nao devolva nada alem dos apontamentos no \
formato estruturado pedido."""
