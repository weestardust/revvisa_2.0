# Pacotes de teste

Pacotes SCORM mínimos, feitos à mão, usados pelos scripts de verificação.
**Não são conteúdo de cliente** — podem ser abertos, editados e versionados à vontade.

| Pasta | O que é | Usado por |
|---|---|---|
| `teste-scorm/` | 1 tela, o menor SCORM válido possível | `scripts/testar_fluxo.py` (pacote padrão) |
| `teste-multi/` | 4 telas, para exercitar a navegação e o agrupamento de ocorrências | teste manual; medição registrada na [v1.4](../docs/requisitos/REQUISITOS-v1.4.md) |

## `gabarito-linguistico.json` — a exceção da pasta, e por quê

É o único arquivo daqui que **contém texto de cliente**: fragmentos do curso
Operação Alpha, com o erro literal, a correção esperada e as reescritas que devem ser
recusadas. Serve ao `scripts/testar_regressao_linguistica.py` (na CI) e ao
`scripts/regressao_linguistica.py`, que compara uma revisão contra ele.

São **fragmentos mínimos**, não parágrafos: o pedaço que contém o erro, o que reduz o
conteúdo versionado ao necessário e casa melhor com o apontamento, que raramente cobre o
parágrafo inteiro. O precedente é o [COMPARACAO-TRES-REVISOES.md](../docs/produto/COMPARACAO-TRES-REVISOES.md),
que já cita literalmente parte destes trechos desde o commit `af9ee81`.

**Se a política de conteúdo mudar**, o caminho é mover o arquivo para `dados-cliente/` e
passar `--gabarito` com o caminho novo. O script **não pula em silêncio** quando não o
encontra: ele falha dizendo onde procurou — a lição do CI-1, em que uma condição de pulo
caducada escondeu 26 passos.

## Por que existem a pasta e o `.zip`

A **pasta** é a fonte, versionada no Git. O **`.zip`** é o que o sistema consome, e ele
**não** entra no Git: a regra `*.zip` do `.gitignore` existe para nunca versionar pacote de
cliente, e abrir exceção para estes dois enfraqueceria a regra inteira.

Consequência prática: depois de clonar o repositório, os `.zip` não existem. Regere assim,
da raiz do projeto:

```powershell
Compress-Archive -Path fixtures\teste-scorm\* -DestinationPath fixtures\teste-scorm.zip -Force
Compress-Archive -Path fixtures\teste-multi\* -DestinationPath fixtures\teste-multi.zip -Force
```

O conteúdo tem de ficar na **raiz** do zip (o `imsmanifest.xml` no primeiro nível), não
dentro de uma subpasta — é assim que um SCORM válido é montado, e é o que o
`_validar_e_extrair_pacote` espera encontrar.

> **Atenção ao custo:** `testar_fluxo.py` roda o pipeline inteiro, **incluindo a chamada
> paga à IA**. Mesmo com estes pacotes minúsculos, cada execução cobra da conta real. Os
> demais scripts de verificação são de custo zero — ver a tabela no `BACKLOG.md`.
