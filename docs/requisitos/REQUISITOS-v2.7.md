# Requisitos — adendo v2.7

> Data: 2026-08-04 (fim do dia)
> Anterior: [v2.6](REQUISITOS-v2.6.md) · Índice: [LEIA-ME.md](LEIA-ME.md)
> Estado atual do sistema: [CLAUDE.md](../../CLAUDE.md)

Registra a execução do **SEG-5** — o achado I.2, aberto desde 2026-07-27 — e o que
ela encontrou que nenhum documento previa. Não há mudança de código nesta rodada:
é operação, medição e uma lição de método.

---

## 1. O item mais antigo do projeto fechou, e não do jeito planejado

O SEG-5 tinha roteiro escrito, conferido e aprovado
([ROTEIRO-SEG-5.md](../tecnico/ROTEIRO-SEG-5.md)). O roteiro tratava de **um**
arquivo: o `.env` dentro da pasta antiga do OneDrive, com duas credenciais.

Na execução apareceu um **segundo arquivo, na pasta ao lado**: `API Key.txt`, de
2026-07-29, texto puro, ainda sincronizado.

| Conteúdo | Situação ao ser encontrado |
|---|---|
| Chave da Claude | a antiga, revogada minutos antes — inofensiva |
| Chave do **Gemini**, rotulada "Teste - pessoal" | **não** era a do `.env`: uma terceira credencial |
| `admin@revvo.com.br / Admin@123` | **testado contra o hash do banco: ainda autenticava.** AdminGlobal, conta ativa |
| `di@revvo.com.br / Designer@123` | **testado: também autenticava** |

### 1.1 Por que isso é pior do que o que o roteiro ia consertar

Trocar o `SECRET_KEY` impede que alguém **forje** um token de AdminGlobal — era o
item que a auditoria da manhã elegeu como *"o UM item que justifica a nota não ser
mais alta"*.

Senha em texto puro dispensa a forja. Quem tiver o arquivo **entra pelo login**, e
a trilha de auditoria registra um acesso legítimo, indistinguível do seu. Não há
assinatura, horário nem origem que separe os dois casos.

### 1.2 O achado T.5 estava subestimado

O T.5 (*"credenciais hardcoded em `scripts/inicializar.py`"*) foi classificado como
**Baixo** em 2026-07-27, com a observação de que "o script em si é idempotente".

A classificação olhava o script. O risco real tinha duas metades, e nenhuma delas
está no script:

1. a senha de semeadura **continuava válida** dez dias depois, numa conta
   AdminGlobal ativa — ninguém a trocou depois da primeira execução;
2. ela foi **copiada para um arquivo de anotações** que vive numa pasta sincronizada.

Juntas, fazem um **Alto**. Fica registrado como **N.5** na
[§14.5 da auditoria](../tecnico/AUDITORIA-TECNICA.md).

## 2. A lição de método, que vale mais que o item

Em 2026-08-03 a pasta antiga foi conferida item por item, e o resultado escrito
foi: *"nada de único vive lá"*. Isso era **verdade sobre a pasta** — e irrelevante
para a pergunta que importava.

O achado I.2 dizia *"segredos reais em `.env`"*, e **o enunciado do achado definiu o
escopo da conferência**. Foi conferido o artefato nomeado, não o risco descrito.

Segredo não mora só onde o código o lê. Mora onde uma pessoa o anotou para não
esquecer — num `.txt`, num bloco de notas, numa mensagem. A pergunta que responde de
verdade é:

> **Que credencial deste sistema existe em algum lugar sincronizado?**

E essa pergunta não se responde inspecionando o lugar que já se conhece: responde-se
**varrendo**. Feito depois, com dois critérios independentes:

| Varredura | Escopo | Resultado |
|---|---|---|
| Por **credencial** | 1.467 arquivos de texto de todo o OneDrive, com os prefixos publicados pelos próprios fornecedores (Anthropic, OpenAI, Google, GitHub, Slack, AWS, chave privada) + as duas senhas da casa | nada deste sistema |
| Por **artefato** | 11.267 arquivos, procurando banco, código, `.env` e relatórios deste sistema | nada deste sistema |

Buscar por **prefixo de fornecedor** em vez de pela palavra "key" foi deliberado: a
palavra aparece em centenas de arquivos legítimos, e um resultado com centenas de
linhas é indistinguível de nenhum resultado.

## 3. O que foi feito, em ordem

A ordem não é cosmética — cada passo depende do anterior:

| # | Ação | Por que nessa posição |
|---|---|---|
| 1 | `SECRET_KEY` rotacionado | Nada estava rodando: nenhuma sessão para derrubar, nenhum upload em voo. Verificado antes que ele **só assina token** (`jwt.encode`/`decode`) e não criptografa nada guardado — trocá-lo não destrói dado |
| 2 | Chave nova da Anthropic **criada** e colada | Antes de revogar a antiga: revogar primeiro deixaria uma janela sem chave nenhuma |
| 3 | Colagem conferida (10 verificações, sem imprimir valor) | Formato `sk-ant-`, tamanho, sem aspas/espaço/quebra, **e diferente da exposta** — "colou algo" não basta |
| 4 | Antiga **revogada** no console | Só depois de a nova estar provada |
| 5 | Pasta antiga removida | 17.159 arquivos: os dois `.venv` (16.941, lixo recriável, sem segredo — conferido) em definitivo; os 218 que importavam para a **Lixeira**, para haver como restaurar |
| 6 | `API Key.txt` encontrado e lido com máscara | Aqui apareceu o achado |
| 7 | Senhas testadas contra o banco | Antes de afirmar "credencial viva": `verificar_senha` contra o hash real |
| 8 | Senhas rotacionadas | Na mesma transação, com `usuario.editar` na auditoria; conferido que a nova autentica e **a antiga não** |
| 9 | Chave do Gemini trocada pelo responsável | Conferido por impressão digital: a em uso não está mais no arquivo exposto |
| 10 | Varredura de todo o OneDrive | Só então se pode dizer "resolvido" |

### 3.1 As senhas novas não foram impressas na conversa

Foram geradas (20 caracteres, alfabeto sem `l/1/O/0` porque senha nova é digitada à
mão pelo menos uma vez) e gravadas num arquivo em `C:\revvo-dados` — **fora do
OneDrive e fora do repositório** —, para ser copiado ao gerenciador de senhas e
apagado. Apagado em definitivo depois da confirmação.

Motivo: o que aparece na conversa fica na transcrição, e transcrição com senha viva
dentro é o mesmo defeito que o dia inteiro tratou de remover.

## 4. Uma lição sobre a própria ferramenta de conferência

Ao exibir o arquivo suspeito com os segredos mascarados, a máscara cobria sequências
de **20 caracteres ou mais**. Uma credencial de **16** passou inteira para a saída.

**Mascarar por tamanho é um chute.** Senha de aplicativo do Google tem 16
caracteres; PIN de serviço tem menos. A regra que fica: ao exibir arquivo suspeito,
mascarar **o valor de todo par `chave=valor`**, não as sequências que parecem longas
o bastante. É a mesma família das outras lições deste projeto — a verificação
parecia funcionar porque nunca havia encontrado o caso que ela não cobria.

## 5. Estado no fim do dia

| Item | Estado |
|---|---|
| `SECRET_KEY` | ✅ rotacionado |
| Chave da Anthropic | ✅ nova em uso, antiga revogada |
| Chave do Gemini | ✅ nova em uso, a exposta fora do `.env` |
| Senhas de `admin` e `di` | ✅ trocadas, antigas não autenticam |
| Pasta antiga + `API Key.txt` | ✅ removidos |
| Relatórios de cliente que estavam no OneDrive | ✅ em `dados-cliente/` |
| Varredura de todo o OneDrive | ✅ nada deste sistema restou |
| `SCORM_TEMP_DIR` | ✅ `C:\revvo-dados\uploads` — fora do repositório e fora da sincronização (OPS-7, metade da decisão) |

**Resíduo declarado:** a lixeira online do OneDrive retém o apagado por ~30 dias
(até **~2026-09-03**). O conteúdo de credencial que está lá **já é inútil**; o que
permanece é **dado de cliente** — confidencialidade, não acesso.

**O que continua aberto do I.2:** o segredo ainda vive em `.env` em texto puro na
máquina. Sair disso é a Etapa 0.3 da [§6c do plano](../tecnico/PLANO-EVOLUCAO.md)
(cofre do Windows/DPAPI) e, em deploy, o OPS-4. A rotação fecha a exposição; não
fecha o desenho.

## 6. O que esta rodada NÃO fez

- **Nenhuma mudança de código.** Nada em `app/`, nada em `scripts/`.
- **Nada fora deste projeto.** A varredura encontrou credencial em outro projeto do
  responsável, no mesmo OneDrive; foi reportada a ele e **não** foi tocada. Decisão
  registrada: arquivo que não é deste sistema não é nosso para mexer.
- **Não recalculou a nota da auditoria.** A justificativa de Segurança da §14.3 foi
  escrita com o SEG-5 aberto e hoje está desatualizada para o lado conservador — mas
  quem implementou não se auto-avalia, e menos ainda duas vezes no mesmo dia.
