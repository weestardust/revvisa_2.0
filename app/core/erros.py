"""
Excecoes de dominio compartilhadas entre worker e servicos.

Por que este modulo existe (P7.1 / RF-052):
    `ErroProcessamento` e `RevisaoCancelada` nasceram dentro de
    `app/worker/tasks.py`, quando so o worker as levantava. A camada de
    provedor de IA (`app/services/ia.py`) precisa levantar as MESMAS
    excecoes — e o que garante que o tratamento de erro do worker continue
    valendo palavra por palavra depois da extracao. Importar `tasks` de
    dentro de `services` criaria import circular (`tasks` ja importa
    `services.ancoragem`), entao as classes desceram para ca.

    `tasks.py` continua exportando os dois nomes (`from app.core.erros
    import ...`), de modo que todo `from app.worker.tasks import
    ErroProcessamento` existente — por exemplo em `scripts/perfilar.py` —
    segue funcionando sem alteracao.
"""


class ErroProcessamento(Exception):
    """Erro de negocio na validacao/extracao — mensagem segura para logs."""


class RevisaoCancelada(Exception):
    """
    O usuario pediu o cancelamento e a tarefa parou por conta propria.

    Nao e erro: e desfecho pedido. Fica separado de ErroProcessamento para que
    o log nao registre falha e o status no banco nao seja sobrescrito — quem
    definiu o estado foi o endpoint de cancelamento.
    """
