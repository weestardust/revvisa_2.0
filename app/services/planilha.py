"""
app/services/planilha.py
========================

Uma funcao: deixar um valor apto a entrar numa celula de XLSX.

Por que existe (achado de 2026-08-03)
-------------------------------------
O `openpyxl` **levanta excecao** — `IllegalCharacterError` — ao receber caractere
de controle numa celula. Nao substitui, nao avisa: recusa. E o formato XLSX de
fato proibe a maior parte da faixa C0 (o XML por tras dele nao os representa).

O exportador de relatorio (`app/api/routers/relatorio.py`) escrevia
`trecho_original`, `sugestao` e `justificativa` direto na celula, sem filtro. Como
esses textos vem do **material do cliente**, bastava um curso com `\x0b` (tab
vertical — que editores de texto e conversores de PDF produzem) ou `\x0c` (form
feed) para a exportacao inteira falhar. E o XLSX e a entrega: o revisor manda esse
arquivo para o cliente.

Medido no banco em 2026-08-03: **0 dos 917 apontamentos** tem caractere de
controle. Por isso nunca estourou — e por isso tambem nao havia sinal nenhum de
que estouraria. E a mesma familia dos achados O.1–O.3: o sistema falharia sem
saber explicar, num caminho que ninguem exercita ate o dia em que o material do
cliente e diferente.

Descoberto de lado: escrevendo o arnes do gabarito (`scripts/gabarito.py`), o
teste de ida e volta da planilha falhou porque a chave de casamento usava `\x00`
como separador. A pergunta seguinte — "e o texto do curso, alguem filtra?" — e que
achou o defeito no caminho de producao.

O que a funcao faz, e o que ela nao faz
---------------------------------------
Remove os caracteres que o formato proibe e **preserva os tres que ele aceita**:
tab (`\t`), nova linha (`\n`) e retorno (`\r`) — sem isso, um trecho de duas
linhas viraria uma linha corrida na planilha, o que e perda de informacao real
para quem le o relatorio.

Nao trunca, nao normaliza acento e nao mexe em nada mais: o valor que sai tem de
ser o texto do cliente, e a unica alteracao aceitavel e a que o formato exige.
"""

# O que o XML do XLSX nao representa: faixa C0 menos tab/LF/CR, mais DEL.
# `openpyxl` usa a mesma faixa em `openpyxl.cell.cell.ILLEGAL_CHARACTERS_RE`;
# repetimos a definicao em vez de importar o privado dele para nao depender de
# detalhe interno de biblioteca num caminho de entrega.
_PROIBIDOS = frozenset(
    [chr(c) for c in range(0x00, 0x20) if chr(c) not in "\t\n\r"] + [chr(0x7F)]
)

_TRADUCAO = {ord(c): None for c in _PROIBIDOS}


def limpar_para_xlsx(valor):
    """
    Devolve `valor` pronto para uma celula de XLSX.

    Nao-textos passam intactos (numero, data, booleano e `None` sao aceitos pelo
    `openpyxl` como estao, e converter tudo para `str` estragaria a formatacao
    numerica da planilha).
    """
    if not isinstance(valor, str):
        return valor
    return valor.translate(_TRADUCAO)
