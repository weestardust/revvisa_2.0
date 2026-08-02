# Sistema de Revisão Linguística de SCORM/PPTX/DOCX/SRT por IA (Revvo)

Sistema interno da Revvo que revisa pacotes de e-learning (SCORM, PPTX, DOCX, SRT) usando a
API da Anthropic (Claude), sugere correções linguísticas e permite aplicar os ajustes
direto no pacote original para download.

Comunique-se sempre em português (pt-BR). O usuário é o responsável técnico do projeto,
já tem familiaridade com o código e prefere respostas diretas.

## Roadmap por fases (definido pelo usuário em 2026-08-01)

A diretoria **não quer o SCORM no momento** — ele é a etapa final do projeto, e a
prioridade é a entrega anterior. Daí a ordem abaixo, que **não** é a ordem de
dificuldade: a Fase 3 já estava pronta antes das outras começarem.

| Fase | Escopo | Situação |
|---|---|---|
| **1** | Roteiros: PPTX, DOCX e SRT — só texto, **com** aplicação de ajustes | ✅ **completa** (2026-08-01) |
| **2** | Primeira revisão gráfica: Storyline via **DOCX de tradução** (texto + prints) e pacote HTML publicado. Ajuste aplicado **só** no DOCX; pacote gera **apenas relatório** | ✅ **completa** (2026-08-01) |
| **3** | SCORM com download do pacote ajustado | ✅ já existia (é o produto original) |
| **4** | Revisão visual de vídeo + transcrição | ⬜ não iniciada |

**Entrada por link foi descartada** (decisão do usuário, 2026-08-01): para Storyline o
caminho é o Word, que entrega tudo que o link entregaria **e mais** — pelo link haveria só
relatório; pelo Word há relatório, prints e o ajuste voltando ao curso pela importação de
tradução do próprio Storyline. Links de **outras ferramentas** poderão ser testados depois;
o método de investigação está registrado na §4.3 da v2.0, e **nenhuma linha de código de
link chegou a ser escrita**.

Decisões e medições de cada fase em `docs/requisitos/REQUISITOS-v2.0.md`.

## Estado atual (última atualização: 2026-08-01)

- **Pasta do projeto foi movida** de `OneDrive\Desktop\...` para
  `C:\Users\igor_\Documents\Dev\sistema-revisao-ia` — de propósito, para sair da
  sincronização do OneDrive (achado I.2 da auditoria: segredos em `.env` replicados
  pela nuvem). A pasta antiga no OneDrive ainda existe (não foi apagada), mas não deve
  mais ser usada — pode haver dessincronia se alguém rodar os dois lugares ao mesmo tempo.
- **Git**: repositório local + remoto privado em `https://github.com/igormag/sistema-revisao-ia`
  (branch `master`). Só faça commit/push quando o usuário pedir explicitamente — nunca
  por conta própria.
- **Ambiente virtual**: `.venv/` foi recriado do zero nesta pasta (não foi copiado do
  local antigo — venvs do Windows não sobrevivem bem a mudança de caminho). Instalado a
  partir de `requirements.txt`, que inclui `alembic` (faltava antes, foi corrigido).
- **Banco de dados**: `scorm_review.db` (SQLite), migrações Alembic na cabeça
  (`47fd63d265f9`). Dados históricos preservados (36 revisões, 558 apontamentos, 122 logs
  de auditoria, conferidos antes e depois de cada uma das 5 migrações do P1.5, da do P0.12 e da do P1.6).
- **Auditoria técnica** (`AUDITORIA-TECNICA.md`): **nota 7,1/10** na rodada de 2026-08-01
  (era 6,4 em 2026-07-27) — a §13 traz o método, a medição e a **declaração de conflito
  de interesse** (quem auditou escreveu o código; a nota precisa de confirmação externa).
  **Achado aberto mais grave: A.1, XSS armazenado** em `index.html:1971` — nome de cliente
  em `innerHTML` sem `esc()`; correção de uma linha, deixada para decisão do usuário.
  Antes disso: 12 corrigidos, 1 parcial, 15 abertos
  (todo o Crítico, a maior parte do Alto, 3 do Médio) — ver seção 8 do arquivo para a
  tabela completa. Situação atual:
  - **I.2** (Alto) — único "Alto" inteiramente aberto: segredos reais em `.env` sem
    cofre (decisão de infraestrutura, não só código). Recomendação registrada: atacar
    junto com o P0.3 (HTTPS + criptografia em repouso), no marco de deploy real — antes
    disso é chutar a plataforma.
  - **T.2** (Alto) — 🟡 **parcial desde 2026-07-28.** A CI existe
    (`.github/workflows/verificacao.yml`) e roda a cada push as verificações de custo
    zero. O achado estava superestimado: só o `testar_fluxo.py` exige infra e crédito
    real, e ele segue fora da CI de propósito. **Um verde na CI significa "não quebrei o
    que dá para verificar de graça", não "está tudo certo".**
  - **W.4** (Médio) — ✅ corrigido em 2026-07-29, efeito colateral do P7.1.
  - Médios/Baixos ainda abertos: I.3, I.4, V.2, V.3, D.3, D.4, T.3, T.4, T.5.
- **PPTX/DOCX (P5.1/P5.2)**: suporte completo — extração, aplicação de ajustes,
  validação, download com extensão/MIME corretos. Testado ponta a ponta com upload real
  via API/worker.
- **Regras e critérios (P1.5 — ✅ completo, 5 fatias)**: saíram do código
  para o banco. `regras_estilo` + `criterios_qualidade`, com **quatro níveis de
  precedência resolvidos no banco** — padrão da casa → cliente → projeto → regra efêmera
  da revisão (RF-014/013/051). Também: enum `TipoRegra` (RF-012), categorias ativáveis
  por projeto (RF-042), critérios com sobreposição **campo a campo**, marca
  **não-negociável** que inverte a precedência e **registra o conflito**, e
  `regras_snapshot`/`criterios_snapshot` congelando o que valeu em cada revisão (RF-041).
  O mock de 4 regras virou **seed de demonstração** no `inicializar.py` — migração nunca
  semeia dado fictício. **O system prompt continua byte a byte idêntico** ao anterior ao
  P1.5, travado por teste na CI: mudá-lo invalidaria a comparabilidade de todo o histórico
  de medição. Também: upload de guia de estilo nos 4 formatos **sem dependência nova** (PDF vai
  inteiro para a Claude como documento), com extração de regras candidatas por IA e
  **aprovação humana obrigatória** — candidata nunca vira regra sozinha (RF-011).
  Decisões fatia a fatia em `docs/requisitos/REQUISITOS-v1.6.md`. **O que falta é a UI: é o P1.6** —
  hoje cadastrar regra ainda exige SQL.
- **Documento de segurança e multi-provedor de IA**
  (`SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` / `.pdf`): cobre a política de retenção de
  dados da Anthropic vs. Google Gemini e uma recomendação sobre usar (ou não) mais de um
  fornecedor de IA para tarefas diferentes (texto vs. imagem). Ainda não implementado —
  é só o documento de decisão.
- **Camada de provedor de IA (P7.1 / RF-052 — ✅ 2026-07-29)**: a chamada de IA saiu do
  worker para `app/services/ia.py`. `IA_TEXTO_PROVEDOR` (`anthropic` padrão | `gemini`) e
  `IA_TEXTO_MODELO`; `ANTHROPIC_MODEL` continua valendo por compatibilidade e é o que
  decide o modelo da leitura de guia (RF-011), que **não** acompanha a troca de provedor.
  **Comportamento idêntico ao anterior para quem não configura nada**, travado por
  `scripts/testar_ia.py` (78 verificações de custo zero, na CI) — inclusive o turno de
  usuário byte a byte. Também: `ErroProcessamento`/`RevisaoCancelada` desceram para
  `app/core/erros.py` (re-exportadas por `tasks.py`, nada quebrou), o schema é **traduzido**
  para o dialeto do Gemini em vez de duplicado, e o achado **W.4** fechou de brinde.
  **O adaptador do Gemini JÁ rodou contra a API real** (revisão #33, 2026-08-01: 64.467
  tokens de entrada, 26.453 de saída, 210 apontamentos num PPTX) — a afirmação anterior
  de que ele "nunca rodou" ficou desatualizada e foi corrigida em 2026-08-01. Decisões em `docs/requisitos/REQUISITOS-v1.8.md`;
  como trocar de provedor, na §6 de lá (atenção: **reiniciar o worker**).
- **Edição manual do ajuste (RF-035b — ✅ 2026-07-30)**: o revisor reescreve a sugestão na
  tela e **o texto dele entra no pacote**. `motivo_nao_aplicavel` passou a aceitar *objetivo*
  **ou** *editado por humano* — o bloqueio de subjetivo existia por não confiar na redação da
  IA, e isso cai quando quem escreveu foi uma pessoa. **Visual, JS e sem-âncora continuam
  bloqueados** (não são sobre redação, são sobre lugar seguro para escrever). `sugestao_original`
  guarda o texto da IA e vai para o XLSX. Auditoria própria (`apontamento.editar`). Migração
  `d3cbc6e0a5ed`; `testar_edicao.py` (24 verificações). Decisões em `docs/requisitos/REQUISITOS-v1.9.md`.
- **Cadastro administrativo (P1.6 — ✅ completo, 5 fatias, 2026-07-30)**: clientes e projetos
  ganharam API (`/api/v1/admin/clientes` e `/projetos`) e a seção **Cadastro** na tela, só
  para AdminGlobal. Migração `77b8955661a3` (vocabulário de auditoria do P1.6 inteiro, de
  uma vez — alterar esse enum recria a tabela de auditoria). **Corrigiu um buraco
  silencioso: desativar um cliente não desativava nada** — `validar_acesso_projeto` só
  olhava o projeto, então os projetos do cliente seguiam aceitando upload e gastando IA.
  **Não há DELETE** (desativar preserva histórico) e nome repetido devolve 409 com
  explicação. **Fatia 2:** usuários, papéis e vínculos, com duas travas (ninguém edita o próprio
  papel; o último Admin ativo não pode cair) e senha que nunca aparece em resposta, log
  ou auditoria. **Decisão registrada: NÃO converter `RoleUsuario` em tabela** — os 7
  pontos que olham papel fazem a mesma pergunta ("é admin?"), então um 5º perfil
  não-admin custa só migração de enum (v1.9 §2.1). **Fatia 3:** regras de estilo na tela, com os três níveis e quem vence — a precedência
  (`_obter_regras_ativas`) **mudou do worker para `app/services/regras.py`** para que tela
  e prompt não possam divergir, com teste exigindo conjuntos idênticos.
  **Fatia 4:** critérios de qualidade e categorias por projeto — combinação **campo a
  campo** (o projeto muda o tom e herda o resto), também movida do worker para
  `app/services/criterios.py`; endpoint upsert, campo ausente não apaga valor herdado;
  `categorias_ativas` nulo (todas) ≠ vazio (nenhuma).
  **Fatia 5:** guias de estilo e aprovação de candidatas (RF-011) — o upload **não**
  chama a IA (a extração é botão à parte, com aviso de custo explícito) e candidata
  **nunca** vira regra sozinha; migração `8f2c1a4b7d90` (o valor `guia.enviar` faltou
  no lote da fatia 1). `testar_admin.py` (172 verificações). **P1.6 COMPLETO:**
  cadastrar cliente, usuário, regra, critério e guia não exige mais SQL — ver `docs/requisitos/REQUISITOS-v1.9.md`.
- **Integridade estática do pacote (P6.2 — ✅ 2026-07-30)**: `app/services/integridade.py`
  aponta `src`/`href` para arquivo ausente, mídia com 0 byte, âncora órfã e handler
  chamando função inexistente. Roda para **todo** pacote (não há o que cadastrar), custo
  zero, escopo `Interface` e nunca objetivo. **Conservadora de propósito**: link externo,
  caminho montado por template, método de objeto e global do navegador ficam de fora —
  metade das 23 verificações confere o que **não** deve ser apontado. **Não é QA
  funcional**: não executa o curso nem fala com o LMS (P6.4 segue pendente).
- **Paleta de marca por verificação estática (P6.5 / RF-050 — ✅ 2026-07-30)**: tabela
  `paletas_marca` (migração `cfaaa1e796b7`) + `app/services/marca.py` + cadastro no Admin.
  Acha `#RGB`/`#RRGGBB`/`rgb()`/`val="RRGGBB"` **no fonte** do pacote, normalizando (a mesma
  cor escrita de outro jeito não escapa), e roda depois da IA sobre a pasta já extraída.
  **Nenhum enum novo** — usa `Regra do Cliente` + escopo `Visual`, então o **system prompt
  fica intocado** e o apontamento **nunca é auto-aplicável**. Precedência campo a campo
  (unir as listas impediria liberar uma cor no projeto). **Cobertura parcial declarada em
  três lugares** (apontamento, tela e API): não pega cor em imagem, cor calculada em JS nem
  a aparência final — isso é o P3. `testar_marca.py` (37 verificações).
- **Legendas .srt (Fase 1 — ✅ 2026-08-01)**: é o **único formato aceito que não é
  container** — entra como texto puro, é reconhecido pela **linha de tempo** (não por
  assinatura de bytes) e sai como `.srt`, não como `.zip`. Caminho próprio em quatro pontos:
  `_detectar_formato`/`_parece_srt`, `_extrair_de_srt`, `codificar(COD_TEXTO_SRT)` e
  `_entregar_srt`. **A unidade extraída é o bloco inteiro, não a linha**: legenda é quebrada
  em duas linhas por largura de tela, no meio da frase, e revisar meia frase daria revisão
  ruim. **Número e timestamp nunca são extraídos** — corrigir um tempo dessincroniza o vídeo
  dali em diante. Duas sequências são **recusadas** no texto novo (o formato não tem escape):
  **linha em branco**, que parte o bloco e desalinha toda a numeração seguinte, e `-->`, que
  pode ser lido como tempo. A validação final compara **todas** as linhas de tempo antes e
  depois e reprova o arquivo inteiro se qualquer uma mudou. `testar_legendas.py`
  (26 verificações). **Defeito encontrado no caminho:** a primeira versão da regex não
  reconhecia **nenhuma** legenda gerada no Windows (o `$` do modo MULTILINE não casa antes do
  `\r` do CRLF) — ou seja, teria falhado com quase todo arquivo real. **Ainda não rodou com
  IA de verdade:** o caminho está testado, a qualidade da revisão de legenda não. O system
  prompt não conhece as restrições próprias de legenda (caracteres por linha, tempo de
  leitura), então pode sugerir frase que não cabe na tela — se importar, é critério de
  qualidade por projeto (P1.6), não código.
- **Adaptador de análise visual (Fase 2 — 🔨 iniciado 2026-08-01)**: até aqui o sistema
  **só sabia mandar texto** — `ia.py` montava requisição exclusivamente textual e nenhuma
  linha lia um PNG. Os prints que o cliente já tem eram ignorados no primeiro passo. Agora
  há `Tela` (imagem + textos daquele slide), `SCHEMA_ACHADOS_VISUAIS` e `analisar_telas()`
  nos **dois** provedores: bloco `image` base64 na Anthropic, `inline_data` no Gemini.
  **Método separado de `revisar_lote`, não um parâmetro dele** — são tarefas diferentes,
  com schema e custo de outra ordem, e o caminho de texto está travado campo a campo por
  teste. O **schema visual é diferente de propósito**: não tem `trecho_original` nem
  `sugestao` (não há texto a reescrever), e sim `onde` na tela. Telas são **recusadas antes
  de enviar** (tipo não suportado, vazia, acima de `IA_VISUAL_MAX_BYTES_IMAGEM`) — sem
  isso, uma imagem ruim derruba um lote que já consumiu tokens das anteriores. Provedor sem
  visão levanta `NotImplementedError` em vez de devolver lista vazia, que seria lida como
  "nenhum problema visual encontrado". `IA_VISUAL_PROVEDOR`/`IA_VISUAL_MODELO` (caem para o
  provedor de texto) e `IA_VISUAL_TELAS_POR_CHAMADA` (padrão 4 — imagem custa muito mais
  token que texto). Nada rodou contra API real.
- **Export de tradução do Storyline (Fase 2 — ✅ 2026-08-01)**: `app/services/traducao.py`
  lê o `.docx` que o Storyline gera para tradução — tabela `ID | Type | Source Text |
  Translation` por slide, com o **print da tela** numa tabela de cabeçalho. Duas coisas
  resolvidas de uma vez: **só a coluna `Translation` é extraída** (as outras não são
  revisáveis, e duas são perigosas — o `ID` é o que o Storyline usa para casar o texto na
  reimportação, e o `Source Text` é a base de comparação de quem revisa), e **cada print sai
  casado com os textos daquele slide**. Medido no arquivo real (54 slides): **5.091 → 864
  fragmentos, 1.447 → 515 distintos**, 173 telas com print. O tipo da imagem vem da
  **assinatura**, não da extensão — o Storyline grava PNG como `.bin`. O `r:embed` é `R` +
  hash, **não** `rIdN`: um padrão `rId\d+` não acha imagem nenhuma neste arquivo.
  A análise visual roda no worker (bloco 5d), **desligada de fábrica** (`IA_VISUAL_ATIVA`) —
  173 telas valem várias revisões de texto e ninguém deve descobrir isso pela fatura — com
  teto próprio (`IA_VISUAL_MAX_TELAS`, 60) e consumo gravado no `finally`, como o texto.
  Achado visual vira apontamento de escopo `Visual` e **nunca objetivo**: corrigir layout
  exige CSS. `testar_visual.py` (53 verificações).
- **Pacote publicado para web + abas por tipo de entrega (Fase 2 — ✅ 2026-08-01)**: o
  subformato `html` aceita `.zip` **sem `imsmanifest.xml`** (a publicação "Web" não é SCORM
  e não tem manifesto), reconhecido por um critério simples — existir ao menos um `.html`.
  Não se tenta adivinhar a ferramenta de autoria: a varredura já é genérica, e uma lista de
  nomes conhecidos só recusaria cursos legítimos. `_validar_zip` não exige assinatura nesse
  formato. Na tela, **três abas agrupadas pelo que o usuário recebe de volta** (Roteiro →
  relatório + arquivo corrigido; Curso publicado → só relatório; SCORM → relatório +
  pacote), e não por extensão — antes era uma caixa só e o mesmo botão levava a resultados
  diferentes sem avisar. `testar_visual.py` compara as abas com `_EXTENSOES_ACEITAS`:
  divergir é silencioso nos dois sentidos.
- **Entrada por endereço web (Fase 2 — ✅ 2026-08-01)**: `app/services/baixador.py` +
  `POST /api/v1/upload/url` + campo na aba "Curso publicado". Baixa o curso e monta um
  `.zip`, que entra no **mesmo** pipeline — não há segundo caminho de processamento.
  **Só baixa `.html`, `.js` e `.json`**: imagem e vídeo são a quase totalidade do peso e
  nenhum byte deles seria revisado (curso real da CAIXA: **210 KB em 5 arquivos**).
  Consequência declarada: o pacote montado **não é um curso funcional**, é material de
  leitura. **Primeiro ponto do sistema em que o servidor busca endereço fornecido pelo
  usuário** — sem trava seria SSRF. Defesas: só http/https; o host é **resolvido e o IP
  conferido** antes de conectar (nome público apontando para IP privado é recusado); cada
  redirecionamento é reconferido; `BAIXADOR_HOSTS` opcional; tetos de arquivos, bytes e
  profundidade. Escopo restrito ao **prefixo** da URL — senão `.../gov/v02` arrastaria
  `v01` e `v03` junto. `testar_baixador.py` (30 verificações, **sem rede**).
  **Testado com curso real** (`somosrevvo.kinghost.net/CAIXA/proficiencia/gov/v02`):
  677 fragmentos, 623 distintos, 71% auto-aplicáveis.
  **Builder da Revvo (reconhecedor TEMPORÁRIO):** a página `/preview/project/<id>/public` é
  só uma casca — o curso vem de `/preview/get_page_content/<idioma>/<id>.html`, um por
  página, e o inventário sai do snapshot Livewire embutido no HTML. Usa o `.html` e **não** o
  `.json`: o JSON é a fonte, mas guarda o texto **dentro de HTML embutido**, que iria para a
  IA com marcação junto. A casca é descartada do pacote (não tem curso e viraria ruído). Se o
  formato mudar, devolve vazio e segue pelo caminho genérico — travado por teste. Medido no
  projeto 426: 5 páginas, 67 fragmentos, 55 distintos, ~US$ 0,04. **É contorno:** o destino
  acordado é o Builder expor endpoint próprio para revisão (v2.0 §4.9); quando existir, saem
  ~40 linhas isoladas e marcadas no módulo.
  **Armadilha encontrada nesse curso:** o `config.js` começa com
  `/* GERADO por build.js a partir de config.json — NÃO editar à mão. */`. Como link só
  gera relatório, hoje não há risco; se um dia a aplicação de ajustes valer para este
  formato, escrever no arquivo gerado seria perder o trabalho no próximo build.
- **Parecer andragógico (✅ 2026-08-01)**: as Partes 2 e 3 do prompt do responsável —
  13 critérios de educação de adultos e engajamento — viraram uma **avaliação separada do
  material como um todo**, não apontamentos. A razão: *"o gancho inicial ativa a experiência
  prévia do adulto?"* não tem trecho, não tem âncora e não tem correção a aplicar; como
  `Apontamento` seriam 13 linhas sem botão de aceitar no meio da triagem, e o revisor
  aprenderia a ignorar a seção. Consequências deliberadas: **o system prompt da revisão de
  texto fica intocado** (prompt próprio em `app/services/andragogia.py`), **nenhuma categoria
  nova no enum** e a triagem continua sendo só o que dá para corrigir. Coluna `parecer_json`
  (migração `4b713ba0bf3f`) — coluna e não tabela, porque é documento fechado sobre uma
  revisão, lido sempre inteiro. **Nulo = não gerado** ≠ gerado sem ressalvas. Critério que a
  IA não responde vira **"Não avaliado"**, nunca some nem vira "Atende"; situação fora do
  vocabulário idem; critério inventado é descartado. Material que não cabe é **cortado e o
  corte é declarado** na tela — parecer sobre metade do curso não pode parecer parecer do
  todo. **Desligado de fábrica** (`IA_PARECER_ATIVO`), consumo gravado no `finally`.
  **Cada avaliação tem de citar `evidencia`** — campo obrigatório do schema, mais a instrução
  "se serviria palavra por palavra para outro curso, não escreva". Sem isso o parecer sai
  verdadeiro, genérico e inútil: *"poderia trazer mais exemplos práticos"* vale para qualquer
  material, e uma tela cheia dessas frases custa uma chamada de IA para não dizer nada.
  "Não se aplica" é resposta preferível a avaliação vaga.
  `testar_parecer.py` (54 verificações). Também: `responder_json()` novo na camada de IA —
  método **genérico** ("texto → JSON") nos dois provedores, para não acrescentar um método
  por tarefa; `revisar_lote` e `analisar_telas` intocados.
- **Leitura do guia de estilo (✅ 2026-08-01)**: a extração agora devolve também **o que a
  IA entendeu do documento** — se reconheceu um guia de estilo, resumo, temas cobertos e
  **o que NÃO virou regra**. Existe porque a contagem de candidatas não responde a pergunta
  que quem aprova faz primeiro: *"ela leu o guia certo?"* — 40 regras extraídas de um
  contrato também são 40 regras. Vem na **mesma chamada** que já acontecia (sem requisição
  extra) e aparece **antes** da lista de propostas. Coluna `leitura_json` (migração
  `a3d1082c0226`). Duas travas de leitura: `e_guia_de_estilo` só vira `False` quando a IA
  disse `False` **explicitamente** (campo ausente não pode acender alarme falso), e resposta
  **sem** o bloco `leitura` continua extraindo regras normalmente. O campo `nao_extraido` é o
  mais honesto do bloco: mostra o tamanho do que ficou de fora, para "40 regras extraídas"
  não ser lido como "guia todo coberto".
- **Limite de guia de estilo alinhado à API (2026-08-01)**: 20 → **23 MB**, e o número não é
  escolha nossa: o request da API não passa de **32 MB** e o PDF viaja em **base64, que infla
  ~33%** — 24 MB de PDF já estouram. O valor anterior em `guias.py` (25 MB) era otimista e
  **falhava na API depois de passar pela nossa validação**. Para arquivo maior o caminho não é
  aumentar o número, é trocar o envio embutido pela **Files API** (500 MB) — mas o limite de
  **600 páginas** e o custo por página mordem antes. A explicação está na tela, antes de
  escolher o arquivo.
- **Calibração do ruído de Storyline (2026-08-01)**: `_parece_texto_json` passou a descartar
  duas coisas medidas em curso real de 54 slides — subárvores `stringTables`/`string_table`
  (mensagens **do player da Articulate**, em inglês: "Hide captions (Ctrl+Alt+C)") e valores
  que são **nome de arquivo de mídia** (`btn_home_n.png`, que o Storyline põe em `altText`
  por padrão). Efeito medido: **1.001 → 830 textos distintos (−17%)**, com auditoria
  confirmando **zero** texto de curso removido. O filtro é **por caminho do dado**, não por
  nome de arquivo — a primeira tentativa cortou `paths.js` inteiro por causa do nome e
  teria jogado fora o texto do curso, que é justamente onde ele mora. Um `alt` valendo
  `btn_home_n.png` **é** problema real, mas de **acessibilidade**, não de redação: se virar
  apontamento, o lugar é `services/integridade.py`.
- **A falha chega a quem clicou (✅ 2026-08-01)**: achado encontrado do jeito mais caro —
  o responsável enviou um guia de estilo, mandou extrair e **a tela não disse nada**. A
  causa era mundana: conta da Anthropic **sem crédito**, e a API devolveu 400 com essa
  frase. O serviço gravava `Falha` no banco e **re-levantava a exceção crua**, então o
  FastAPI respondia **500 "Internal Server Error"**. A explicação existia em dois lugares
  — coluna `erro` do guia e log do servidor — e nenhum deles é olhado por quem acabou de
  clicar num botão. **Na revisão era pior**: `revisoes_scorm` não tinha coluna de erro
  nenhuma, e a tela instruía literalmente *"Verifique o terminal do worker para o motivo"*,
  um terminal a que quem usa o sistema quase nunca tem acesso. Agora
  `app/core/erros.py` traduz a recusa do fornecedor (`ErroFornecedorIA` +
  `classificar_erro_de_ia`): **sem crédito → 502**, chave recusada → 502, limite de taxa →
  **429**, documento grande demais → **413**, fora do ar → 502 — e **nunca 500**, porque
  recusa de fornecedor não é defeito nosso. A classificação é por **texto, não
  `isinstance`**: são dois SDKs com hierarquias próprias, e importar ambos acoplaria o
  módulo de erros a bibliotecas que ele não usa. Mensagem não catalogada **degrada com o
  texto original junto** — pior que traduzida, muito melhor que muda. Coluna
  `revisoes_scorm.erro` (migração `47fd63d265f9`, nulável, **sem preenchimento
  retroativo**: nulo = "não registrado", que é a verdade para as 36 revisões anteriores).
  Cancelamento também ganhou motivo próprio — cai no mesmo status `Falha` e antes mostrava
  "algo deu errado" para quem tinha pedido o cancelamento.
  **Terceiro defeito da mesma família, achado no histórico do banco:** quando **todos** os
  lotes falhavam, a revisão terminava como **"Concluído Parcial" com zero apontamentos** —
  foi o que aconteceu com as revisões #34 e #36 (0 tokens, conta sem crédito). Na tela isso
  é indistinguível de *"revisamos e não achamos nada"*, a leitura mais perigosa possível:
  aprova-se material que ninguém revisou. Agora `lotes_perdidos == total` levanta
  `ErroProcessamento`; perda **parcial** continua parcial, porque o relatório existe e vale.
  `testar_falhas.py` (35 verificações).
- **Tudo no Gemini (2026-08-01, a pedido do usuário — sem crédito na Anthropic)**: o
  `.env` está com `IA_TEXTO_PROVEDOR=gemini`. Revisão de texto, análise visual e parecer já
  seguiam essa variável; **a leitura de guia (RF-011) não** — era o **único caminho de IA
  fora da camada de provedor**, falando com o SDK da Anthropic diretamente, o que tornava a
  funcionalidade **inalcançável** para quem só tem crédito no Google. Agora ela passa pela
  camada como todo o resto: `Documento` (PDF em bytes) + `responder_json(..., documento=)`
  nos dois dialetos — bloco `document` na Anthropic, **`inline_data` no Gemini (o mesmo
  campo da imagem; não existe bloco `document` lá)**. O PDF continua indo **inteiro**, não
  como texto extraído: guia de estilo guarda regra em tabela e caixa de exemplo, que a
  extração de texto achata. `IA_GUIA_PROVEDOR`/`IA_GUIA_MODELO` caem para o provedor de
  texto; `ANTHROPIC_MODEL` **não vaza** para o Gemini (mandaria nome de modelo Claude para
  a API do Google) e segue valendo na Anthropic. Sem documento, a requisição sai **byte a
  byte como antes** — o parecer usa o mesmo método e não podia mudar de forma.
- **Teto e alerta de custo de IA (P0.12 — ✅ 2026-07-29)**: cada revisão grava provedor,
  modelo, tokens e **custo estimado congelado** (migração `0af810e482bc`, 7 colunas
  nuláveis). `app/services/custos.py` soma o mês por provedor; **avisa em 80% e bloqueia
  em 100%** (429 no upload, antes de gravar o arquivo). Painel somente leitura do Admin em
  `GET /api/v1/admin/custos` + faixa na tela. **Teto vazio = desligado** (`IA_TETO_USD_*`)
  e **nenhuma tabela de preços no código** — vem de `IA_PRECOS_USD`, senão o sistema
  registra tokens e declara "sem preço" em vez de somar zero. Consumo gravado no `finally`:
  **cancelamento e falha também contam**, porque o lote em curso foi pago. `testar_custos.py`
  (54 verificações). Limite honesto, escrito na tela: é estimativa nossa, **não** o saldo do
  fornecedor.
- **Chave do Gemini (2026-07-29)**: criada no Google AI Studio para o **experimento** de
  comparação de provedor (pré-requisito do P7.1/RF-052). Projeto
  `revvo-revisao-ia-teste`. Faturamento habilitado de propósito — no Nível gratuito o
  Google usa prompt e resposta para melhorar produtos (§2.3 do
  `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`); confirmar "Tier 1" antes de qualquer teste com
  conteúdo real de cliente. **Dívida consciente:** a conta é o Gmail **pessoal** do
  responsável, não `@revvo.com.br` — decisão registrada no P7 do `BACKLOG.md`, a troca
  fica para quando/se o Gemini deixar de ser experimento. O sistema **ainda não usa
  Gemini**: a chamada de IA segue fincada no SDK da Anthropic (`app/worker/tasks.py`,
  `app/services/guias.py`) até alguém trocar `IA_TEXTO_PROVEDOR` — ver o item do P7.1 acima.

## CI (GitHub Actions)

`.github/workflows/verificacao.yml` roda a cada push/PR em `master`, tudo a custo zero e
sem API/worker/Redis. **763 verificações + 34 chamadas de rota**, nesta ordem:

| Passo | O que trava |
| --- | --- |
| `verificar_nomes.py` | nome usado sem import, **em toda a árvore de `app/`** |
| `testar_rotas.py` (34 chamadas) | toda rota GET responde sem 5xx, como Admin e como comum |
| `verificar_js.py` | o `<script>` inline da tela **carrega** (`node --check`) |
| imports + `alembic heads` + `gerar_css --conferir` | sintaxe, cabeça única de migração, CSS em dia |
| `verificar_acessibilidade.py` (15) | contraste, rótulo, foco |
| `testar_aplicacao.py` (18) | RF-035 — aplica ajuste real e confere byte a byte |
| `testar_regras.py` (59) | RF-013/014/041/042/051 — precedência e trava do system prompt |
| `testar_guias.py` (56) | RF-011 — candidata **nunca** vira regra sozinha (dublê da API) |
| `testar_ia.py` (99) | RF-052 — requisição campo a campo, Anthropic e Gemini (dublê) |
| `testar_custos.py` (54) | P0.12 — aritmética, limiares e recusa no upload |
| `testar_edicao.py` (24) | RF-035b — o que pode ser gravado no pacote do cliente |
| `testar_integridade.py` (23) | P6.2 — metade confere o que **não** deve ser apontado |
| `testar_marca.py` (37) | RF-050 — normalização de cor no fonte |
| `testar_admin.py` (172) | RF-002 — cadastro, permissão e auditoria |
| `testar_legendas.py` (26) | Fase 1 — sincronia do `.srt` (linha em branco e `-->` recusados) |
| `testar_visual.py` (53) | Fase 2 — imagem nos dois dialetos + export de tradução |
| `testar_parecer.py` (54) | parecer — critério não respondido não vira "atende"; `evidencia` obrigatória |
| `testar_falhas.py` (36) | a causa da falha chega à tela; **todos os lotes perdidos = Falha**, não "Parcial" |
| `testar_baixador.py` (37) | Fase 2 — **SSRF**: o servidor busca endereço que o usuário deu |
| `verificar_js.py` | sintaxe do JS das telas via `node --check` — uma crase derrubou o `<script>` inteiro |
| `verificar_docs.py` | link quebrado entre os `.md` (não falha em lugar nenhum sozinho) |

**Teste não pode afirmar o estado do ambiente de quem roda.** O `testar_parecer` nasceu
com `PARECER_ATIVO is False` e ficou vermelho no dia em que o responsável ligou o parecer
para testá-lo — falso negativo que treina o time a ignorar a CI. Agora ele limpa a
variável, recarrega o módulo e testa a **regra** (ausente → desligado; `1`/`sim`/`true` →
ligado), restaurando tudo no `finally`.

## Lição de 2026-08-01: a CI não olhava o JavaScript

Ninguém conseguia logar. A causa era um comentário HTML **dentro de um template
literal**, em `index.html`:

```
<!-- Sem cor de borda: `border-color` nasce em `currentColor` ... -->
```

A crase **fecha o template literal**. A string acabou ali, o resto virou lixo
sintático, e o navegador descartou o bloco `<script>` **inteiro** — nenhum
`addEventListener` registrado, então o `<form id="form-login">` voltou ao envio
nativo e a página só recarregava com `?` na URL.

Três coisas a guardar:

- **O sintoma ficava a ~2.000 linhas da causa.** A linha quebrada só roda no
  parecer andragógico; o que morreu foi o login. Erro de sintaxe não derruba uma
  funcionalidade, derruba a tela toda.
- **As 763 verificações passavam verdes.** `verificar_nomes.py` varre a árvore
  sintática de `app/`, mas só o Python. Mesma família do `NameError` de
  2026-07-31, pior: lá a linha precisava executar, aqui nada executa.
- Agora `scripts/verificar_js.py` roda `node --check` em cada bloco inline, com
  as linhas alinhadas às do `.html`. **Sem Node ele falha, não pula** — foi a
  leitura "passou, então está bom" que deixou isso chegar ao navegador.

Só sintaxe: garante que o arquivo **carrega**, não que funciona.

**Nunca acrescente `testar_fluxo.py` a esse workflow** — ele cobra da conta real da
Anthropic a cada execução. Consequência: um verde na CI significa "não quebrei o que dá
para verificar de graça", **não** "está tudo certo".

## Lição de 2026-07-31: `import app.main` não é suficiente

Ao subir o sistema para ver a tela, `GET /api/v1/revisoes` devolveu **500** —
`NameError: name 'e_admin' is not defined`. A refatoração do P1.6 fatia 2 trocou a
comparação de papel por uma função e o import ficou faltando **num** dos quatro arquivos.

**As 508 verificações passaram.** Nenhuma delas chamava aquele endpoint, e
`import app.main` (que a CI já fazia) valida a **sintaxe** do módulo, não o corpo das
funções — um `NameError` dentro de uma função só aparece quando a linha executa.

Duas redes novas, ambas na CI:

- `scripts/verificar_nomes.py` — varre a árvore sintática de `app/` e acusa nome usado sem
  import/definição. Pega a classe inteira do erro, inclusive em código que nenhum teste
  alcança.
- `scripts/testar_rotas.py` — chama **toda rota GET** (lidas do esquema OpenAPI) como Admin
  e como usuário comum, exigindo que nenhuma devolva 5xx. 404 e 403 são respostas válidas;
  500 é sempre defeito nosso.

Detalhe que quase repetiu o erro: a primeira versão do `testar_rotas` varria `app.routes`,
encontrava **zero** rotas (nesta versão do FastAPI `include_router` embrulha tudo num
`_IncludedRouter` sem `.routes`) e passava com zero verificações. Agora ele **falha alto**
se a varredura não achar rota nenhuma.

## Lição de 2026-08-01: o JavaScript da tela não era verificado

Um comentário explicando CSS — com crases em volta de `border-color` — foi parar
dentro de um template literal do `index.html`. A crase fechou a string, o resto do
arquivo virou lixo sintático e o navegador descartou o bloco `<script>` **inteiro**:
**ninguém conseguia logar**, e o defeito estava ~2.000 linhas depois do login, num
trecho que só roda no parecer. As 763 verificações passaram verdes — nenhuma olhava
o JS. Corrigido em outra sessão, que criou `scripts/verificar_js.py` (`node --check`
por bloco, com a linha real do HTML no erro) e o pôs na CI. É a terceira rede da
mesma família (NameError de 2026-07-31 → `verificar_nomes`; rota 500 → `testar_rotas`);
a regra que fica: **linguagem embutida sem parser na CI é defeito esperando data**.

## Como rodar localmente

1. Redis precisa estar rodando em `localhost:6379` (dependência do Celery).
2. `iniciar-api.bat` — sobe a API (uvicorn, com `--reload`) em `http://127.0.0.1:8000`.
3. `iniciar-worker.bat` — sobe o worker do Celery (`--pool=solo`, obrigatório no Windows).
4. `verificar.bat` (ou `python -m scripts.verificar`) — diagnóstico completo do ambiente
   (Redis, API, worker, chave da Anthropic, banco, migrações, CSS). Rode isso primeiro
   sempre que algo parecer quebrado.

## Organização da pasta (arrumada em 2026-07-30, requisitos movidos em 2026-08-01)

```
app/              codigo da aplicacao (api, services, worker, db, static)
scripts/          verificacoes e ferramentas de linha de comando
alembic/          migracoes
fixtures/         pacotes SCORM de teste (ver fixtures/LEIA-ME.md)
docs/requisitos/  historico de requisitos (ver docs/requisitos/LEIA-ME.md)
*.md / *.pdf      documentos correntes do projeto, na raiz
*.bat             atalhos: iniciar-api, iniciar-worker, verificar, perfilar, gerar-pdf
```

`scripts/verificar_docs.py` (na CI) confere que todo link entre documentos aponta para
arquivo existente. Link quebrado em markdown **não falha em lugar nenhum** — o arquivo
continua abrindo e só quem clica descobre; foi o risco de mover 43 referências de uma vez.

**Backups do banco:** mantido só o mais recente (`scorm_review.db.bak-*`). Os 10 anteriores
foram apagados em 2026-07-30 depois de conferir `PRAGMA integrity_check` e as contagens do
banco atual. Continue fazendo cópia antes de cada migração — e apague as antigas quando a
migração estiver verificada, senão voltam a acumular 5 MB.

**Conteúdo de cliente na raiz:** `atendimento-pj-varejo-REAL-ZIP.zip` (45 MB) e
`relatorio-revisao-2.xlsx` seguem lá. Ambos são ignorados pelo Git, mas o achado **I.4** da
auditoria continua valendo: dado real de cliente não deveria morar na pasta de
desenvolvimento. Não foram apagados por não haver como saber se existe outra cópia.

## Documentos do projeto (não duplicar conteúdo deles aqui, só consultar)

- `PLANO-EVOLUCAO.md` — **plano de ataque vigente** (2026-08-02): itens por dimensão da
  auditoria com critério de aceite, mais a dimensão de features; proposta de semana.
- `AUDITORIA-TECNICA.md` — auditoria técnica completa, achados por severidade.
- `BACKLOG.md` — backlog de funcionalidades e status de cada item.
- `CADERNO-DEFINITIVO.md`, `RELATORIO-EXECUTIVO.md` — visão de produto/negócio.
- `docs/requisitos/` — histórico de requisitos, um adendo datado por marco.
  **Comece pelo `docs/requisitos/LEIA-ME.md`**: índice com uma linha por versão e um mapa
  dos outros documentos. Ficam numa pasta desde 2026-08-01 (eram 10 arquivos de nome quase
  igual na raiz); **não foram consolidados num só de propósito** — o valor deles é serem
  imutáveis e datados, e juntar tudo daria 3.000 linhas sem a cronologia, que é a parte
  útil quando alguém pergunta "por que isso é assim?".
  A **v2.1 é a vigente**: registra os três defeitos de observabilidade encontrados em uso
  real (recusa de fornecedor virando 500, revisão sem coluna de erro, falha total
  registrada como "Concluído Parcial") e a saída da leitura de guia do SDK da Anthropic.
  A v2.0 registra o roadmap por fases definido pelo usuário, as decisões do SRT (Fase 1),
  a calibração do ruído de Storyline e tudo que se descobriu sobre o DOCX de tradução e o
  link do Review 360 antes de construir a Fase 2.
  A v1.8 registra as decisões do P7.1 (camada de provedor de IA, RF-052), incluindo o que
  **não** está provado: o adaptador do Gemini nunca falou com a API real.
  A v1.5 responde às perguntas de escopo sobre imagem, vídeo, UX e teste funcional;
  a v1.6 registra as decisões do P1.5 (regras e critérios reais), fatia por fatia;
  a v1.7 registra três pedidos ainda **não implementados** — cadastro de requisitos pelo
  Admin (RF-050, cor por verificação estática), padrão de revisão da própria Revvo
  (RF-051, nível que hoje não existe) e provedor de IA por tipo de revisão (RF-052).
- `RESUMO-E-CUSTOS.md` / `.html` / `.pdf` — resumo executivo para negócio (o `.html` é a
  versão de página/impressão e a **fonte do PDF**; regere com `gerar-pdf.bat`, que usa o
  Edge headless para o PDF não divergir da página). Conteúdo: como o sistema funciona, o que
  existe hoje, **custos de IA medidos e preços de tabela conferidos em 2026-07-30**,
  como os fornecedores cobram e roadmap. Atenção: registra que o Sonnet 5 sobe de
  US$ 2/10 para US$ 3/15 em **01/09/2026** (+50% por revisão).
- `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md`/`.pdf` — política de dados e estratégia de IA.

## Regras de segurança sempre válidas

- Nunca versionar conteúdo de cliente: `.gitignore` já bloqueia `*.zip`, `*.pptx`,
  `*.docx`, `*.xlsx`, `*.db`, `.env` — não remover essas linhas sem entender o motivo
  (ver achados I.1/I.4 da auditoria).
- Nunca fazer commit ou push sem o usuário pedir explicitamente.
- **Nunca gastar crédito de API por conta própria — de nenhum provedor.** Vale para a
  Anthropic (`testar_fluxo.py`, `scripts/experimento_variabilidade.py`) e para o Gemini.
  Chamada real só quando o usuário pedir explicitamente naquela conversa; o gasto tem de
  vir de ele testar a ferramenta, não de verificação nossa. Para verificar código, usar os
  scripts de custo zero (`testar_aplicacao`, `testar_regras`, `testar_guias`,
  `verificar_acessibilidade`, `perfilar`) ou dublê de API, como o `testar_guias.py` já faz.
