# Roteiro do SEG-5 — rotacionar os segredos e apagar a pasta do OneDrive

> Escrito em 2026-08-03 para ser executado em 2026-08-04, pelo Igor.
> Tempo estimado: **20 a 30 minutos**, quase todo em espera de página web.
> Nada aqui depende de servidor, de decisão de infraestrutura ou de outra pessoa.

## Por que hoje, e não numa semana

Duas coisas se juntam neste momento e não vão durar:

1. **A chave da Anthropic está fora do caminho crítico.** O sistema roda no Gemini
   desde 2026-08-01 e a conta da Anthropic está sem crédito. Revogar e emitir outra
   hoje não interrompe revisão nenhuma. Quando houver crédito de novo, o mesmo ato
   passa a ter custo de coordenação.
2. **Só existem 2 usuários no banco.** Trocar o `SECRET_KEY` **desconecta todo
   mundo** — hoje isso significa você fazer login de novo. Com mais gente usando,
   vira aviso prévio e horário combinado.

## O que foi medido, e que muda o tamanho do problema

A pasta antiga existe, tem **351 MB**, e continua sincronizada pelo OneDrive:

```
C:\Users\igor_\OneDrive\Desktop\Materiais Revvo\Documentos\Sistema de Revisao (IA)\Sistema de RO-RQ\
```

Comparei as impressões digitais (SHA-256) do `.env` de lá com o `.env` em uso hoje:

| Segredo | Resultado |
|---|---|
| `ANTHROPIC_API_KEY` | **idêntico** — a chave em uso hoje está replicada na nuvem desde 26/07 |
| `SECRET_KEY` (assinatura dos tokens JWT) | **idêntico** — mesma coisa |
| `GEMINI_API_KEY` | **não está lá** — foi criada depois da mudança de pasta ✅ |

**O item mais grave não é a chave de IA — é o `SECRET_KEY`.** Ele é o que assina os
tokens de sessão. Quem tiver aquele arquivo consegue **forjar um token válido de
qualquer usuário, inclusive AdminGlobal**, sem precisar de senha, sem passar pelo
login e sem aparecer no log de autenticação. A chave de IA custa dinheiro; o
`SECRET_KEY` custa o controle de acesso inteiro.

E não é só segredo: a mesma pasta tem o **banco** (30 revisões, 348 apontamentos de
cliente) e o **`atendimento-pj-varejo-REAL-ZIP.zip`** (45 MB de material real de
cliente) — o achado I.4, também replicado pela nuvem.

## Passo 0 — o que existe de único lá (já respondido: nada)

Conferido em 2026-08-03, para você não precisar auditar 351 MB à mão:

| O que | Situação |
|---|---|
| Histórico do Git (2 commits) | ✅ **os dois existem no repositório atual** — `git cat-file -e` confirma |
| `SEGURANCA-DADOS-E-IA-MULTIPROVEDOR.md` e `.pdf` (não versionados lá) | ✅ **byte a byte idênticos** aos que estão em `docs/tecnico/` |
| `atendimento-pj-varejo-REAL-ZIP.zip` e `relatorio-revisao-2.xlsx` | ✅ já existem em `dados-cliente/` |
| `scorm_review.db` | ✅ **30 revisões / 348 apontamentos** — subconjunto estrito do banco atual (41 / 917) |
| `.venv` e `.venv-1` | ✅ ambientes virtuais; foram recriados nesta pasta de propósito |

**Se quiser conferir você mesmo antes de apagar** (recomendado — é a sua assinatura
no ato, não a minha):

```powershell
$P = "C:\Users\igor_\OneDrive\Desktop\Materiais Revvo\Documentos\Sistema de Revisao (IA)\Sistema de RO-RQ"
# Arquivos de lá que NÃO existem aqui, ignorando ambiente virtual e cache:
Get-ChildItem -Path $P -Recurse -File |
  Where-Object { $_.FullName -notmatch '\\(\.venv|\.venv-1|\.git|__pycache__)\\' } |
  ForEach-Object {
    $rel = $_.FullName.Substring($P.Length + 1)
    if (-not (Test-Path (Join-Path "C:\Users\igor_\Documents\Dev\sistema-revisao-ia" $rel))) { $rel }
  }
```

O que aparecer aí é conteúdo antigo (documentos de requisitos que hoje vivem em
`docs/requisitos/`, pacotes de teste). Confira a lista e siga.

---

## Passo 1 — rotacionar o `SECRET_KEY` (5 min)

**Faça este primeiro.** É o de maior impacto e o único que depende só da sua máquina.

**1.1.** Guarde uma cópia do `.env` atual (é a convenção do projeto; `backups/` está
no `.gitignore`):

```powershell
Copy-Item .env "backups\.env.bak-antes-rotacao-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
```

**1.2.** Gere a chave nova:

```powershell
.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"
```

**1.3.** Abra o `.env`, ache a linha `SECRET_KEY=` e substitua o valor pelo que saiu
acima. Não apague a linha, não deixe aspas.

**1.4.** Reinicie **a API e o worker** — os dois leem a chave no import. Feche as
duas janelas e rode `iniciar-api.bat` e `iniciar-worker.bat` de novo.

**1.5.** Abra `http://127.0.0.1:8000/`. Você vai cair na tela de login, e é esse o
sinal de que funcionou: o token que estava no navegador foi assinado com a chave
velha e **não vale mais**. Entre de novo.

> **Se algo der errado:** volte o valor antigo a partir do backup do passo 1.1 e
> reinicie. Nada no banco muda com essa troca — só as sessões abertas caem.

## Passo 2 — rotacionar a chave da Anthropic (10 min)

**2.1.** Abra <https://console.anthropic.com/settings/keys> com a conta da Revvo.

**2.2.** **Crie a chave nova primeiro**, antes de revogar a antiga. Nomeie de forma
que se saiba de onde ela é (ex.: `revisao-ia-notebook-igor-2026-08`). Copie o valor:
o console mostra **uma vez só**.

**2.3.** No `.env`, substitua o valor de `ANTHROPIC_API_KEY`.

**2.4.** **Só então revogue a chave antiga** no mesmo painel (Delete/Revoke). Ordem
importa: revogar antes de ter a nova deixa uma janela sem chave nenhuma.

**2.5.** Reinicie API e worker.

> **Não é preciso testar com chamada paga.** A conta está sem crédito e o sistema
> roda no Gemini — a chave nova não está no caminho de nada hoje. Quando houver
> crédito, o primeiro uso real valida.

## Passo 3 — a chave do Gemini (decisão, 1 min)

**Não precisa rotacionar:** ela foi criada depois da mudança de pasta e **não está**
na cópia do OneDrive (conferido). É a chave que o sistema usa de verdade hoje.

Fica de pé a dívida já registrada (**OPS-5**): ela vive numa conta **Google pessoal**,
não corporativa. Isso é troca de conta, não rotação de emergência, e continua
esperando a conta da empresa existir.

## Passo 4 — apagar a pasta antiga (5 min, e o passo 4.3 é o que a maioria esquece)

**4.1.** Feche qualquer editor, terminal ou Explorer apontando para lá (o Windows
recusa apagar pasta em uso, e o erro é confuso).

**4.2.** Apague:

```powershell
$P = "C:\Users\igor_\OneDrive\Desktop\Materiais Revvo\Documentos\Sistema de Revisao (IA)\Sistema de RO-RQ"
Remove-Item -LiteralPath $P -Recurse -Force
```

**4.3. Esvazie a lixeira do OneDrive — na nuvem, não só a local.** Este é o passo
que faz o resto valer: o OneDrive guarda arquivo apagado por **~30 dias** na lixeira
online, e ainda mantém **histórico de versões**. Sem isso, o `.env` continua
recuperável por qualquer sessão autenticada naquela conta.

1. <https://onedrive.live.com> → **Reciclagem** → *Esvaziar reciclagem*
2. Confira também a **Reciclagem de segundo estágio** (link no rodapé da mesma página)
3. Esvazie a Lixeira do Windows

> **Por isso a ordem deste roteiro é rotação → exclusão, e não o contrário.** A
> exclusão sozinha não fecha nada durante esses 30 dias. **É a rotação que encerra
> a exposição**; apagar é higiene, e reduz a superfície daqui para a frente.

## Passo 5 — conferir (2 min)

```powershell
.venv\Scripts\python.exe -m scripts.verificar
```

Deve mostrar API, worker, banco e migrações em ordem. Depois, confirme na mão:

- [ ] a pasta do OneDrive não existe mais (`Test-Path $P` devolve `False`)
- [ ] a lixeira online do OneDrive está vazia
- [ ] você conseguiu entrar no sistema com a senha de sempre (chave nova assinando)
- [ ] o console da Anthropic **não lista** mais a chave antiga
- [ ] `git status --porcelain` não mostra o `.env` (ele é ignorado — se aparecer,
      pare e me avise antes de commitar)

## O que este roteiro NÃO resolve, e fica registrado

| Item | Por quê |
|---|---|
| **Segredo em texto puro** | O `.env` continua sendo um arquivo legível por qualquer processo do seu usuário. Sair disso é a Etapa 0.3 (cofre do Windows/DPAPI ou variável de ambiente do usuário) — é P–M, e não é emergência |
| **`dados-cliente/` continua na máquina** | 45 MB de material real de cliente numa pasta de desenvolvimento (achado I.4). Agora está num lugar só e fora do Git, mas continua sem criptografia em repouso |
| **Onde os uploads moram** (OPS-7) | Achado de 2026-08-03: **41 de 41 revisões** já perderam o material original, porque `SCORM_TEMP_DIR` cai na pasta temporária do Windows. Isso encosta em "onde dado de cliente deve viver" e está no [plano](PLANO-EVOLUCAO.md), §9, esperando sua decisão |
| **Se a chave já foi usada por alguém** | Não dá para saber pelo nosso lado. O painel da Anthropic mostra uso por chave — vale olhar antes de revogar, e é a única evidência disponível |

---

*Relacionado: [PLANO-EVOLUCAO.md](PLANO-EVOLUCAO.md) §1 (SEG-5) e §6c (Etapa 0) ·
[AUDITORIA-TECNICA.md](AUDITORIA-TECNICA.md) achado I.2*
