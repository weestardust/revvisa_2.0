"""
app/services/extracao/
======================

Extracao de texto revisavel, um modulo por formato de origem.

Este pacote e o destino da 2a fase do ARQ-1 (Etapa 13): hoje a extracao dos
sete formatos aceitos vive dentro de `app/worker/tasks.py`, misturada com a
tarefa Celery, a montagem do prompt, a orquestracao de lotes e a persistencia.
Ela sai daqui em rodadas, **uma responsabilidade por vez** — a ordem, o criterio
de aceite de cada movimento e o que nao sera mexido estao em
`docs/tecnico/PLANO-DE-DECOMPOSICAO.md`.

O que ja mora aqui
------------------
- `srt` — legenda `.srt`. Foi o **primeiro** por ser o mais isolado do sistema:
  quatro funcoes, tres pontos de chamada, e o unico formato aceito que nao e
  container (nao passa por `zipfile`, nem por varredura de pasta, nem pelos
  filtros de arquivo ignorado). Contrato: `scripts/testar_legendas.py`.

O contrato de quem entrar depois
--------------------------------
Cada modulo de formato expoe `varrer(pasta_raiz) -> list[dict]`, devolvendo
fragmentos no formato que o worker ja consome — `arquivo`, `texto`, `tipo`,
`elemento`, `tela` e `ancora`. Quem depender de algo do worker nao terminou de
sair: o modulo tem de **carregar sem `app.worker.tasks`**, e ha verificacao
exigindo isso.
"""
