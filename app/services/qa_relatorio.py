"""
services/qa_relatorio.py
========================

Relatorio do QA do curso e parecer de publicacao (Revvisa 2.0, QA-4).

O parecer sai SO das decisoes de quem revisou, nunca do que a IA achou
sozinha: achado recusado nao pesa, pedido do RQ contestado ("Discordo") nao
pesa. Por isso o relatorio so existe depois que a validacao e concluida.

Regra do parecer (proposta de 04/12/2026, a confirmar com o time de QA)
-----------------------------------------------------------------------
Parte da mesma regua de gravidade do kit (`qa-revvo/modelos/relatorio.html`):
alta = impede a publicacao; media = corrigir antes da beta; baixa = acabamento.

- **Nao publicar**: algum achado ACEITO de gravidade alta.
- **Publicar com ressalvas**: nenhum alto, mas ha achado medio aceito, pedido
  do RQ nao aplicado ou aplicado em parte (sem "Discordo"), ou problema na
  conferencia a mao.
- **Pode publicar**: o resto (so acabamento, ou nada).

A regra mora em `parecer()`, num lugar so, para mudar sem caçar condicao
espalhada.

O arquivo
---------
HTML unico, sem script, sem imagem e sem fonte externa: abre em qualquer
navegador, vai por e-mail e imprime em PDF. Os prints NAO entram: sao material
do cliente e expiram; o relatorio cita o nome do arquivo. Todo texto passa por
`html.escape` — o conteudo veio do curso do cliente, lido pela IA.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from app.db.models import RevisaoQA

_BRASILIA = timezone(timedelta(hours=-3))

NAO_PUBLICAR = "nao_publicar"
COM_RESSALVAS = "com_ressalvas"
PODE_PUBLICAR = "pode_publicar"

ROTULO_PARECER = {
    NAO_PUBLICAR: "Não publicar",
    COM_RESSALVAS: "Publicar com ressalvas",
    PODE_PUBLICAR: "Pode publicar",
}

_GRAVIDADES = (
    ("alta", "Alta: impede a publicação"),
    ("media", "Média: corrigir antes da beta"),
    ("baixa", "Baixa: acabamento"),
)
_STATUS_RQ = {"aplicado": "Aplicado", "em_parte": "Em parte",
              "nao_aplicado": "Não aplicado", "depende_de_fora": "Depende de terceiros"}
_CRITERIOS = (("rq", "Ajustes do RQ", 30), ("funcionalidade", "Funcionalidade", 25),
              ("conteudo", "Português e conteúdo", 20), ("responsividade", "Responsividade", 15),
              ("tecnico", "Técnico e acessibilidade", 10))
_ETAPAS = {"alfa": "Alfa", "beta": "Beta", "final": "Final"}


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def parecer(qa: RevisaoQA) -> dict[str, Any]:
    """O parecer e os motivos, em frases curtas para quem vai corrigir."""
    aceitos = [a for a in qa.achados if a.decisao == "aceito"]
    altos = sum(a.gravidade == "alta" for a in aceitos)
    medios = sum(a.gravidade == "media" for a in aceitos)
    baixos = sum(a.gravidade == "baixa" for a in aceitos)
    valem = [i for i in qa.rq_itens if i.decisao != "discordo"]
    nao_aplicados = sum(i.status == "nao_aplicado" for i in valem)
    em_parte = sum(i.status == "em_parte" for i in valem)
    problemas = sum(c.situacao == "problema" for c in qa.conferir)

    motivos = []
    if altos:
        motivos.append(_plural(altos, "achado de gravidade alta impede a publicação",
                               "achados de gravidade alta impedem a publicação"))
    if nao_aplicados:
        motivos.append(_plural(nao_aplicados, "pedido do RQ não foi aplicado",
                               "pedidos do RQ não foram aplicados"))
    if em_parte:
        motivos.append(_plural(em_parte, "pedido do RQ foi aplicado só em parte",
                               "pedidos do RQ foram aplicados só em parte"))
    if medios:
        motivos.append(_plural(medios, "achado de gravidade média para corrigir",
                               "achados de gravidade média para corrigir"))
    if problemas:
        motivos.append(_plural(problemas, "problema visto na conferência à mão",
                               "problemas vistos na conferência à mão"))

    if altos:
        codigo = NAO_PUBLICAR
    elif nao_aplicados or em_parte or medios or problemas:
        codigo = COM_RESSALVAS
    else:
        codigo = PODE_PUBLICAR
        motivos.append("Nenhum impedimento: " + (
            _plural(baixos, "ajuste de acabamento", "ajustes de acabamento")
            if baixos else "nenhum achado aceito") + ".")
    return {"codigo": codigo, "rotulo": ROTULO_PARECER[codigo], "motivos": motivos}


def nome_do_arquivo(qa: RevisaoQA) -> str:
    """Nome do download, so com caracteres seguros para o Content-Disposition."""
    base = f"relatorio-qa-{qa.pmf or qa.id}-r{qa.rodada}"
    return re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-")[:80] + ".html"


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

def _e(valor: Any) -> str:
    return html.escape("" if valor is None else str(valor), quote=True)


def _nota(valor: Any) -> str:
    if valor is None:
        return "–"
    return f"{float(valor):.1f}".replace(".", ",")


def _data(momento: datetime | None) -> str:
    if momento is None:
        return ""
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    # Horario de Brasilia (UTC-3; o Brasil nao tem horario de verao desde 2019).
    return momento.astimezone(_BRASILIA).strftime("%d/%m/%Y %H:%M")


_CSS = """
:root{--marca:#F8C020;--texto:#181818;--texto2:#5a5a57;--linha:#d9d9d4;--fundo:#f4f4f1;
--ok:#1e6b3f;--ok2:#e2f3e8;--aviso:#7a4b00;--aviso2:#fdf0d5;--erro:#a32020;--erro2:#fbe6e6}
*{box-sizing:border-box}body{margin:0;font:15px/1.55 system-ui,"Segoe UI",Roboto,sans-serif;color:var(--texto);background:var(--fundo)}
.wrap{max-width:960px;margin:0 auto;padding:0 24px}
header{background:#181818;color:#f2f2ef;padding:28px 0 24px;border-bottom:4px solid var(--marca)}
header .rotulo{color:var(--marca);font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase}
header h1{margin:6px 0 4px;font-size:26px;line-height:1.25}header p{margin:0;color:#b3b3ad}
header a{color:#f2f2ef}
main.wrap{padding-top:24px;padding-bottom:8px}.rola{overflow-x:auto}.rola table{min-width:560px}section{background:#fff;border:1px solid var(--linha);border-radius:12px;padding:20px;margin-bottom:16px}
h2{margin:0 0 12px;font-size:18px}h3{margin:16px 0 8px;font-size:15px}
.parecer{display:grid;grid-template-columns:auto 1fr;gap:20px;align-items:start;border-left:6px solid var(--linha)}
.parecer.nao_publicar{border-left-color:var(--erro);background:var(--erro2)}
.parecer.com_ressalvas{border-left-color:var(--aviso);background:var(--aviso2)}
.parecer.pode_publicar{border-left-color:var(--ok);background:var(--ok2)}
.parecer strong{display:block;font-size:22px}.parecer ul{margin:6px 0 0;padding-left:18px}
.nota{text-align:center}.nota b{display:block;font-size:44px;line-height:1;font-weight:800}.nota span{font-size:12px;color:var(--texto2)}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;vertical-align:top;padding:8px;border-bottom:1px solid var(--linha)}
th{font-size:12px;color:var(--texto2);font-weight:600}td.num{text-align:right;white-space:nowrap}
.chip{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.c-ok{background:var(--ok2);color:var(--ok)}.c-aviso{background:var(--aviso2);color:var(--aviso)}.c-erro{background:var(--erro2);color:var(--erro)}.c-neutro{background:#ebebe8;color:#4d4d4a}
.achados{list-style:none;margin:0;padding:0;display:grid;gap:8px}
.achado{border:1px solid var(--linha);border-left:4px solid #8a8a85;border-radius:8px;padding:10px 12px}
.achado.alta{border-left-color:var(--erro)}.achado.media{border-left-color:var(--aviso)}
.achado p{margin:4px 0 0;color:var(--texto2);font-size:14px}.meta{font-size:12px;color:var(--texto2);margin-top:4px}
.muted{color:var(--texto2)}footer.wrap{padding-top:8px;padding-bottom:32px;font-size:13px;color:var(--texto2)}
@media(max-width:640px){.parecer{grid-template-columns:1fr}.wrap{padding:0 14px}}
@media print{body{background:#fff}section{break-inside:avoid;border-color:#bbb}header{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""


def relatorio_html(qa: RevisaoQA, resultado: dict[str, Any] | None) -> str:
    """O relatorio inteiro, ja escapado. `resultado` e o JSON do kit (para a nota)."""
    p = parecer(qa)
    nota = (resultado or {}).get("nota") or {}
    criterios = nota.get("criterios") or {}
    aceitos = [a for a in qa.achados if a.decisao == "aceito"]
    recusados = [a for a in qa.achados if a.decisao == "recusado"]
    etapa = _ETAPAS.get(qa.etapa_projeto, qa.etapa_projeto)

    h: list[str] = []
    h.append(f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(f"Relatório de QA · {qa.cliente_nome} · PMF {qa.pmf or '—'} · rodada {qa.rodada}")}</title>
<style>{_CSS}</style></head><body>
<header><div class="wrap">
<span class="rotulo">Relatório de QA · PMF {_e(qa.pmf or "não informado")} · rodada {int(qa.rodada)} · etapa {_e(etapa)}</span>
<h1>{_e(qa.cliente_nome)} · {_e(qa.projeto_nome)}</h1>
<p>{_e(qa.ferramenta_autoria or "Ferramenta não informada")} · validado por {_e(qa.validado_por_email)} em {_e(_data(qa.validado_em))}</p>
<p><a href="{_e(qa.link_curso)}" rel="noopener noreferrer">{_e(qa.link_curso)}</a></p>
</div></header><main class="wrap">""")

    motivos = "".join(f"<li>{_e(m)}</li>" for m in p["motivos"])
    h.append(f"""<section class="parecer {_e(p['codigo'])}" aria-labelledby="t-parecer">
<div class="nota"><b>{_e(_nota(qa.nota_final))}</b><span>nota do QA</span></div>
<div><h2 id="t-parecer" style="margin:0">Parecer de publicação</h2><strong>{_e(p['rotulo'])}</strong><ul>{motivos}</ul>
{f'<p class="muted">{_e(nota.get("observacao"))}</p>' if nota.get("observacao") else ''}</div>
</section>""")

    # Achados aceitos: o que a producao precisa corrigir.
    h.append('<section aria-labelledby="t-achados"><h2 id="t-achados">O que corrigir</h2>')
    if not aceitos:
        h.append('<p class="muted">Nenhum achado aceito na validação.</p>')
    for gravidade, rotulo in _GRAVIDADES:
        lista = [a for a in aceitos if a.gravidade == gravidade]
        if not lista:
            continue
        h.append(f'<h3>{_e(rotulo)} · {len(lista)}</h3><ul class="achados">')
        for a in lista:
            meta = " · ".join(x for x in (
                _e(a.local) if a.local else "",
                f"corrige: {_e(a.responsavel)}" if a.responsavel else "",
                f"evidência: {_e(a.evidencia)}" if a.evidencia else "",
            ) if x)
            h.append(f'<li class="achado {_e(gravidade)}"><b>{_e(a.titulo)}</b>'
                     f'{f"<p>{_e(a.descricao)}</p>" if a.descricao else ""}'
                     f'{f"<div class=meta>{meta}</div>" if meta else ""}</li>')
        h.append("</ul>")
    h.append("</section>")

    if qa.rq_itens:
        h.append('<section aria-labelledby="t-rq"><h2 id="t-rq">Pedidos do RQ</h2>'
                 '<div class="rola"><table><thead><tr><th scope="col">Pedido</th><th scope="col">Local</th>'
                 '<th scope="col">No RQ</th><th scope="col">No curso</th><th scope="col">Observação</th></tr></thead><tbody>')
        classe = {"aplicado": "c-ok", "em_parte": "c-aviso", "nao_aplicado": "c-erro", "depende_de_fora": "c-neutro"}
        for i in qa.rq_itens:
            obs = []
            if i.diverge:
                obs.append('<span class="chip c-aviso">diverge do RQ</span>')
            if i.decisao == "discordo":
                obs.append(f"Contestado na validação: {_e(i.motivo)}")
            elif i.evidencia:
                obs.append(_e(i.evidencia))
            h.append(f"<tr><td>{_e(i.item_id)}. {_e(i.pedido)}</td><td>{_e(i.local or i.grupo or '')}</td>"
                     f"<td>{_e(i.status_rq or '–')}</td>"
                     f'<td><span class="chip {classe.get(i.status, "c-neutro")}">{_e(_STATUS_RQ.get(i.status, i.status))}</span></td>'
                     f"<td>{' '.join(obs)}</td></tr>")
        h.append("</tbody></table></div></section>")

    if qa.conferir:
        h.append('<section aria-labelledby="t-mao"><h2 id="t-mao">Conferido à mão</h2>'
                 '<table><thead><tr><th scope="col">Item</th><th scope="col">Resultado</th></tr></thead><tbody>')
        for c in qa.conferir:
            res = ('<span class="chip c-erro">Problema</span> ' + _e(c.nota)) if c.situacao == "problema" \
                else '<span class="chip c-ok">Ok</span>' + (f" {_e(c.nota)}" if c.nota else "")
            h.append(f"<tr><td>{_e(c.texto)}</td><td>{res}</td></tr>")
        h.append("</tbody></table></section>")

    if criterios:
        h.append('<section aria-labelledby="t-nota"><h2 id="t-nota">Nota por critério</h2>'
                 '<table><thead><tr><th scope="col">Critério</th><th scope="col">Peso</th><th scope="col">Nota</th></tr></thead><tbody>')
        for chave, rotulo, peso in _CRITERIOS:
            if chave in criterios:
                valor = criterios[chave]
                h.append(f"<tr><td>{_e(rotulo)}</td><td class=num>{peso}%</td>"
                         f"<td class=num><b>{_e(_nota(valor) if isinstance(valor, (int, float)) else 'não avaliado')}</b></td></tr>")
        h.append(f"<tr><td><b>Nota final</b></td><td class=num>100%</td><td class=num><b>{_e(_nota(qa.nota_final))}</b></td></tr>"
                 "</tbody></table></section>")

    if recusados:
        h.append('<section aria-labelledby="t-recusados"><h2 id="t-recusados">Recusados na validação</h2>'
                 '<p class="muted">O QA apontou, mas quem revisou recusou. Não pedem ação.</p><ul>')
        for a in recusados:
            h.append(f"<li>{_e(a.titulo)}: <span class=muted>{_e(a.motivo)}</span></li>")
        h.append("</ul></section>")

    h.append(f"""</main><footer class="wrap">QA do curso feito com IA e validado por {_e(qa.validado_por_email)}.
A IA não decide: cada achado deste relatório foi aceito por uma pessoa. Gerado pelo Revvisa 2.0 · pedido #{int(qa.id)}.</footer>
</body></html>""")
    return "\n".join(h)
