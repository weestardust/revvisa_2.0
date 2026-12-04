/* app/static/app.js
   ==================

   O JavaScript do Revvisa (repaginacao de 2026-09-08 sobre o sistema de
   revisao da Revvo). Um arquivo so, DE PROPOSITO: a CI le `app/static/app.js`
   por nome em varias verificacoes (lint de XSS, gerador de CSS, testes que
   exigem funcoes e strings especificas), e parti-lo em varios arquivos faria
   essas verificacoes olharem menos sem avisar. O que compensa isso e a
   organizacao interna, em modulos delimitados por cabecalhos:

     0. utilitarios          5. visao geral          10. entregas
     1. sessao e cliente HTTP 6. nova revisao         11. gestao (admin)
     2. aparencia (tema)     7. processando          12. perfil / minha senha
     3. popovers e modais    8. revisar: lista        13. inicializacao
     4. roteador             9. revisar: triagem

   Regras que valem no arquivo inteiro:
   - TODO dado que vira HTML passa por `esc()` (o conteudo vem do material do
     cliente e da IA: e entrada nao confiavel). O lint `verificar_html_seguro`
     confere cada `${...}` dentro de template com tag.
   - Nenhuma cor ou classe montada em tempo de execucao: o gerador de CSS
     varre este arquivo procurando nomes literais.
   - Controle nunca recebe `hidden`; esconde-se a secao que o contem.
   - Resposta antiga nao pode escrever por cima de outra revisao: toda carga
     assincrona confere `revisaoAtual`/`geracaoRota` antes de tocar na tela.
*/
"use strict";

/* =========================================================================
   0. Utilitarios
   ========================================================================= */
const API = '';                       // mesma origem: o FastAPI serve esta pagina
const CHAVE_TOKEN = 'scorm_token';    // nome da entrada no localStorage
const CHAVE_EMAIL = 'scorm_email';    // so para rotular o cabecalho na volta

const el = (id) => document.getElementById(id);
const mostrar = (id, visivel = true) => { const e = el(id); if (e) e.hidden = !visivel; };

/* Escapa texto antes de inserir no HTML. O conteudo vem do material do cliente
   e da IA, portanto e entrada nao confiavel (achado A.1). */
function esc(texto) {
  return String(texto == null ? '' : texto)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/* Dinheiro em dolar: os fornecedores cobram em USD e cotacao fixa envelhece. */
const usd = (v) => (v == null ? '—' : 'US$ ' + Number(v).toFixed(2));

function formatarTamanho(bytes) {
  const unidades = ['B', 'KB', 'MB', 'GB'];
  let i = 0, valor = bytes;
  while (valor >= 1024 && i < unidades.length - 1) { valor /= 1024; i++; }
  return valor.toFixed(i === 0 ? 0 : 1) + ' ' + unidades[i];
}

/* `pt-BR` explicito: o padrao vem do navegador, e 08/05 x 05/08 e pior que feio. */
function dataCurta(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d)) return '—';
  return d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric' })
       + ' ' + d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
}
function horaCurta(d) {
  return d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

/* Ate quando a revisao pode ser reaberta. Diz "expirada" em vez de numero
   negativo: a linha continua na lista porque sumir sem explicacao e o problema
   que a lista existe para resolver. */
function prazoDeRecuperacao(iso) {
  if (!iso) return { texto: 'sem prazo registrado', vencido: false, confiavel: false };
  const fim = new Date(iso);
  if (isNaN(fim)) return { texto: 'sem prazo registrado', vencido: false, confiavel: false };
  const dias = Math.ceil((fim - new Date()) / 86400000);
  if (dias < 0) return { texto: 'expirada', vencido: true, confiavel: true };
  if (dias === 0) return { texto: 'expira hoje', vencido: false, confiavel: true };
  if (dias === 1) return { texto: 'expira amanhã', vencido: false, confiavel: true };
  return { texto: 'até ' + fim.toLocaleDateString('pt-BR'), vencido: false, confiavel: true };
}

/* Formato do material, deduzido do nome do arquivo (o servidor nao devolve
   um campo proprio na lista). Link entra pelo endereco. */
function formatoDe(nome) {
  const n = String(nome || '').toLowerCase();
  if (/^https?:\/\//.test(n)) return 'Link';
  if (n.endsWith('.pptx')) return 'PPTX';
  if (n.endsWith('.docx')) return 'DOCX';
  if (n.endsWith('.srt')) return 'SRT';
  if (n.endsWith('.zip')) return 'ZIP / SCORM';
  return 'arquivo';
}

const STATUS_CONCLUIDOS = ['Concluido', 'Concluido Parcial'];
const STATUS_TERMINAIS = ['Concluido', 'Concluido Parcial', 'Falha'];
const ROTULO_STATUS_REVISAO = {
  'Pendente': 'Na fila',
  'Extraindo': 'Extraindo',
  'Revisando IA': 'Revisando texto',
  'Renderizando': 'Capturando telas',
  'Revisando Visual': 'Analisando telas',
  'Aplicando Ajustes': 'Aplicando ajustes',
  'Gerando Pacote': 'Gerando pacote',
  'Concluido': 'Concluída',
  'Concluido Parcial': 'Concluída parcial',
  'Falha': 'Falha',
};
/* Tabelas de classe por estado: o gerador de CSS colhe estes literais. */
const CORES_STATUS_REVISAO = {
  'Concluido': 'rv-pill rv-pill--ok',
  'Concluido Parcial': 'rv-pill rv-pill--aviso',
  'Falha': 'rv-pill rv-pill--erro',
  'Pendente': 'rv-pill rv-pill--contorno',
};
function classeStatusRevisao(status) {
  return CORES_STATUS_REVISAO[status] || 'rv-pill rv-pill--marca';
}
function rotuloStatusRevisao(status) {
  return ROTULO_STATUS_REVISAO[status] || status;
}

/* =========================================================================
   1. Sessao e cliente HTTP
   ========================================================================= */
/* Token no localStorage: adequado enquanto a CSP e `script-src 'self'` e o
   token vive 60 min (avaliacao no docs/tecnico/AVALIACAO-TOKEN-COOKIE.md). */
const pegarToken = () => localStorage.getItem(CHAVE_TOKEN);
const salvarToken = (t) => localStorage.setItem(CHAVE_TOKEN, t);
const limparToken = () => {
  localStorage.removeItem(CHAVE_TOKEN);
  localStorage.removeItem(CHAVE_EMAIL);
};
const pegarEmail = () => localStorage.getItem(CHAVE_EMAIL) || '';
const salvarEmail = (e) => localStorage.setItem(CHAVE_EMAIL, e);

/* Renovacao automatica: se o token esta na segunda metade da validade, pede um
   novo antes da requisicao. Uma renovacao por vez — o polling dispararia
   varias em paralelo e respostas fora de ordem gravariam token velho. */
let renovacaoEmCurso = null;

function segundosRestantes(token) {
  try {
    const corpo = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return corpo.exp - Math.floor(Date.now() / 1000);
  } catch (_) {
    return Infinity;   // ilegivel: nao tenta renovar, deixa o servidor recusar
  }
}

async function renovarSePreciso() {
  const token = pegarToken();
  if (!token) return;
  const restam = segundosRestantes(token);
  const validade = 60 * 60;                      // ACCESS_TOKEN_EXPIRE_MINUTES
  if (restam > validade / 2 || restam <= 0) return;
  if (renovacaoEmCurso) return renovacaoEmCurso;
  renovacaoEmCurso = (async () => {
    try {
      const r = await fetch(API + '/api/v1/auth/renovar', {
        method: 'POST',
        headers: { 'Authorization': 'Bearer ' + token }
      });
      if (r.ok) salvarToken((await r.json()).access_token);
    } catch (_) {
      /* Rede oscilou: segue com o token atual e tenta na proxima requisicao. */
    } finally {
      renovacaoEmCurso = null;
    }
  })();
  return renovacaoEmCurso;
}

/* Extrai a mensagem de erro do corpo do FastAPI (`detail` pode ser texto ou,
   num 422, uma lista de objetos — um por campo invalido). */
async function detalheDoErro(resposta) {
  let detalhe = 'Erro ' + resposta.status;
  try {
    const j = await resposta.json();
    if (typeof j.detail === 'string') {
      detalhe = j.detail;
    } else if (Array.isArray(j.detail)) {
      detalhe = j.detail
        .map((e) => {
          const campo = Array.isArray(e.loc) ? e.loc[e.loc.length - 1] : '';
          return campo ? `${campo}: ${e.msg}` : e.msg;
        })
        .filter(Boolean)
        .join('; ') || detalhe;
    } else if (j.detail) {
      detalhe = JSON.stringify(j.detail);
    }
  } catch (_) {}
  return detalhe;
}

async function api(caminho, opcoes = {}) {
  await renovarSePreciso();
  const cabecalhos = Object.assign({}, opcoes.headers || {});
  const token = pegarToken();
  if (token) cabecalhos['Authorization'] = 'Bearer ' + token;
  const resposta = await fetch(API + caminho, Object.assign({}, opcoes, { headers: cabecalhos }));
  // 401 = token ausente/expirado: volta ao login guardando o destino.
  if (resposta.status === 401) { sair(true); throw new Error('Sessão expirada. Entre novamente.'); }
  if (!resposta.ok) {
    const erro = new Error(await detalheDoErro(resposta));
    erro.status = resposta.status;
    throw erro;
  }
  return resposta;
}
const apiJson = (caminho, opcoes) => api(caminho, opcoes).then((r) => r.json());

/* Baixa um arquivo autenticado (XLSX, pacote): navegacao do navegador nao
   envia o Authorization, entao e fetch -> blob -> link de download. */
async function baixarArquivo(caminho, nomePadrao) {
  const resposta = await api(caminho);
  const blob = await resposta.blob();
  let nome = nomePadrao;
  const disposicao = resposta.headers.get('content-disposition') || '';
  const achado = /filename="?([^"]+)"?/.exec(disposicao);
  if (achado) nome = achado[1];
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = nome;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/* Botao ocupado: desabilita e troca o rotulo enquanto a promessa roda —
   retorno visivel e trava contra clique duplo, numa funcao so. */
async function comBotaoOcupado(botao, rotuloOcupado, fn) {
  const rotulo = botao ? botao.textContent : null;
  if (botao) { botao.disabled = true; botao.textContent = rotuloOcupado; }
  try {
    return await fn();
  } finally {
    if (botao) { botao.disabled = false; botao.textContent = rotulo; }
  }
}

/* Destino guardado quando a sessao expira: depois do login a pessoa volta
   para onde estava. So rota (hash), nunca operacao de escrita repetida. */
let rotaPendente = null;

function sair(porExpiracao = false) {
  if (porExpiracao && location.hash && location.hash !== '#/') rotaPendente = location.hash;
  limparToken();
  pararPolling();
  pararAtualizacaoDeLista();
  temAcessoCadastro = false;
  fecharPopovers();
  mostrar('app', false);
  mostrar('tela-login', true);
  if (porExpiracao) {
    el('erro-login').textContent = 'Sua sessão expirou. Entre novamente para continuar de onde parou.';
    mostrar('erro-login', true);
  }
  el('email').focus();
}

/* =========================================================================
   2. Aparencia: claro, escuro ou sistema
   =========================================================================
   Tres preferencias, e so tres. Persistencia LOCAL (localStorage), por usuario
   quando ha e-mail conhecido — o servidor nao guarda preferencia em
   2026-09-08, e o painel diz que a escolha nao sincroniza entre aparelhos.
   `tema.js` (no <head>) aplica a mesma chave antes da primeira pintura. */
const TEMAS = ['light', 'dark', 'system'];
const ROTULO_TEMA = { light: 'Claro', dark: 'Escuro', system: 'Sistema' };

function chaveTema() {
  const email = pegarEmail();
  return email ? 'revvisa_tema:' + email : 'revvisa_tema';
}
function lerTema() {
  try {
    const t = localStorage.getItem(chaveTema()) || localStorage.getItem('revvisa_tema');
    return TEMAS.indexOf(t) === -1 ? 'system' : t;
  } catch (_) { return 'system'; }
}
function aplicarTema(tema, gravar = true) {
  if (TEMAS.indexOf(tema) === -1) tema = 'system';
  if (tema === 'system') document.documentElement.removeAttribute('data-theme');
  else document.documentElement.setAttribute('data-theme', tema);
  if (gravar) {
    try {
      localStorage.setItem(chaveTema(), tema);
      localStorage.setItem('revvisa_tema', tema);   // vale tambem para a tela de login
    } catch (_) { /* sem armazenamento: vale so nesta pagina */ }
  }
  document.querySelectorAll('[data-tema]').forEach((b) =>
    b.setAttribute('aria-pressed', b.dataset.tema === tema ? 'true' : 'false'));
}

/* O painel e montado uma vez por conteiner (login e aplicacao), a partir de um
   template so. Nenhum dado interpolado: os rotulos vem de ROTULO_TEMA. */
function montarPainelAparencia(caixa) {
  const html = TEMAS.map((t) => `
    <button type="button" data-tema="${esc(t)}" aria-pressed="false">${esc(ROTULO_TEMA[t])}</button>`).join('');
  caixa.innerHTML = `
    <div class="rv-popover-cab">
      <div><h2 class="rv-h3">Aparência</h2><p>Vale para toda a interface neste navegador.</p></div>
    </div>
    <span class="rv-escolha-rotulo" id="${esc(caixa.id)}-rotulo">Modo</span>
    <div class="rv-escolha" role="group" aria-labelledby="${esc(caixa.id)}-rotulo">${html}</div>
    <p class="rv-popover-nota">A preferência fica guardada só neste navegador e não sincroniza entre dispositivos. “Sistema” acompanha o tema do seu aparelho.</p>`;
  caixa.querySelectorAll('[data-tema]').forEach((b) =>
    b.addEventListener('click', () => aplicarTema(b.dataset.tema)));
}

/* =========================================================================
   3. Popovers e modais
   ========================================================================= */
/* Popover = painel ancorado a um botao (aparencia, perfil). Fecha com Escape,
   clique fora, ou ao abrir outro. `aria-expanded` no botao acompanha. */
const POPOVERS = [
  ['btn-aparencia-login', 'popover-aparencia-login'],
  ['btn-aparencia', 'popover-aparencia'],
  ['btn-perfil', 'menu-perfil'],
];

function fecharPopovers(exceto) {
  POPOVERS.forEach(([botao, painel]) => {
    if (painel === exceto) return;
    const p = el(painel), b = el(botao);
    if (p) p.hidden = true;
    if (b) b.setAttribute('aria-expanded', 'false');
  });
}
function alternarPopover(botao, painel) {
  const p = el(painel), b = el(botao);
  const abrir = p.hidden;
  fecharPopovers(painel);
  p.hidden = !abrir;
  b.setAttribute('aria-expanded', abrir ? 'true' : 'false');
  if (abrir) {
    const primeiro = p.querySelector('button, input, select, textarea, a[href]');
    if (primeiro) primeiro.focus();
  }
}
POPOVERS.forEach(([botao, painel]) => {
  el(botao).addEventListener('click', () => alternarPopover(botao, painel));
});
document.addEventListener('click', (ev) => {
  const dentro = POPOVERS.some(([botao, painel]) =>
    el(painel).contains(ev.target) || el(botao).contains(ev.target));
  if (!dentro) fecharPopovers();
});

/* --- Modais ------------------------------------------------------------
   Um so mecanismo para o print da tela, a edicao, a confirmacao e a troca de
   senha: foco entra no primeiro controle util, fica preso (Tab circula dentro),
   Escape fecha, e o foco VOLTA ao acionador (WCAG 2.4.3). `aria-modal` sozinho
   fala com o leitor de tela e nao prende o Tab do navegador — dai o codigo. */
const modaisAbertos = [];   // pilha: {id, acionador, aoFechar}

function focaveisDe(raiz) {
  return [].slice.call(raiz.querySelectorAll(
    'a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])'
  )).filter((e) => !e.disabled && e.getClientRects().length > 0);
}

function abrirModal(id, opcoes = {}) {
  const modal = el(id);
  modaisAbertos.push({ id, acionador: opcoes.acionador || document.activeElement, aoFechar: opcoes.aoFechar });
  modal.hidden = false;
  const alvo = opcoes.focoInicial ? el(opcoes.focoInicial) : focaveisDe(modal)[0];
  if (alvo) alvo.focus();
}

function fecharModal(id) {
  const indice = modaisAbertos.map((m) => m.id).lastIndexOf(id);
  if (indice === -1) return;
  const [registro] = modaisAbertos.splice(indice, 1);
  el(id).hidden = true;
  if (registro.aoFechar) registro.aoFechar();
  /* O foco volta DEPOIS de quem fechou redesenhar a tela: quem devolve pode
     ser um id (a linha foi reconstruida) ou o proprio elemento. */
  const devolver = typeof registro.acionador === 'string'
    ? document.querySelector(registro.acionador)
    : registro.acionador;
  if (devolver && devolver.focus && document.contains(devolver)) devolver.focus();
}

function modalNoTopo() {
  return modaisAbertos.length ? el(modaisAbertos[modaisAbertos.length - 1].id) : null;
}

document.addEventListener('keydown', (ev) => {
  const modal = modalNoTopo();
  if (!modal) {
    if (ev.key === 'Escape') fecharPopovers();
    return;
  }
  if (ev.key === 'Escape') {
    ev.preventDefault();
    const botaoFechar = modal.querySelector('[data-fecha-modal]');
    if (botaoFechar) botaoFechar.click();
    return;
  }
  if (ev.key !== 'Tab') return;
  const focaveis = focaveisDe(modal);
  if (!focaveis.length) return;
  const primeiro = focaveis[0];
  const ultimo = focaveis[focaveis.length - 1];
  const atual = document.activeElement;
  if (!modal.contains(atual)) {
    ev.preventDefault();
    primeiro.focus();
  } else if (ev.shiftKey && atual === primeiro) {
    ev.preventDefault();
    ultimo.focus();
  } else if (!ev.shiftKey && atual === ultimo) {
    ev.preventDefault();
    primeiro.focus();
  }
});
// Clique no fundo escuro fecha o modal do topo (o conteudo nao propaga).
document.querySelectorAll('.rv-modal').forEach((m) => {
  m.addEventListener('click', (ev) => {
    if (ev.target !== m) return;
    const botaoFechar = m.querySelector('[data-fecha-modal]');
    if (botaoFechar) botaoFechar.click();
  });
});

/* Confirmacao e pergunta de texto, no lugar de confirm()/prompt(). Devolvem
   Promise; resolvem `false`/`null` em Cancelar, Escape ou clique fora. */
let resolverConfirmacao = null;

function confirmar({ titulo, texto, ok = 'Confirmar', perigo = false, acionador }) {
  return new Promise((resolve) => {
    if (resolverConfirmacao) resolverConfirmacao(false);
    resolverConfirmacao = resolve;
    el('confirmar-titulo').textContent = titulo;
    el('confirmar-texto').textContent = texto || '';
    mostrar('confirmar-campo-caixa', false);
    const btn = el('confirmar-ok');
    btn.textContent = ok;
    btn.className = perigo ? 'rv-botao rv-botao--erro' : 'rv-botao rv-botao--primario';
    abrirModal('modal-confirmar', { acionador, focoInicial: 'confirmar-cancelar',
      aoFechar: () => { if (resolverConfirmacao) { resolverConfirmacao(false); resolverConfirmacao = null; } } });
  });
}

function perguntarTexto({ titulo, texto, rotulo, valor = '', tipo = 'text', ok = 'Salvar', acionador }) {
  return new Promise((resolve) => {
    if (resolverConfirmacao) resolverConfirmacao(null);
    resolverConfirmacao = resolve;
    el('confirmar-titulo').textContent = titulo;
    el('confirmar-texto').textContent = texto || '';
    el('confirmar-campo-rotulo').textContent = rotulo;
    const campo = el('confirmar-campo');
    campo.type = tipo;
    campo.value = valor;
    mostrar('confirmar-campo-caixa', true);
    const btn = el('confirmar-ok');
    btn.textContent = ok;
    btn.className = 'rv-botao rv-botao--primario';
    abrirModal('modal-confirmar', { acionador, focoInicial: 'confirmar-campo',
      aoFechar: () => { if (resolverConfirmacao) { resolverConfirmacao(null); resolverConfirmacao = null; } } });
  });
}
el('form-confirmar').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const resolve = resolverConfirmacao;
  resolverConfirmacao = null;
  const comCampo = !el('confirmar-campo-caixa').hidden;
  const valor = comCampo ? el('confirmar-campo').value : true;
  fecharModal('modal-confirmar');
  if (resolve) resolve(valor);
});
el('confirmar-cancelar').setAttribute('data-fecha-modal', '');
el('confirmar-cancelar').addEventListener('click', () => fecharModal('modal-confirmar'));

/* =========================================================================
   4. Roteador (hash)
   =========================================================================
   `#/visao-geral`, `#/nova`, `#/processando`, `#/processando/12`,
   `#/revisar`, `#/revisar/12`, `#/entregas`, `#/gestao`, `#/gestao/regras`.
   Voltar/avancar/atualizar funcionam sem rota nova no servidor. */
const TELAS = {
  'visao-geral':          { tela: 'tela-visao',             nav: 'nav-visao',       busca: true },
  'nova':                 { tela: 'tela-upload',            nav: 'nav-nova' },
  'processando':          { tela: 'tela-processando-lista', nav: 'nav-processando', busca: true },
  'processando-detalhe':  { tela: 'tela-processando',       nav: 'nav-processando' },
  'revisar':              { tela: 'tela-revisar-lista',     nav: 'nav-revisao',     busca: true },
  'revisar-detalhe':      { tela: 'tela-resultados',        nav: 'nav-revisao' },
  'entregas':             { tela: 'tela-entregas',          nav: 'nav-entregas',    busca: true },
  'qa':                   { tela: 'tela-qa-lista',          nav: 'nav-qa' },          // Revvisa 2.0
  'qa-detalhe':           { tela: 'tela-qa',                nav: 'nav-qa' },
  'gestao':               { tela: 'painel-admin',           nav: 'nav-cadastro' },
  'nao-encontrada':       { tela: 'tela-nao-encontrada' },
  'sem-acesso':           { tela: 'tela-sem-acesso',        nav: 'nav-cadastro' },
};
let geracaoRota = 0;         // cresce a cada troca; cargas antigas se reconhecem e param
let rotaSilenciosa = false;  // troca de hash feita pela propria tela: nao recarrega

function lerRota() {
  const bruto = (location.hash || '').replace(/^#\/?/, '');
  const partes = bruto.split('/').filter(Boolean);
  return { nome: partes[0] || 'visao-geral', parametro: partes[1] || '' };
}

function navegar(caminho) {
  const novo = '#/' + caminho.replace(/^\/+/, '');
  if (location.hash === novo) aplicarRota();
  else location.hash = novo;
}

/* Troca o hash sem disparar a carga da rota (a tela ja esta montada). */
function sincronizarHash(caminho) {
  const novo = '#/' + caminho;
  if (location.hash === novo) return;
  rotaSilenciosa = true;
  location.hash = novo;
}

function mostrarTela(nome) {
  const cfg = TELAS[nome];
  document.querySelectorAll('#conteudo > section[data-tela]').forEach((s) => {
    s.hidden = s.id !== cfg.tela;
  });
  document.querySelectorAll('.rv-nav-item').forEach((b) => {
    b.setAttribute('aria-current', cfg.nav && b.id === cfg.nav ? 'page' : 'false');
  });
  mostrar('busca-caixa', !!cfg.busca);
  fecharPopovers();
  const conteudo = el('conteudo');
  if (conteudo) conteudo.scrollTop = 0;
  window.scrollTo(0, 0);
}

function aplicarRota() {
  if (rotaSilenciosa) { rotaSilenciosa = false; return; }
  if (!pegarToken()) return;
  const { nome, parametro } = lerRota();
  geracaoRota += 1;
  const geracao = geracaoRota;
  pararPolling();
  pararAtualizacaoDeLista();
  sairDoModoFila(false);

  switch (nome) {
    case 'visao-geral':
      mostrarTela('visao-geral'); carregarVisaoGeral(geracao); break;
    case 'nova':
      mostrarTela('nova'); prepararNovaRevisao(); break;
    case 'processando':
      if (parametro) { mostrarTela('processando-detalhe'); iniciarProcessamento(Number(parametro)); }
      else { mostrarTela('processando'); carregarListaProcessando(geracao); }
      break;
    case 'revisar':
      if (parametro) { mostrarTela('revisar-detalhe'); abrirRevisao(Number(parametro), geracao); }
      else { mostrarTela('revisar'); carregarListaRevisar(geracao); }
      break;
    case 'entregas':
      mostrarTela('entregas'); carregarEntregas(geracao); break;
    case 'qa':   // Revvisa 2.0: QA do curso
      if (parametro) { mostrarTela('qa-detalhe'); abrirQa(Number(parametro), geracao); }
      else { mostrarTela('qa'); carregarListaQa(geracao); }
      break;
    case 'gestao':
      if (temAcessoCadastro) { mostrarTela('gestao'); abrirGestao(parametro); }
      else if (acessoCadastroDecidido) { mostrarTela('sem-acesso'); }
      else { mostrarTela('gestao'); abrirGestao(parametro); }   // ainda decidindo: o 403 corrige
      break;
    default:
      mostrarTela('nao-encontrada');
  }
  atualizarContextoTopo();
}
window.addEventListener('hashchange', aplicarRota);

document.querySelectorAll('.rv-nav-item[data-rota]').forEach((b) =>
  b.addEventListener('click', () => navegar(b.dataset.rota)));
el('btn-404-inicio').addEventListener('click', () => navegar('visao-geral'));
el('btn-403-inicio').addEventListener('click', () => navegar('visao-geral'));
el('btn-visao-nova').addEventListener('click', () => navegar('nova'));

/* O contexto da barra superior: onde estou e qual material esta aberto. */
function atualizarContextoTopo() {
  const caixa = el('contexto-topo');
  caixa.textContent = '';
  const { nome, parametro } = lerRota();
  const partes = [];
  const rotulos = {
    'visao-geral': 'Visão geral', 'nova': 'Nova revisão', 'processando': 'Processando',
    'revisar': 'Revisar', 'entregas': 'Entregas', 'gestao': 'Gestão',
    'qa': 'QA do curso',
  };
  partes.push({ texto: rotulos[nome] || 'Revvisa', forte: !parametro });
  if (parametro && (nome === 'revisar' || nome === 'processando')) {
    const rev = revisaoDoCache(Number(parametro));
    if (rev) {
      partes.push({ texto: rev.projeto_nome, forte: false });
      partes.push({ texto: rev.nome_arquivo_original, forte: true });
    } else {
      partes.push({ texto: 'revisão #' + Number(parametro), forte: true });
    }
  }
  partes.forEach((p, i) => {
    if (i > 0) {
      const seta = document.createElement('span');
      seta.className = 'rv-seta';
      seta.setAttribute('aria-hidden', 'true');
      seta.textContent = '›';
      caixa.appendChild(seta);
    }
    const e = document.createElement(p.forte ? 'strong' : 'span');
    e.textContent = p.texto;
    caixa.appendChild(e);
  });
}

/* Busca local: filtra a lista da tela atual por nome do arquivo ou projeto.
   E comportamento real e so isso — nao ha busca no servidor. */
let termoBusca = '';
let timerBusca = null;
el('busca').addEventListener('input', () => {
  clearTimeout(timerBusca);
  timerBusca = setTimeout(() => {
    termoBusca = el('busca').value.trim().toLowerCase();
    const { nome } = lerRota();
    if (nome === 'visao-geral') desenharVisaoGeral();
    else if (nome === 'processando') desenharListaProcessando();
    else if (nome === 'revisar') desenharListaRevisar();
    else if (nome === 'entregas') desenharEntregas();
  }, 120);
});
function casaBusca(r) {
  if (!termoBusca) return true;
  return String(r.nome_arquivo_original || '').toLowerCase().includes(termoBusca)
    || String(r.projeto_nome || '').toLowerCase().includes(termoBusca);
}

/* =========================================================================
   5. Estado compartilhado: a lista de revisoes e a visao geral
   =========================================================================
   `GET /api/v1/revisoes` (RF-022) e a fonte de tudo que lista revisoes: visao
   geral, processando, revisar e entregas. Uma carga, um cache, quatro leituras
   — quatro chamadas iguais divergiriam no meio de uma atualizacao. */
let cacheRevisoes = [];
let cacheRevisoesEm = 0;
let timerLista = null;
let arquivoEscolhido = null;
let revisaoAtual = null;
let timerPolling = null;
let apontamentosCache = [];
let ultimoStatus = null;      // /status da revisao aberta na triagem

function revisaoDoCache(id) {
  return cacheRevisoes.find((r) => r.id === id) || null;
}

/* O "caminho de volta" (2026-08-05): fechar a pagina nao descarta nada, e a
   pergunta de quem volta e "ainda da para recuperar a minha?" — por isso cada
   linha traz o prazo. O limite de 50 e da tela; a API aceita ate 100. */
async function carregarHistorico(forcar = false) {
  if (!forcar && cacheRevisoes.length && Date.now() - cacheRevisoesEm < 4000) return cacheRevisoes;
  const revisoes = await apiJson('/api/v1/revisoes?limite=50');
  cacheRevisoes = revisoes;
  cacheRevisoesEm = Date.now();
  atualizarContadoresNav();
  return revisoes;
}

const emAndamento = (r) => STATUS_TERMINAIS.indexOf(r.status) === -1;
const concluida = (r) => STATUS_CONCLUIDOS.indexOf(r.status) !== -1;

function atualizarContadoresNav() {
  const proc = cacheRevisoes.filter(emAndamento).length;
  const decidir = cacheRevisoes.filter((r) => concluida(r) && r.total_pendentes > 0).length;
  const c1 = el('nav-processando-contador');
  const c2 = el('nav-revisar-contador');
  c1.textContent = String(proc);
  c1.hidden = proc === 0;
  c1.setAttribute('aria-label', proc + ' em processamento');
  c2.textContent = String(decidir);
  c2.hidden = decidir === 0;
  c2.setAttribute('aria-label', decidir + ' aguardando decisão');
}

/* Atualizacao periodica das listas enquanto ha revisao em andamento — so na
   tela que a mostra, e parada ao sair dela (nada de polling acumulado). */
function pararAtualizacaoDeLista() {
  if (timerLista) { clearInterval(timerLista); timerLista = null; }
}
function programarAtualizacaoDeLista(fn, ms = 8000) {
  pararAtualizacaoDeLista();
  if (cacheRevisoes.some(emAndamento)) timerLista = setInterval(fn, ms);
}

/* Linha de revisao das listas. Todo dado passa por esc()/Number(). O botao
   leva `data-abrir` (o id) e a tela decide o destino pelo status. */
function linhaRevisao(r, acaoRotulo) {
  const prazo = prazoDeRecuperacao(r.data_expiracao);
  const classes = classeStatusRevisao(r.status);
  const pendentes = Number(r.total_pendentes);
  const total = Number(r.total_apontamentos);
  const rotulo = acaoRotulo || (emAndamento(r) ? 'Acompanhar' : (r.status === 'Falha' ? 'Ver motivo' : (pendentes > 0 ? 'Decidir' : 'Abrir')));
  return `
    <div class="rv-linha">
      <div>
        <strong>${esc(r.nome_arquivo_original)}</strong>
        <small>${esc(r.projeto_nome)} · ${esc(formatoDe(r.nome_arquivo_original))} · ${esc(dataCurta(r.data_criacao))} · #${Number(r.id)}</small>
      </div>
      <div class="rv-celula">${emAndamento(r)
        ? esc(rotuloStatusRevisao(r.status))
        : (pendentes > 0
            ? `<strong class="rv-quebra">${Number(pendentes)} por decidir</strong> de ${Number(total)}`
            : `${Number(total)} apontamento(s)`)}</div>
      <div class="rv-celula"><span class="${classes}">${esc(rotuloStatusRevisao(r.status))}</span>${prazo.confiavel ? ` <span class="rv-mini">· ${esc(prazo.texto)}</span>` : ''}</div>
      <div class="rv-linha-acoes">
        <button type="button" class="rv-botao rv-botao--pequeno" data-abrir="${Number(r.id)}">${esc(rotulo)}</button>
      </div>
    </div>`;
}

/* Delegacao unica para todo botao `data-abrir` da pagina: a lista e remontada
   a cada atualizacao e ouvintes presos as linhas antigas vazariam. */
document.addEventListener('click', (ev) => {
  const botao = ev.target.closest('[data-abrir]');
  if (!botao) return;
  abrirRevisaoPorStatus(Number(botao.dataset.abrir));
});
function abrirRevisaoPorStatus(id) {
  const r = revisaoDoCache(id);
  if (r && emAndamento(r)) navegar('processando/' + id);
  else if (r && r.status === 'Falha') navegar('processando/' + id);
  else navegar('revisar/' + id);
}

/* --- Visao geral -------------------------------------------------------- */
async function carregarVisaoGeral(geracao) {
  mostrar('erro-visao', false);
  const hoje = new Date();
  el('visao-data').textContent = 'Hoje, ' + hoje.toLocaleDateString('pt-BR', { day: 'numeric', month: 'long' });
  if (!cacheRevisoes.length) {
    el('visao-metricas').innerHTML = '<div class="rv-metrica"><span class="rv-esqueleto"></span></div>'.repeat(4);
  }
  try {
    await carregarHistorico(true);
  } catch (erro) {
    if (geracao !== geracaoRota) return;
    el('erro-visao').textContent = 'Não foi possível carregar as revisões: ' + erro.message;
    mostrar('erro-visao', true);
    el('visao-metricas').innerHTML = '';
    return;
  }
  if (geracao !== geracaoRota) return;
  desenharVisaoGeral();
  programarAtualizacaoDeLista(() => carregarVisaoGeral(geracao));
}

function desenharVisaoGeral() {
  const todas = cacheRevisoes;
  const decidir = todas.filter((r) => concluida(r) && r.total_pendentes > 0);
  const processando = todas.filter(emAndamento);
  const falhas = todas.filter((r) => r.status === 'Falha' || r.status === 'Concluido Parcial');
  const pendentes = decidir.reduce((s, r) => s + Number(r.total_pendentes), 0);
  const concluidas = todas.filter(concluida);

  const metrica = (rotulo, valor, nota, destaque) => `
    <div class="rv-metrica${destaque ? ' rv-metrica--acao' : ''}">
      <span>${esc(rotulo)}</span><strong>${Number(valor)}</strong><small>${esc(nota)}</small>
    </div>`;
  el('visao-metricas').innerHTML = [
    metrica('Aguardando sua decisão', pendentes,
      decidir.length ? `em ${decidir.length} revisão(ões) concluída(s)` : 'nenhuma decisão pendente', pendentes > 0),
    metrica('Em processamento', processando.length,
      processando.length ? 'atualiza sozinho enquanto você está aqui' : 'nada em andamento', false),
    metrica('Concluídas', concluidas.length, 'com relatório disponível em Entregas', false),
    metrica('Falhas e parciais', falhas.length,
      falhas.length ? 'exigem atenção' : 'nenhuma registrada', falhas.length > 0),
  ].join('');

  const filtro = (lista) => lista.filter(casaBusca);
  const ordemPendentes = (a, b) => Number(b.total_pendentes) - Number(a.total_pendentes) || b.id - a.id;

  const desenharLista = (id, itens, vazio, rotuloAcao) => {
    el(id).innerHTML = itens.length
      ? itens.map((r) => linhaRevisao(r, rotuloAcao)).join('')
      : `<p class="rv-fraco py-3">${esc(vazio)}</p>`;
  };
  desenharLista('visao-decidir', filtro(decidir).sort(ordemPendentes).slice(0, 8),
    'Nenhuma revisão concluída espera decisão.', 'Decidir');
  el('visao-decidir-nota').textContent = decidir.length > 8 ? `mostrando 8 de ${decidir.length} · veja todas em Revisar` : 'ordenadas por pendências';
  desenharLista('visao-processando', filtro(processando), 'Nenhuma revisão em processamento.', 'Acompanhar');
  el('visao-processando-nota').textContent = processando.length ? 'toque em Acompanhar para ver a etapa' : '';
  mostrar('visao-falhas-bloco', falhas.length > 0);
  desenharLista('visao-falhas', filtro(falhas).slice(0, 6), 'Nenhuma.', null);
  el('visao-falhas-nota').textContent = 'o motivo aparece ao abrir';
  desenharLista('visao-recentes', filtro(todas).slice(0, 10), todas.length ? 'Nenhuma revisão corresponde ao filtro.' : 'Nenhuma revisão ainda. A primeira que você enviar aparece aqui.', null);
  el('visao-recentes-nota').textContent = todas.length >= 50
    ? 'as 50 mais recentes que você pode ver'
    : (todas.length ? `${todas.length} revisão(ões) que você pode ver` : '');
}
el('btn-visao-atualizar').addEventListener('click', () =>
  comBotaoOcupado(el('btn-visao-atualizar'), 'Atualizando…', () => carregarVisaoGeral(geracaoRota)));

/* =========================================================================
   6. Nova revisao
   ========================================================================= */
/* Os projetos que a pessoa pode operar, guardados em memoria: cada item ja traz
   `cliente_id` e `cliente_nome`, entao filtrar por cliente e um `filter`, nao
   uma requisicao. Trocar de cliente nao fala com o servidor. */
let meusProjetos = [];

async function carregarProjetos() {
  const seletorCliente = el('cliente');
  const seletorProjeto = el('projeto');
  const clienteAnterior = seletorCliente.value;
  const projetoAnterior = seletorProjeto.value;
  try {
    /* As duas listas de uma vez. `allSettled` e nao `all`: a de clientes e a
       que permite escolher um cliente SEM projeto (o caminho de "Criar
       projeto"), e se ela falhar a tela ainda serve para trabalhar nos
       projetos que a pessoa ja tem. */
    const [respProjetos, respClientes] = await Promise.allSettled([
      apiJson('/api/v1/meus-projetos'),
      apiJson('/api/v1/clientes'),
    ]);
    if (respProjetos.status === 'rejected') throw respProjetos.reason;
    meusProjetos = respProjetos.value;

    let clientes;
    if (respClientes.status === 'fulfilled') {
      clientes = respClientes.value.map((c) => ({ id: c.cliente_id, nome: c.nome }));
    } else {
      /* Degrada para os clientes que aparecem nos proprios projetos: perde os
         clientes sem projeto, mantem a tela utilizavel. */
      console.error('Lista de clientes indisponível; usando a dos projetos.', respClientes.reason);
      const vistos = new Map();
      meusProjetos.forEach((p) => vistos.set(p.cliente_id, p.cliente_nome));
      clientes = [...vistos.entries()].map(([id, nome]) => ({ id, nome }));
    }
    clientes.sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR'));

    seletorCliente.innerHTML = clientes.length
      ? '<option value="">Selecione…</option>' + clientes.map(
          (c) => `<option value="${Number(c.id)}">${esc(c.nome)}</option>`).join('')
      : '<option value="">Nenhum cliente cadastrado ainda</option>';
    /* Um cliente so: escolhe sozinho. Obrigar a abrir um menu de uma opcao e
       trabalho sem decisao. */
    if (clientes.length === 1) seletorCliente.value = String(clientes[0].id);
    else if (clienteAnterior) seletorCliente.value = clienteAnterior;
    preencherProjetosDoCliente(projetoAnterior);
  } catch (erro) {
    seletorCliente.innerHTML = `<option value="">Erro ao carregar: ${esc(erro.message)}</option>`;
    seletorProjeto.innerHTML = '<option value="">—</option>';
  }
  avaliarBotaoEnviar();
}

/* Preenche o segundo campo com os projetos do cliente escolhido. Sem cliente,
   ele fica explicitamente vazio: um `<select>` habilitado e vazio parece
   defeito, e um desabilitado nao diz por que. */
function preencherProjetosDoCliente(manter) {
  const clienteId = el('cliente').value;
  const seletor = el('projeto');
  const ajuda = el('projeto-ajuda');

  if (!clienteId) {
    seletor.innerHTML = '<option value="">Escolha o cliente primeiro</option>';
    ajuda.textContent = 'Só aparecem os projetos aos quais você tem acesso.';
    avaliarBotaoEnviar();
    return;
  }
  const doCliente = meusProjetos.filter((p) => String(p.cliente_id) === String(clienteId));
  if (!doCliente.length) {
    /* Cliente existe e a pessoa nao tem projeto nele — o caso que o link
       "Criar projeto" resolve, e por isso a frase aponta para ele em vez de
       so constatar o vazio. */
    seletor.innerHTML = '<option value="">Nenhum projeto seu neste cliente</option>';
    ajuda.textContent = 'Você ainda não tem projeto neste cliente. Use “Criar projeto” abaixo — '
      + 'quem cria fica com acesso a ele.';
    avaliarBotaoEnviar();
    return;
  }
  seletor.innerHTML = '<option value="">Selecione…</option>' + doCliente.map(
    (p) => `<option value="${Number(p.projeto_id)}">${esc(p.projeto_nome)}</option>`).join('');
  ajuda.textContent = 'Só aparecem os projetos aos quais você tem acesso.';
  if (manter && doCliente.some((p) => String(p.projeto_id) === String(manter))) {
    seletor.value = String(manter);
  } else if (doCliente.length === 1) {
    seletor.value = String(doCliente[0].projeto_id);
  }
  avaliarBotaoEnviar();
}

el('cliente').addEventListener('change', () => {
  preencherProjetosDoCliente();
  /* O painel de regras segue o PROJETO; trocar de cliente zera a escolha, e a
     lista que estava na tela deixa de valer. */
  mensagemRegraCurso('');
  carregarRegrasDoCurso();
});
el('projeto').addEventListener('change', () => {
  avaliarBotaoEnviar();
  /* A faixa e limpa AQUI, e nao dentro de `carregarRegrasDoCurso`: a mensagem
     fala de um projeto, e trocar de projeto a torna falsa. Limpar na recarga
     apagaria a confirmacao que a propria acao acabou de escrever — foi o
     defeito que as tres verificacoes vermelhas apontaram. */
  mensagemRegraCurso('');
  carregarRegrasDoCurso();
});

function prepararNovaRevisao() {
  if (el('projeto').options.length <= 1) carregarProjetos();
  atualizarAvisoEscopo();
  avaliarBotaoEnviar();
  carregarRegrasDoCurso();
}

/* =========================================================================
   6b. Regras deste projeto, na tela de envio (2026-09-08)
   =========================================================================
   Tres rotas em `/api/v1/projetos/{id}/regras`, abertas a quem tem VINCULO com
   o projeto — nao e area de Admin. Ficam aqui, e nao no Cadastro, por dois
   motivos: o Cadastro so existe para o Admin, e a pergunta "este termo precisa
   entrar" nasce no minuto em que a pessoa escolhe o material.

   O que a tela NAO oferece, de proposito:
   - `nao_negociavel`: essa marca INVERTE a precedencia (regra da casa marcada
     assim vence a do projeto). Continua sendo do Admin;
   - `escopo`: o servidor assume `Texto`, o unico escopo em que regra de termo
     faz sentido. Oferecer Visual/Interface criaria regra que nunca casa;
   - editar a recomendacao: o contrato tem POST e DELETE, nao PATCH. Trocar o
     texto e desativar e criar de novo.

   Limite do contrato que a tela precisa DECLARAR: o GET devolve so as regras
   ATIVAS, entao desativar FAZ A LINHA SUMIR. Sem dizer isso, quem desativa
   procura a linha riscada e nao acha. */
const TIPOS_REGRA = [
  'Termo Proibido', 'Termo Preferencial', 'Termo Obrigatorio',
  'Padrao de Escrita', 'Padrao de Interface',
];
/* Espelha `TipoRegra` do servidor, que recusa valor fora do enum — divergencia
   falha alto em vez de gravar lixo. Uma lista so, lida pelo formulario do
   Cadastro e por este: duas listas divergiriam. */
function opcoesDeTipoDeRegra() {
  return TIPOS_REGRA.map((t) => `<option value="${esc(t)}">${esc(t)}</option>`).join('');
}

const ROTULO_NIVEL_REGRA = {
  projeto: 'deste projeto', cliente: 'do cliente', casa: 'padrão da casa',
};
const CORES_NIVEL_REGRA = {
  projeto: 'rv-pill rv-pill--ok rv-pill--mini',
  cliente: 'rv-pill rv-pill--marca rv-pill--mini',
  casa: 'rv-pill rv-pill--contorno rv-pill--mini',
};

/* De qual projeto e a lista que esta na tela. Sem isto, trocar de projeto duas
   vezes depressa deixaria a resposta da primeira escrever por cima da segunda —
   a tela mostraria o catalogo de um projeto sob o nome de outro. */
let projetoDasRegras = null;

function mensagemRegraCurso(texto, erro) {
  const p = el('rc-msg');
  p.textContent = texto || '';
  p.className = 'rv-alerta' + (texto ? (erro ? ' rv-alerta--erro' : ' rv-alerta--ok') : '');
  p.hidden = !texto;
}

async function carregarRegrasDoCurso() {
  const projetoId = el('projeto').value;
  if (!projetoId) {
    mensagemRegraCurso('');
    projetoDasRegras = null;
    mostrar('bloco-regras-curso', false);
    return;
  }
  projetoDasRegras = projetoId;
  mostrar('bloco-regras-curso', true);
  if (!el('rc-tipo').options.length) el('rc-tipo').innerHTML = opcoesDeTipoDeRegra();
  el('regras-curso-contagem').textContent = 'consultando…';
  try {
    const regras = await apiJson('/api/v1/projetos/' + encodeURIComponent(projetoId) + '/regras');
    if (projetoDasRegras !== projetoId) return;   // a pessoa ja trocou de projeto
    desenharRegrasDoCurso(regras);
  } catch (erro) {
    if (projetoDasRegras !== projetoId) return;
    /* 404 aqui e "voce nao tem vinculo com este projeto" — a MESMA resposta que
       o servidor da para projeto inexistente, de proposito (403 confirmaria a
       existencia). A frase cobre os dois casos sem escolher um. */
    el('regras-curso-contagem').textContent = erro.status === 404
      ? 'Não foi possível ler as regras: este projeto não existe ou você não tem acesso a ele.'
      : 'Não foi possível ler as regras deste projeto: ' + erro.message;
  }
}

function desenharRegrasDoCurso(regras) {
  const doProjeto = regras.filter((r) => r.editavel).length;
  el('regras-curso-contagem').textContent = regras.length
    ? `${regras.length} regra(s) valem neste projeto · ${doProjeto} que você mantém`
    : 'Nenhuma regra alcança este projeto ainda.';

  const lista = el('lista-regras-curso');
  lista.innerHTML = '';
  if (!regras.length) {
    const li = document.createElement('li');
    li.className = 'rv-fraco';
    li.textContent = 'Nada aqui ainda. A primeira que você criar vale a partir da próxima revisão deste projeto.';
    lista.appendChild(li);
    return;
  }
  regras.forEach((r) => {
    const li = document.createElement('li');
    const nivel = document.createElement('span');
    nivel.className = CORES_NIVEL_REGRA[r.nivel] || CORES_NIVEL_REGRA.casa;
    nivel.textContent = ROTULO_NIVEL_REGRA[r.nivel] || r.nivel;
    if (!r.editavel) nivel.title = 'Mantida por quem administra o Revvisa.';

    const texto = document.createElement('span');
    texto.className = 'rv-nome';
    texto.textContent = `${r.termo} → ${r.recomendacao}`;
    texto.title = `${r.tipo} · severidade ${r.severidade}`;

    li.append(nivel, texto);

    /* Botao SO no que o servidor marcou como editavel. Isto nao e a protecao —
       o 404 do DELETE e —, e sim nao oferecer o que seria recusado. */
    if (r.editavel) {
      const acoes = document.createElement('span');
      acoes.className = 'rv-acoes-linha';
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'rv-link';
      btn.textContent = 'desativar';
      btn.addEventListener('click', () => desativarRegraDoCurso(r, btn));
      acoes.appendChild(btn);
      li.appendChild(acoes);
    }
    lista.appendChild(li);
  });
}

async function desativarRegraDoCurso(regra, botao) {
  const ok = await confirmar({
    titulo: `Desativar a regra "${regra.termo}"?`,
    texto: 'Ela deixa de entrar no pedido à IA a partir da próxima revisão e SAI desta lista, '
      + 'que mostra só as regras ativas. As revisões que já rodaram guardam o catálogo que valeu nelas.',
    ok: 'Desativar', perigo: true, acionador: botao,
  });
  if (!ok) return;
  const projetoId = el('projeto').value;
  try {
    await comBotaoOcupado(botao, 'desativando…', () =>
      api(`/api/v1/projetos/${encodeURIComponent(projetoId)}/regras/${Number(regra.id)}`, { method: 'DELETE' }));
    mensagemRegraCurso(`Regra "${regra.termo}" desativada.`, false);
    await carregarRegrasDoCurso();
  } catch (erro) {
    mensagemRegraCurso(erro.message, true);
  }
}

el('btn-regras-curso').addEventListener('click', () => {
  const corpo = el('regras-curso-corpo');
  const abrir = corpo.hidden;
  mostrar('regras-curso-corpo', abrir);
  el('btn-regras-curso').textContent = abrir ? 'Recolher' : 'Ver e editar';
  el('btn-regras-curso').setAttribute('aria-expanded', abrir ? 'true' : 'false');
});

el('form-regra-curso').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const projetoId = el('projeto').value;
  if (!projetoId) return;
  const corpo = {
    tipo: el('rc-tipo').value,
    termo: el('rc-termo').value.trim(),
    recomendacao: el('rc-recomendacao').value.trim(),
    severidade: el('rc-severidade').value,
  };
  try {
    await comBotaoOcupado(ev.submitter, 'Adicionando…', () =>
      apiJson('/api/v1/projetos/' + encodeURIComponent(projetoId) + '/regras', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(corpo),
      }));
    el('rc-termo').value = '';
    el('rc-recomendacao').value = '';
    mensagemRegraCurso(`Regra criada: "${corpo.termo}". Vale a partir da próxima revisão deste projeto.`, false);
    await carregarRegrasDoCurso();
    el('rc-termo').focus();
  } catch (erro) {
    /* O 409 do servidor nomeia o termo que ja existe e diz o que fazer;
       reescrever aqui perderia isso. */
    mensagemRegraCurso(erro.message, true);
  }
});

/* --- Novo projeto pela tela de envio (2026-09-07) ----------------------
   Quem revisa cria o projeto onde vai trabalhar, em cliente existente ou novo;
   o servidor vincula quem criou. Depois de criar, o seletor recarrega com o
   projeto novo ja escolhido. */
const NP_NOVO_CLIENTE = '__novo__';

async function carregarClientesParaNovoProjeto() {
  const sel = el('np-cliente');
  try {
    const clientes = await apiJson('/api/v1/clientes');
    sel.innerHTML = '<option value="">Escolha o cliente…</option>' + clientes.map(
      (c) => `<option value="${Number(c.cliente_id)}">${esc(c.nome)}</option>`
    ).join('') + `<option value="${esc(NP_NOVO_CLIENTE)}">+ Novo cliente…</option>`;
  } catch (erro) {
    sel.innerHTML = `<option value="">Erro ao carregar: ${esc(erro.message)}</option>`;
  }
}
function npMensagem(texto) {
  const p = el('np-msg');
  p.textContent = texto || '';
  p.hidden = !texto;
}
el('btn-novo-projeto').addEventListener('click', async () => {
  const form = el('form-novo-projeto');
  form.hidden = !form.hidden;
  el('btn-novo-projeto').setAttribute('aria-expanded', form.hidden ? 'false' : 'true');
  npMensagem('');
  if (!form.hidden) {
    await carregarClientesParaNovoProjeto();
    /* Herda o cliente ja escolhido acima: quem chegou aqui vindo de "nenhum
       projeto seu neste cliente" nao deve ter de escolher o mesmo cliente
       de novo. */
    const clienteEscolhido = el('cliente').value;
    if (clienteEscolhido
        && [...el('np-cliente').options].some((o) => o.value === clienteEscolhido)) {
      el('np-cliente').value = clienteEscolhido;
      el('np-nome').focus();
    } else {
      el('np-cliente').focus();
    }
  }
});
el('np-cancelar').addEventListener('click', () => {
  el('form-novo-projeto').hidden = true;
  el('btn-novo-projeto').setAttribute('aria-expanded', 'false');
  npMensagem('');
  el('btn-novo-projeto').focus();
});
el('np-cliente').addEventListener('change', () => {
  const novo = el('np-cliente').value === NP_NOVO_CLIENTE;
  el('np-cliente-novo').hidden = !novo;
  if (novo) el('np-cliente-nome').focus();
});
el('form-novo-projeto').addEventListener('submit', async (evento) => {
  evento.preventDefault();
  npMensagem('');
  const escolha = el('np-cliente').value;
  const corpo = { nome: el('np-nome').value.trim() };
  if (escolha === NP_NOVO_CLIENTE) {
    corpo.cliente_nome = el('np-cliente-nome').value.trim();
  } else if (escolha) {
    corpo.cliente_id = Number(escolha);
  } else {
    npMensagem('Escolha o cliente ou crie um novo.');
    return;
  }
  try {
    await comBotaoOcupado(evento.submitter, 'Criando…', async () => {
      const r = await api('/api/v1/projetos', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(corpo),
      });
      const novo = await r.json();
      await carregarProjetos();
      /* O POST devolve o cliente junto, entao os dois campos vao para o projeto
         recem-criado — inclusive quando o cliente tambem acabou de nascer e
         nao estava na lista de antes. */
      el('cliente').value = String(novo.cliente_id);
      preencherProjetosDoCliente(novo.projeto_id);
      el('projeto').value = String(novo.projeto_id);
      /* Atribuir `value` NAO dispara `change`, e quem depende da troca de
         projeto (hoje o painel de regras) ficaria sem saber — o painel nao
         aparecia depois de criar o projeto. Disparar o evento faz este caminho
         passar pelo MESMO ponto que a escolha manual, em vez de repetir aqui a
         lista de quem precisa ser avisado. */
      el('projeto').dispatchEvent(new Event('change'));
    });
    el('form-novo-projeto').hidden = true;
    el('btn-novo-projeto').setAttribute('aria-expanded', 'false');
    el('np-nome').value = '';
    el('np-cliente-nome').value = '';
    avaliarBotaoEnviar();
    el('projeto').focus();
  } catch (erro) {
    npMensagem(erro.message);
  }
});

/* --- Abas por tipo de entrega (2026-08-01) ------------------------------
   Agrupadas pelo que a pessoa RECEBE DE VOLTA, nao pela extensao. `formatos`
   espelha `_EXTENSOES_ACEITAS` do upload.py (o teste compara os dois). */
const TIPOS_ENTRADA = [
  {
    id: 'roteiro',
    rotulo: 'Roteiro',
    formatos: ['.pptx', '.docx', '.srt'],
    dica: '.pptx, .docx ou .srt',
    contrato: 'Revisão de texto. Você recebe o relatório e o arquivo corrigido para baixar.',
  },
  {
    id: 'publicado',
    rotulo: 'Curso publicado',
    formatos: ['.zip'],
    dica: '.zip publicado para web (não precisa ser SCORM)',
    aceitaUrl: true,
    contrato: 'Revisão de texto do curso já publicado — por endereço web ou pacote. '
            + 'Você recebe apenas o relatório: nesta fase não há pacote corrigido para baixar.',
  },
  {
    id: 'scorm',
    rotulo: 'Pacote SCORM',
    formatos: ['.zip'],
    dica: '.zip com imsmanifest.xml',
    contrato: 'Revisão completa. Você recebe o relatório e o pacote SCORM corrigido, '
            + 'pronto para publicar no LMS.',
  },
];
let tipoEntrada = TIPOS_ENTRADA[0];

/* O que ESTA instalacao faz, dito pelo servidor (P0.3/P0.4). Nasce fechado:
   enquanto a resposta nao chega, a tela nao oferece a entrada por endereco. */
let capacidades = {
  entrada_por_url: false,
  analise_visual: { extensoes_sem_suporte: [], condicionais: {}, avisos: {} },
};

async function carregarCapacidades() {
  try {
    const r = await api('/api/v1/capacidades');
    if (r.ok) capacidades = await r.json();
  } catch (e) {
    /* Sem resposta, o padrao fechado vale. */
  }
  selecionarTipoEntrada(tipoEntrada.id);
  atualizarAvisoDeFormato();
}

function extensaoEmFoco() {
  if (arquivoEscolhido && arquivoEscolhido.name) {
    const ponto = arquivoEscolhido.name.lastIndexOf('.');
    if (ponto > 0) return arquivoEscolhido.name.slice(ponto).toLowerCase();
  }
  if (tipoEntrada && tipoEntrada.formatos && tipoEntrada.formatos.length === 1) {
    return tipoEntrada.formatos[0].toLowerCase();
  }
  return null;
}

/* P0.3 — a caixa "Telas" nao pode ficar marcavel num formato em que a analise
   visual nao roda: marcar e nao receber nada seria lido como "olharam e esta
   tudo bem". Quem decide e o SERVIDOR; desabilitar e cortesia. */
function atualizarAvisoDeFormato() {
  const caixa = el('esc-telas');
  const nota = el('aviso-visual-formato');
  if (!caixa || !nota) return;
  const visual = capacidades.analise_visual || {};
  const sem = visual.extensoes_sem_suporte || [];
  const condicionais = visual.condicionais || {};
  const avisos = visual.avisos || {};
  const ext = extensaoEmFoco();
  if (ext && sem.indexOf(ext) !== -1) {
    // Desmarca ANTES de desabilitar: caixa desabilitada mantem o valor.
    caixa.checked = false;
    caixa.disabled = true;
    nota.textContent = avisos[ext] || 'A análise de telas não está disponível para este formato.';
    mostrar('aviso-visual-formato', true);
  } else if (ext && condicionais[ext]) {
    caixa.disabled = false;
    nota.textContent = condicionais[ext];
    mostrar('aviso-visual-formato', true);
  } else {
    caixa.disabled = false;
    nota.textContent = '';
    mostrar('aviso-visual-formato', false);
  }
  atualizarAvisoEscopo();
}

function montarAbasEntrada() {
  const caixa = el('abas-entrada');
  caixa.innerHTML = '';
  TIPOS_ENTRADA.forEach((tipo, indice) => {
    const botao = document.createElement('button');
    botao.type = 'button';
    botao.id = `aba-${tipo.id}`;
    botao.setAttribute('role', 'tab');
    botao.textContent = tipo.rotulo;
    botao.className = 'rv-aba';
    botao.addEventListener('click', () => selecionarTipoEntrada(tipo.id));
    // Setas navegam entre abas (WCAG 2.1.1), como um tablist anuncia.
    botao.addEventListener('keydown', (evento) => {
      const passo = evento.key === 'ArrowRight' ? 1 : evento.key === 'ArrowLeft' ? -1 : 0;
      if (!passo) return;
      evento.preventDefault();
      const alvoAba = TIPOS_ENTRADA[(indice + passo + TIPOS_ENTRADA.length) % TIPOS_ENTRADA.length];
      selecionarTipoEntrada(alvoAba.id);
      el(`aba-${alvoAba.id}`).focus();
    });
    caixa.appendChild(botao);
  });
  selecionarTipoEntrada(tipoEntrada.id);
}

function selecionarTipoEntrada(id) {
  const escolhido = TIPOS_ENTRADA.find((t) => t.id === id);
  if (!escolhido) return;
  tipoEntrada = escolhido;
  TIPOS_ENTRADA.forEach((tipo) => {
    const botao = el(`aba-${tipo.id}`);
    if (!botao) return;
    const ativo = tipo.id === id;
    botao.setAttribute('aria-selected', ativo ? 'true' : 'false');
    botao.tabIndex = ativo ? 0 : -1;   // Tab entra e sai do grupo uma vez; setas percorrem
  });
  el('contrato-entrada').textContent = escolhido.contrato;
  el('formatos-aceitos').textContent = `${escolhido.dica} · até 1 GB`;
  el('arquivo').setAttribute('accept', escolhido.formatos.join(','));
  // O campo de endereco so existe onde faz sentido E se o servidor disser que
  // a entrada por endereco esta ligada (o 403 do endpoint e a protecao).
  const ofereceUrl = !!escolhido.aceitaUrl && !!capacidades.entrada_por_url;
  mostrar('area-url', ofereceUrl);
  mostrar('ou-arquivo', ofereceUrl);
  if (arquivoEscolhido) {
    const atual = arquivoEscolhido;
    removerArquivo();
    escolherArquivo(atual);
  }
  atualizarAvisoDeFormato();
}

/* --- Arquivo: arrastar, escolher, validar ------------------------------ */
const area = el('area-solta');
area.addEventListener('click', (ev) => {
  if (ev.target.closest('label, input')) return;   // o label ja abre o seletor
  el('arquivo').click();
});
el('arquivo').addEventListener('change', (ev) => escolherArquivo(ev.target.files[0]));
['dragenter', 'dragover'].forEach((evento) => area.addEventListener(evento, (ev) => {
  ev.preventDefault();
  area.classList.add('rv-solta--ativa');
}));
['dragleave', 'drop'].forEach((evento) => area.addEventListener(evento, (ev) => {
  ev.preventDefault();
  area.classList.remove('rv-solta--ativa');
}));
area.addEventListener('drop', (ev) => escolherArquivo(ev.dataTransfer.files[0]));

/* Espelha MAX_UPLOAD_BYTES do servidor (padrao 1 GB, configuravel por
   variavel). A checagem aqui e retorno imediato; quem manda e o servidor. */
const LIMITE_BYTES = 1024 * 1024 * 1024;

function escolherArquivo(arquivo) {
  mostrar('erro-upload', false);
  if (!arquivo) return;
  const nomeBaixo = arquivo.name.toLowerCase();
  if (!tipoEntrada.formatos.some((ext) => nomeBaixo.endsWith(ext))) {
    return falharUpload(
      `Para "${tipoEntrada.rotulo}", envie ${tipoEntrada.dica}. `
      + 'Se o material for de outro tipo, troque o tipo de material acima.'
    );
  }
  if (arquivo.size > LIMITE_BYTES) {
    return falharUpload(`O arquivo tem ${formatarTamanho(arquivo.size)} e excede o limite de 1 GB.`);
  }
  arquivoEscolhido = arquivo;
  el('nome-arquivo').textContent = arquivo.name;
  el('tamanho-arquivo').textContent = formatarTamanho(arquivo.size) + ' · ' + formatoDe(arquivo.name);
  mostrar('info-arquivo', true);
  atualizarAvisoDeFormato();
  avaliarBotaoEnviar();
}
function removerArquivo() {
  arquivoEscolhido = null;
  el('arquivo').value = '';
  mostrar('info-arquivo', false);
  atualizarAvisoDeFormato();
  avaliarBotaoEnviar();
}
function falharUpload(mensagem) {
  el('erro-upload').textContent = mensagem;
  mostrar('erro-upload', true);
  removerArquivo();
}
el('btn-remover').addEventListener('click', (ev) => {
  ev.stopPropagation();
  removerArquivo();
});

/* --- Escopo ------------------------------------------------------------- */
function escopoEscolhido() {
  return {
    texto: el('esc-texto').checked,
    telas: el('esc-telas').checked,
    parecer: el('esc-parecer').checked,
    qa: el('esc-qa').checked,          // Revvisa 2.0: roda no PC de quem revisa
  };
}
/* Revvisa 2.0: so o QA marcado = pedido de QA sem arquivo (so o link). */
const soQa = (e) => e.qa && !e.texto && !e.telas && !e.parecer;
const linkQaValido = () => /^https?:\/\/\S{4,}/i.test(el('qa-link').value.trim());

function atualizarAvisoEscopo() {
  const e = escopoEscolhido();
  const aviso = el('esc-aviso');
  mostrar('bloco-qa', e.qa);
  // So o QA: nao ha arquivo a enviar — a area de arquivo sai e o botao diz o
  // que vai acontecer. (Ninguem mais mexe em `area-solta`; conferido.)
  mostrar('area-solta', !soQa(e));
  if (!enviando) el('btn-enviar').textContent = soQa(e) ? 'Pedir QA do curso' : 'Iniciar revisão';
  if (!e.texto && !e.telas && !e.parecer && !e.qa) {
    aviso.textContent = 'Escolha ao menos uma análise. Sem nenhuma não há o que revisar.';
    aviso.className = 'rv-alerta rv-alerta--erro';
    return;
  }
  const partes = [];
  if (soQa(e)) {
    partes.push('Só o QA do curso: não precisa de arquivo, basta o link. O texto não será revisado pelo servidor.');
  } else if (!e.texto) {
    partes.push('Sem a revisão de texto não haverá ajuste para aplicar no arquivo — o resultado será só um relatório.');
  }
  if (e.telas) partes.push('Em curso publicado, telas que só aparecem depois de o aluno interagir não são capturadas.');
  if (e.qa && !linkQaValido()) partes.push('Para o QA, informe o link do curso publicado (começando com https://).');
  aviso.textContent = partes.join(' ');
  aviso.className = partes.length ? 'rv-alerta' : 'rv-ajuda';
}
['esc-texto', 'esc-telas', 'esc-parecer', 'esc-qa'].forEach((id) => {
  el(id).addEventListener('change', () => { atualizarAvisoEscopo(); avaliarBotaoEnviar(); });
});
el('qa-link').addEventListener('input', () => { atualizarAvisoEscopo(); avaliarBotaoEnviar(); });

let enviando = false;
function avaliarBotaoEnviar() {
  const temProjeto = !!el('projeto').value;
  const e = escopoEscolhido();
  const temEscopo = e.texto || e.telas || e.parecer;   // o servidor recusa com 400; barrar aqui evita subir 1 GB
  const qaOk = !e.qa || linkQaValido();
  // So QA: nao ha arquivo para subir; basta projeto e link.
  const podeEnviar = soQa(e) ? (temProjeto && qaOk) : (arquivoEscolhido && temProjeto && temEscopo && qaOk);
  el('btn-enviar').disabled = enviando || !podeEnviar;
  el('btn-enviar-url').disabled = enviando || !(el('url-curso').value.trim() && temProjeto && temEscopo);
}
el('url-curso').addEventListener('input', avaliarBotaoEnviar);

/* Envio por endereco: quem baixa e o servidor, nao ha progresso a medir. */
el('btn-enviar-url').addEventListener('click', async () => {
  const url = el('url-curso').value.trim();
  if (!url || !el('projeto').value || enviando) return;
  enviando = true;
  await renovarSePreciso();
  mostrar('erro-upload', false);
  try {
    await comBotaoOcupado(el('btn-enviar-url'), 'Baixando…', async () => {
      const resposta = await (await api('/api/v1/upload/url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          projeto_id: Number(el('projeto').value),
          url,
          revisar_texto: el('esc-texto').checked,
          revisar_telas: el('esc-telas').checked,
          revisar_parecer: el('esc-parecer').checked,
        }),
      })).json();
      el('url-curso').value = '';
      navegar('processando/' + resposta.revisao_id);
    });
  } catch (erro) {
    falharUpload(erro.message || 'Não foi possível baixar o curso desse endereço.');
  } finally {
    enviando = false;
    avaliarBotaoEnviar();
  }
});

/* Envio com progresso: XMLHttpRequest e a unica forma de medir o upload no
   navegador, e com 1 GB ele leva minutos. Este e o progresso da TRANSFERENCIA;
   o da revisao fica na tela Processando. */
el('btn-enviar').addEventListener('click', async () => {
  const escolhaQa = escopoEscolhido();
  // Revvisa 2.0: so o QA marcado — nao ha arquivo; o pedido vai direto.
  if (soQa(escolhaQa)) {
    if (!el('projeto').value || enviando) return;
    enviando = true;
    mostrar('erro-upload', false);
    try {
      await comBotaoOcupado(el('btn-enviar'), 'Criando o pedido…', async () => {
        const qa = await criarPedidoQa(null);
        limparCamposQa();
        navegar('qa/' + qa.id);
      });
    } catch (erro) {
      falharUpload(erro.message || 'Não foi possível criar o pedido de QA.');
    } finally {
      enviando = false;
      avaliarBotaoEnviar();
    }
    return;
  }
  if (!arquivoEscolhido || !el('projeto').value || enviando) return;
  enviando = true;
  await renovarSePreciso();   // o XHR nao passa por api(); renova antes
  mostrar('erro-upload', false);
  mostrar('bloco-envio', true);
  el('btn-enviar').disabled = true;
  el('btn-enviar').textContent = 'Enviando…';

  const escolha = escopoEscolhido();
  const dados = new FormData();
  dados.append('projeto_id', el('projeto').value);
  dados.append('arquivo', arquivoEscolhido);
  dados.append('revisar_texto', escolha.texto);
  dados.append('revisar_telas', escolha.telas);
  dados.append('revisar_parecer', escolha.parecer);

  const xhr = new XMLHttpRequest();
  xhr.open('POST', API + '/api/v1/upload/scorm');
  xhr.setRequestHeader('Authorization', 'Bearer ' + pegarToken());
  xhr.upload.addEventListener('progress', (ev) => {
    if (!ev.lengthComputable) return;
    const pct = Math.round((ev.loaded / ev.total) * 100);
    el('pct-upload').textContent = pct + '%';
    el('barra-upload').style.width = pct + '%';
    el('barra-upload-trilho').setAttribute('aria-valuenow', String(pct));
  });
  const encerrar = () => {
    enviando = false;
    mostrar('bloco-envio', false);
    el('barra-upload').style.width = '0%';
    el('pct-upload').textContent = '0%';
    el('barra-upload-trilho').setAttribute('aria-valuenow', '0');
    el('btn-enviar').textContent = 'Iniciar revisão';
    avaliarBotaoEnviar();
  };
  xhr.addEventListener('load', () => {
    encerrar();
    if (xhr.status === 401) return sair(true);
    if (xhr.status >= 200 && xhr.status < 300) {
      const resposta = JSON.parse(xhr.responseText);
      removerArquivo();
      // Revvisa 2.0: com o QA marcado, o pedido de QA nasce ligado a esta
      // revisao. Se ele falhar, a revisao de texto ja foi enviada — dizer as
      // duas coisas, para ninguem reenviar o arquivo.
      if (escolha.qa) {
        criarPedidoQa(resposta.revisao_id)
          .then((qa) => { limparCamposQa(); navegar('qa/' + qa.id); })
          .catch((erro) => falharUpload(`A revisão #${Number(resposta.revisao_id)} foi enviada, mas o pedido de QA não foi criado: ${erro.message || 'erro desconhecido'}. Peça o QA de novo em QA do curso.`));
        return;
      }
      navegar('processando/' + resposta.revisao_id);
      return;
    }
    let detalhe = 'Falha no envio (HTTP ' + xhr.status + ').';
    try { const j = JSON.parse(xhr.responseText); if (typeof j.detail === 'string') detalhe = j.detail; } catch (_) {}
    falharUpload(detalhe);
  });
  xhr.addEventListener('error', () => { encerrar(); falharUpload('Erro de rede durante o envio.'); });
  xhr.send(dados);
});

/* =========================================================================
   7. Processando
   ========================================================================= */
const ETAPAS = ['Na fila', 'Extraindo textos', 'Revisando com IA', 'Finalizando', 'Concluído'];

/* --- Lista -------------------------------------------------------------- */
async function carregarListaProcessando(geracao) {
  mostrar('erro-proc-lista', false);
  try {
    await carregarHistorico(true);
  } catch (erro) {
    if (geracao !== geracaoRota) return;
    el('erro-proc-lista').textContent = 'Não foi possível carregar: ' + erro.message;
    mostrar('erro-proc-lista', true);
    return;
  }
  if (geracao !== geracaoRota) return;
  desenharListaProcessando();
  programarAtualizacaoDeLista(() => carregarListaProcessando(geracao), 5000);
}
function desenharListaProcessando() {
  const ativas = cacheRevisoes.filter(emAndamento).filter(casaBusca);
  const falhas = cacheRevisoes.filter((r) => r.status === 'Falha').filter(casaBusca).slice(0, 8);
  el('proc-lista').innerHTML = ativas.map((r) => linhaRevisao(r, 'Acompanhar')).join('');
  mostrar('proc-lista-vazio', ativas.length === 0);
  mostrar('proc-falhas-bloco', falhas.length > 0);
  el('proc-falhas').innerHTML = falhas.map((r) => linhaRevisao(r, 'Ver motivo')).join('');
}
el('btn-proc-atualizar').addEventListener('click', () =>
  comBotaoOcupado(el('btn-proc-atualizar'), 'Atualizando…', () => carregarListaProcessando(geracaoRota)));
el('btn-proc-lista').addEventListener('click', () => navegar('processando'));

/* --- Detalhe ------------------------------------------------------------ */
let pollingRevisaoId = null;
let vistoEmAndamento = false;   // houve ao menos um status nao terminal nesta visita
let cancelamentoPedido = false;

function pararPolling() {
  if (timerPolling) { clearInterval(timerPolling); timerPolling = null; }
  pollingRevisaoId = null;
}

function desenharTrilha(etapaAtual, falhou) {
  el('trilha').innerHTML = ETAPAS.map((rotulo, i) => {
    let classes, bola;
    if (falhou && i === etapaAtual) {
      classes = 'rv-passo rv-passo--falhou';
      bola = '<span class="rv-passo-marca" aria-hidden="true">!</span>';
    } else if (i < etapaAtual) {
      classes = 'rv-passo rv-passo--feito';
      bola = '<span class="rv-passo-marca" aria-hidden="true"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="m4.5 12.75 6 6 9-13.5"/></svg></span>';
    } else if (i === etapaAtual) {
      classes = 'rv-passo rv-passo--agora';
      bola = `<span class="rv-passo-marca" aria-hidden="true">${Number(i + 1)}</span>`;
    } else {
      classes = 'rv-passo rv-passo--futuro';
      bola = `<span class="rv-passo-marca" aria-hidden="true">${Number(i + 1)}</span>`;
    }
    const estado = falhou && i === etapaAtual ? 'Falhou' : (i < etapaAtual ? 'Concluído' : (i === etapaAtual ? 'Agora' : 'A seguir'));
    return `<li class="${classes}">${bola}<div><strong>${esc(rotulo)}</strong></div><span class="rv-mini">${esc(estado)}</span></li>`;
  }).join('');
}

function iniciarProcessamento(revisaoId) {
  revisaoAtual = revisaoId;
  pollingRevisaoId = revisaoId;
  vistoEmAndamento = false;
  cancelamentoPedido = false;
  const rev = revisaoDoCache(revisaoId);
  el('proc-id').textContent = '#' + revisaoId;
  el('proc-arquivo').textContent = rev ? rev.nome_arquivo_original : 'Revisão #' + revisaoId;
  el('proc-subtitulo').textContent = rev ? `${rev.projeto_nome} · ${formatoDe(rev.nome_arquivo_original)} · enviada em ${dataCurta(rev.data_criacao)}` : '';
  el('proc-etapa-titulo').textContent = 'Consultando o servidor…';
  el('proc-atualizado').textContent = '';
  el('proc-dados').innerHTML = '';
  mostrar('erro-proc', false);
  mostrar('proc-detalhe', false);
  mostrar('proc-parada', false);
  mostrar('barra-proc', true);
  mostrar('proc-cancelar-caixa', true);
  mostrar('proc-fim', false);
  desenharTrilha(0, false);
  consultarStatus(revisaoId);
  if (timerPolling) clearInterval(timerPolling);
  timerPolling = setInterval(() => consultarStatus(revisaoId), 3000);
  if (!rev) carregarHistorico(true).then(() => {
    const r = revisaoDoCache(revisaoId);
    if (r && pollingRevisaoId === revisaoId) {
      el('proc-arquivo').textContent = r.nome_arquivo_original;
      el('proc-subtitulo').textContent = `${r.projeto_nome} · ${formatoDe(r.nome_arquivo_original)} · enviada em ${dataCurta(r.data_criacao)}`;
      atualizarContextoTopo();
    }
  }).catch(() => {});
}

function desenharDadosDaRevisao(s) {
  const itens = [
    ['Status', rotuloStatusRevisao(s.status)],
    ['Etapa', s.etapa_rotulo || ETAPAS[s.etapa] || '—'],
    ['Apontamentos até agora', String(Number(s.total_apontamentos || 0))],
  ];
  if (s.custo_usd != null) itens.push(['Custo estimado até agora', usd(s.custo_usd)]);
  el('proc-dados').innerHTML = itens.map(([rotulo, valor]) => `
    <div class="rv-doc" style="grid-template-columns: minmax(0,1fr) auto">
      <dt class="rv-fraco">${esc(rotulo)}</dt><dd class="font-semibold rv-quebra">${esc(valor)}</dd>
    </div>`).join('');
}

async function consultarStatus(revisaoId) {
  try {
    const s = await apiJson('/api/v1/revisoes/' + revisaoId + '/status');
    if (pollingRevisaoId !== revisaoId) return;   // a tela ja mudou de revisao
    const falhou = s.status === 'Falha';
    if (!s.terminal) vistoEmAndamento = true;
    desenharTrilha(falhou ? 2 : s.etapa, falhou);
    el('proc-etapa-titulo').textContent = falhou
      ? 'O processamento não foi concluído'
      : (s.terminal ? 'Revisão concluída' : (s.etapa_rotulo || ETAPAS[s.etapa] || 'Processando'));
    el('proc-atualizado').textContent = 'atualizado às ' + horaCurta(new Date());
    el('proc-arquivo').textContent = s.nome_arquivo_original || el('proc-arquivo').textContent;
    desenharDadosDaRevisao(s);

    if (s.etapa_detalhe) {
      el('proc-detalhe').textContent = s.etapa_detalhe;
      mostrar('proc-detalhe', true);
    } else {
      mostrar('proc-detalhe', false);
    }
    /* ROB-4: "possivelmente travada" — aviso, nao veredito; some quando o
       worker volta a dar sinal. */
    if (s.aviso_parada) {
      el('proc-parada').textContent = s.aviso_parada;
      mostrar('proc-parada', true);
    } else if (cancelamentoPedido && !s.terminal) {
      el('proc-parada').textContent = 'Cancelamento pedido. Aguardando o processamento parar no servidor — a confirmação aparece aqui.';
      mostrar('proc-parada', true);
    } else {
      mostrar('proc-parada', false);
    }

    if (!s.terminal) return;   // continua o polling

    pararPolling();
    mostrar('barra-proc', false);
    mostrar('proc-detalhe', false);
    mostrar('proc-parada', false);
    mostrar('proc-cancelar-caixa', false);
    carregarHistorico(true).catch(() => {});

    if (falhou) {
      /* `s.erro` e o motivo real, gravado pelo worker e ja em portugues. O texto
         generico e so para revisoes anteriores a 2026-08-01. */
      el('erro-proc').textContent = s.erro
        || 'O processamento não foi concluído e o motivo não ficou registrado '
         + '(revisão anterior ao registro de motivo). Quem opera o servidor tem o detalhe no log do worker.';
      mostrar('erro-proc', true);
      mostrar('proc-fim', true);
      mostrar('btn-proc-abrir', false);
      return;
    }
    mostrar('erro-proc', false);
    if (vistoEmAndamento) {
      // Quem acompanhou ate o fim vai direto para a triagem.
      navegar('revisar/' + revisaoId);
      return;
    }
    mostrar('proc-fim', true);
    mostrar('btn-proc-abrir', true);
  } catch (erro) {
    if (pollingRevisaoId !== revisaoId) return;
    pararPolling();
    mostrar('barra-proc', false);
    el('erro-proc').textContent = erro.message;
    mostrar('erro-proc', true);
    mostrar('proc-cancelar-caixa', false);
    mostrar('proc-fim', true);
    mostrar('btn-proc-abrir', false);
  }
}

/* Cancelamento e cooperativo: o pedido vai ao servidor e o worker para no
   proximo checkpoint. Pedido != confirmado, e a tela mostra os dois estados. */
el('btn-cancelar').addEventListener('click', async () => {
  if (!revisaoAtual) return;
  const ok = await confirmar({
    titulo: 'Cancelar esta revisão?',
    texto: 'O processamento em andamento será descartado. O que já foi gasto com a IA não é devolvido.',
    ok: 'Cancelar revisão', perigo: true, acionador: el('btn-cancelar'),
  });
  if (!ok) return;
  const id = revisaoAtual;
  try {
    await comBotaoOcupado(el('btn-cancelar'), 'Cancelando…', async () => {
      await apiJson('/api/v1/revisoes/' + id + '/cancelar', { method: 'POST' });
    });
    cancelamentoPedido = true;
    mostrar('proc-cancelar-caixa', false);
    consultarStatus(id);
  } catch (erro) {
    el('erro-proc').textContent = 'Não foi possível cancelar: ' + erro.message;
    mostrar('erro-proc', true);
  }
});
el('btn-voltar').addEventListener('click', () => navegar('processando'));
el('btn-proc-abrir').addEventListener('click', () => { if (revisaoAtual) navegar('revisar/' + revisaoAtual); });

/* =========================================================================
   8. Revisar: a lista para escolher ou retomar
   ========================================================================= */
async function carregarListaRevisar(geracao) {
  mostrar('erro-revisar-lista', false);
  try {
    await carregarHistorico(true);
  } catch (erro) {
    if (geracao !== geracaoRota) return;
    el('erro-revisar-lista').textContent = 'Não foi possível carregar: ' + erro.message;
    mostrar('erro-revisar-lista', true);
    return;
  }
  if (geracao !== geracaoRota) return;
  desenharListaRevisar();
}
function desenharListaRevisar() {
  const itens = cacheRevisoes.filter(concluida).filter(casaBusca)
    .sort((a, b) => Number(b.total_pendentes) - Number(a.total_pendentes) || b.id - a.id);
  el('revisar-lista').innerHTML = itens.map((r) => linhaRevisao(r,
    Number(r.total_pendentes) > 0 && Number(r.total_pendentes) < Number(r.total_apontamentos) ? 'Retomar' : null)).join('');
  mostrar('revisar-lista-vazio', itens.length === 0 && !termoBusca);
}
el('btn-revisar-atualizar').addEventListener('click', () =>
  comBotaoOcupado(el('btn-revisar-atualizar'), 'Atualizando…', () => carregarListaRevisar(geracaoRota)));

/* Abre uma revisao pelo endereco. Se ainda roda, a tela certa e Processando;
   se falhou, idem (o motivo esta la); concluida, vai para a triagem. */
async function abrirRevisao(id, geracao) {
  revisaoAtual = id;
  apontamentosCache = [];
  el('res-titulo').textContent = 'Carregando revisão #' + id + '…';
  el('res-olho').textContent = 'Revisar';
  el('res-subtitulo').textContent = '';
  el('corpo-tabela').innerHTML = '';
  el('cobertura-faixa').innerHTML = '';
  try {
    const s = await apiJson('/api/v1/revisoes/' + id + '/status');
    if (geracao !== geracaoRota) return;
    if (!s.terminal || s.status === 'Falha') { navegar('processando/' + id); return; }
    await carregarResultados(id, s);
  } catch (erro) {
    if (geracao !== geracaoRota) return;
    el('res-titulo').textContent = 'Não foi possível abrir a revisão #' + id;
    el('res-subtitulo').textContent = erro.message;
  }
}

/* =========================================================================
   9. Revisar: a triagem (direcao B como base, C como modo)
   ========================================================================= */
const CORES_SEVERIDADE = {
  Alta:  'rv-pill rv-pill--erro',
  Media: 'rv-pill rv-pill--aviso',
  Baixa: 'rv-pill',
};
const ROTULO_SEVERIDADE = { Alta: 'Alta', Media: 'Média', Baixa: 'Baixa' };
const CORES_STATUS = {
  Pendente:  'rv-pill rv-pill--contorno',
  Aceito:    'rv-pill rv-pill--ok',
  Rejeitado: 'rv-pill rv-pill--erro',
  Ignorado:  'rv-pill',
};
const CLASSE_LINHA_SEVERIDADE = {
  Alta: 'rv-item rv-item--alta',
  Media: 'rv-item rv-item--media',
  Baixa: 'rv-item rv-item--baixa',
};
const ABAS = [
  ['Objetiva',  'Ortografia e gramática'],
  ['Qualidade', 'Qualidade do texto'],
  ['Interface', 'Interface (DG)'],
  ['Visual',    'Visual'],
];
let abaAtual = '';                    // '' = todas
const selecionados = new Set();
let porAbaAtual = null;

/* Monta a tela de resultados de uma revisao terminal. E global de proposito:
   e o ponto unico de montagem (a lista, a volta pelo historico e o fim do
   processamento chegam aqui), e o teste de navegador a chama direto. */
async function carregarResultados(revisaoId, statusInfo) {
  revisaoAtual = revisaoId;
  ultimoStatus = statusInfo || null;
  const dados = await apiJson('/api/v1/revisoes/' + revisaoId + '/apontamentos');
  if (revisaoAtual !== revisaoId) return;   // a pessoa ja abriu outra revisao
  apontamentosCache = dados.apontamentos;
  const resumo = dados.resumo;
  if (!cacheRevisoes.length) { try { await carregarHistorico(); } catch (_) {} }
  const rev = revisaoDoCache(revisaoId);

  el('res-olho').textContent = (rev ? rev.projeto_nome + ' · ' : '') + 'revisão #' + revisaoId;
  el('res-titulo').textContent = resumo.nome_arquivo_original;
  const distintos = new Set(apontamentosCache.map((a) => a.grupo_ocorrencia)).size;
  const partesSub = [
    `${resumo.total_apontamentos} apontamento(s)` + (distintos && distintos !== resumo.total_apontamentos ? ` em ${distintos} texto(s) distinto(s)` : ''),
    formatoDe(resumo.nome_arquivo_original),
  ];
  if (statusInfo && statusInfo.custo_usd != null) partesSub.push('custo estimado ' + usd(statusInfo.custo_usd) + ' (nossa conta pela tabela de preços, não a fatura)');
  if (rev) { const p = prazoDeRecuperacao(rev.data_expiracao); if (p.confiavel) partesSub.push('reabrir ' + p.texto); }
  el('res-subtitulo').textContent = partesSub.join(' · ');

  /* "Parcial" tem DUAS causas, e dizer so uma engana. */
  const parcial = statusInfo && statusInfo.status === 'Concluido Parcial';
  if (parcial) {
    const nada = !resumo.total_apontamentos;
    el('res-parcial').textContent = (nada
      ? 'Relatório parcial e SEM apontamentos: a revisão por IA não completou nenhum lote. Não conclua que o material está correto.'
      : 'Relatório parcial: parte do material não foi revisada (teto de análise atingido ou lote que a IA não completou).')
      + (statusInfo.erro ? ' Motivo registrado: ' + statusInfo.erro : '');
  }
  mostrar('res-parcial', !!parcial);

  desenharCobertura(statusInfo && statusInfo.cobertura, statusInfo && statusInfo.parecer, statusInfo);
  desenharParecer(statusInfo && statusInfo.parecer);

  const categorias = Object.keys(resumo.por_categoria || {}).sort();
  el('f-categoria').innerHTML = '<option value="">Todas as categorias</option>' +
    categorias.map((c) => `<option value="${esc(c)}">${esc(c)} (${Number(resumo.por_categoria[c])})</option>`).join('');

  abaAtual = '';
  selecionados.clear();
  porAbaAtual = resumo.por_aba;
  desenharAbas(resumo.por_aba);
  desenharTabela();
  atualizarBlocoPacote(statusInfo);
  mostrarTela('revisar-detalhe');
  sincronizarHash('revisar/' + revisaoId);
  atualizarContextoTopo();
}

/* --- Cobertura: Texto / Visual / Parecer, o que cada um de fato cobriu ----
   O servidor devolve duas listas de frases (`revisado`, `nao_revisado`) e nao
   um estado por dimensao; a faixa deriva o estado por palavras-chave e SEMPRE
   mostra a frase do servidor, para nao afirmar mais do que ele disse. */
function desenharCobertura(cobertura, parecer, statusInfo) {
  const faixa = el('cobertura-faixa');
  if (!cobertura || !Array.isArray(cobertura.revisado)) {
    faixa.innerHTML = '';
    faixa.hidden = true;
    mostrar('bloco-cobertura', false);
    return;
  }
  faixa.hidden = false;
  const sim = cobertura.revisado || [];
  const nao = cobertura.nao_revisado || [];
  const acha = (lista, re) => lista.find((t) => re.test(t));
  const dimensao = (titulo, achouSim, achouNao, extra) => {
    let cor, rotuloEstado, frase;
    if (achouSim) { cor = 'rv-pill rv-pill--ok'; rotuloEstado = 'analisado'; frase = achouSim; }
    else if (achouNao) {
      const naoPedido = /n[aã]o (foi )?pedid|n[aã]o solicit|desmarc/i.test(achouNao);
      const indisponivel = /n[aã]o (se aplica|h[aá]|traz|renderiz|existe)|indispon|sem tela|n[aã]o tem tela/i.test(achouNao);
      cor = 'rv-pill rv-pill--aviso';
      rotuloEstado = naoPedido ? 'não pedido' : (indisponivel ? 'indisponível' : 'não analisado');
      frase = achouNao;
    } else { cor = 'rv-pill rv-pill--contorno'; rotuloEstado = extra || 'sem registro'; frase = 'O servidor não declarou esta dimensão para este material.'; }
    return `<div class="rv-cobertura-item"><strong>${esc(titulo)} <span class="${cor} rv-pill--mini">${esc(rotuloEstado)}</span></strong><span>${esc(frase)}</span></div>`;
  };
  const reTexto = /texto|fragment|slide|legenda|par[aá]grafo|frase/i;
  const reVisual = /tela|visual|imagem|apar[eê]ncia|print|captur|render/i;
  const reParecer = /parecer|andrag|engajamento/i;
  let parecerHtml;
  if (parecer && Array.isArray(parecer.avaliacoes) && parecer.avaliacoes.length) {
    parecerHtml = `<div class="rv-cobertura-item"><strong>Parecer <span class="rv-pill rv-pill--ok rv-pill--mini">concluído</span></strong><span>${esc(parecer.material_truncado ? 'Avaliou só o início do material (limite de análise).' : parecer.avaliacoes.length + ' critério(s) avaliado(s), abaixo da lista.')}</span></div>`;
  } else {
    parecerHtml = dimensao('Parecer', null, acha(nao, reParecer), 'não gerado');
  }
  faixa.innerHTML = [
    dimensao('Texto', acha(sim, reTexto), acha(nao, reTexto)),
    dimensao('Visual', acha(sim, reVisual), acha(nao, reVisual) || cobertura.aviso_visual || null),
    parecerHtml,
  ].join('');

  // Detalhes completos (as listas do servidor), recolhidos.
  el('cobertura-formato').textContent = cobertura.formato ? `· ${cobertura.formato}` : '';
  const item = (texto) => { const li = document.createElement('li'); li.textContent = texto; return li; };
  const preencher = (id, itens) => {
    const ul = el(id);
    ul.innerHTML = '';
    (itens || []).forEach((t) => ul.appendChild(item(t)));
    if (!itens || !itens.length) ul.appendChild(item('—'));
  };
  preencher('cobertura-sim', sim);
  preencher('cobertura-nao', nao);
  if (cobertura.onde_o_ajuste_entra) {
    el('cobertura-onde').textContent = 'Onde o ajuste entra: ' + cobertura.onde_o_ajuste_entra;
    mostrar('cobertura-onde', true);
  } else mostrar('cobertura-onde', false);
  if (cobertura.aviso_visual) {
    el('cobertura-aviso-visual').textContent = cobertura.aviso_visual;
    mostrar('cobertura-aviso-visual', true);
  } else mostrar('cobertura-aviso-visual', false);
  mostrar('bloco-cobertura', true);
}
el('btn-cobertura').addEventListener('click', () => {
  const corpo = el('cobertura-corpo');
  const abrir = corpo.hidden;
  mostrar('cobertura-corpo', abrir);
  el('btn-cobertura').textContent = abrir ? 'Recolher' : 'Ver detalhes';
  el('btn-cobertura').setAttribute('aria-expanded', abrir ? 'true' : 'false');
});

/* --- Abas de aprovacao: por TIPO DE DECISAO, com o numero de PENDENTES ---- */
function desenharAbas(porAba) {
  porAbaAtual = porAba;
  const totalPendentes = Object.values(porAba || {}).reduce((s, v) => s + (v.pendentes || 0), 0);
  const botao = (valor, rotulo, pendentes, total) => {
    const ativa = abaAtual === valor;
    const selo = pendentes > 0
      ? `<span class="rv-contador" aria-label="${Number(pendentes)} pendentes">${Number(pendentes)}</span>`
      : (total > 0 ? '<span class="rv-contador rv-contador--ok">ok</span>' : '');
    return `<button type="button" role="tab" aria-selected="${ativa}" data-aba="${esc(valor)}" class="aba rv-aba">${esc(rotulo)}${selo}</button>`;
  };
  const html = [botao('', 'Todas', totalPendentes, apontamentosCache.length)]
    .concat(ABAS.filter(([valor]) => (porAba || {})[valor])
      .map(([valor, rotulo]) => botao(valor, rotulo, porAba[valor].pendentes || 0, porAba[valor].total || 0)));
  el('abas').innerHTML = html.join('');
  document.querySelectorAll('#abas .aba').forEach((b) => {
    b.addEventListener('click', () => {
      abaAtual = b.dataset.aba;
      selecionados.clear();   // manter selecao fora da vista faria aceitar em massa o que nao se ve
      desenharAbas(porAba);
      desenharTabela();
    });
  });
}

/* --- Filtros e a lista ------------------------------------------------- */
const MAX_LINHAS = 300;   // milhares de apontamentos no DOM travariam o navegador
const ORDEM_SEVERIDADE = { Alta: 0, Media: 1, Baixa: 2 };

function linhasFiltradas() {
  const fSev = el('f-severidade').value;
  const fCat = el('f-categoria').value;
  const fSta = el('f-status').value;
  const fApl = el('f-aplicacao').value;
  const agrupar = el('f-agrupar').checked;
  let linhas = apontamentosCache.filter((a) =>
    (!abaAtual || a.aba === abaAtual) &&
    (!fSev || a.severidade === fSev) &&
    (!fCat || a.categoria === fCat) &&
    (!fSta || a.status === fSta) &&
    (!fApl || (fApl === 'arquivo' ? a.auto_aplicavel : !a.auto_aplicavel))
  );
  let ocorrencias = null;
  if (agrupar) {
    ocorrencias = {};
    const representantes = [];
    for (const a of linhas) {
      if (ocorrencias[a.grupo_ocorrencia] === undefined) { ocorrencias[a.grupo_ocorrencia] = 0; representantes.push(a); }
      ocorrencias[a.grupo_ocorrencia]++;
    }
    linhas = representantes;
  }
  // Por categoria, depois severidade, depois ordem original: e o agrupamento
  // visivel da direcao B, com o total em cada faixa.
  linhas.sort((a, b) => (a.categoria > b.categoria ? 1 : a.categoria < b.categoria ? -1 : 0)
    || (ORDEM_SEVERIDADE[a.severidade] ?? 9) - (ORDEM_SEVERIDADE[b.severidade] ?? 9)
    || a.id - b.id);
  return { linhas, ocorrencias, agrupar };
}

function idsDoGrupo(a, agrupar) {
  return agrupar
    ? apontamentosCache.filter((x) => x.grupo_ocorrencia === a.grupo_ocorrencia).map((x) => x.id)
    : [a.id];
}

/* Destino do ajuste: a etiqueta que diz, ANTES do clique, se aceitar significa
   escrever no arquivo ou anotar para correcao manual. Vem de `auto_aplicavel`,
   decidido pela politica do servidor — nunca do `objetivo` da IA. */
const CLASSES_DESTINO = {
  arquivo: 'rv-destino rv-destino--arquivo',
  manual: 'rv-destino rv-destino--manual',
  nada: 'rv-destino rv-destino--nada',
};
function destinoDe(a) {
  if (!a.sugestao) return { tipo: 'nada', texto: 'Sem sugestão: aceitar não escreve nada', motivo: 'Se for nome próprio ou falso positivo, rejeite.' };
  if (a.auto_aplicavel) return { tipo: 'arquivo', texto: 'Se aceito, entra no arquivo quando você gerar o pacote', motivo: '' };
  return { tipo: 'manual', texto: 'Correção manual: não é escrito no arquivo', motivo: a.motivo_nao_aplicavel || '' };
}

function desenharTabela() {
  const { linhas, ocorrencias, agrupar } = linhasFiltradas();
  const total = apontamentosCache.length;
  const cortou = linhas.length > MAX_LINHAS;
  const visiveis = cortou ? linhas.slice(0, MAX_LINHAS) : linhas;
  el('contagem-tabela').textContent =
    (agrupar ? `${linhas.length} grupo(s) de ${total} apontamento(s)` : `${linhas.length} de ${total} apontamento(s)`)
    + (cortou ? ` · exibindo ${MAX_LINHAS}` : '');
  mostrar('tabela-vazia', linhas.length === 0);

  const partes = [];
  let categoriaAtual = null;
  visiveis.forEach((a) => {
    if (a.categoria !== categoriaAtual) {
      categoriaAtual = a.categoria;
      const doGrupo = linhas.filter((x) => x.categoria === a.categoria);
      const ocorr = ocorrencias ? doGrupo.reduce((s, x) => s + ocorrencias[x.grupo_ocorrencia], 0) : doGrupo.length;
      const entram = doGrupo.filter((x) => x.auto_aplicavel).length;
      const descricao = doGrupo.length + ' apontamento(s)'
        + (ocorrencias && ocorr !== doGrupo.length ? ' · ' + ocorr + ' ocorrência(s)' : '')
        + ' · ' + (entram ? entram + ' pode(m) entrar no arquivo' : 'nenhum entra no arquivo');
      partes.push(`<tr class="rv-grupo-cab"><td colspan="3"><strong>${esc(a.categoria)}</strong> <span class="rv-fraco">· ${esc(descricao)}</span></td></tr>`);
    }
    partes.push(linhaApontamento(a, ocorrencias, agrupar));
  });
  el('corpo-tabela').innerHTML = partes.join('');

  document.querySelectorAll('#corpo-tabela .acao').forEach((botao) => {
    botao.addEventListener('click', () => triar(Number(botao.dataset.id), botao.dataset.acao));
  });
  document.querySelectorAll('#corpo-tabela .editar').forEach((botao) => {
    botao.addEventListener('click', () => editarSugestao(Number(botao.dataset.id), botao));
  });
  document.querySelectorAll('#corpo-tabela .ver-tela').forEach((botao) => {
    botao.addEventListener('click', () => verTela(botao.dataset.ref, botao.dataset.tela, botao.dataset.apontamento));
  });
  document.querySelectorAll('#corpo-tabela .sel').forEach((caixa) => {
    caixa.addEventListener('change', () => {
      const ids = caixa.dataset.ids.split(',').map(Number);
      ids.forEach((id) => caixa.checked ? selecionados.add(id) : selecionados.delete(id));
      atualizarSelecao();
    });
  });
  atualizarSelecao();
  atualizarNumerosEntrega();
  if (modoFila) desenharFila();
}

/* Uma linha-cartao. Tres celulas: selecao, apontamento (localizacao, frase
   original x sugestao, justificativa, destino), decisao. */
function linhaApontamento(a, ocorrencias, agrupar) {
  const qtd = ocorrencias ? ocorrencias[a.grupo_ocorrencia] : 1;
  const marcaOcorrencias = qtd > 1
    ? `<span class="rv-pill rv-pill--inverso rv-pill--mini" title="Mesmo texto em ${Number(qtd)} lugares; uma decisão vale para todos">${Number(qtd)}×</span>`
    : '';
  /* P0.6 — achado que so UMA das passadas encontrou; `null` = pergunta nao se aplica. */
  const marcaDivergente = a.passadas_que_acharam === 1
    ? '<span class="rv-pill rv-pill--aviso rv-pill--mini" title="Apenas uma das duas passadas encontrou este ajuste">1 de 2 passadas</span>'
    : (a.passadas_que_acharam >= 2 ? '<span class="rv-pill rv-pill--contorno rv-pill--mini" title="As duas passadas concordaram">2 passadas</span>' : '');
  const marcaEscopo = a.escopo !== 'Texto'
    ? `<span class="rv-pill rv-pill--marca rv-pill--mini">${esc(a.escopo)}</span>`
    : '';
  /* Botao, nao <img>: 800 prints de 887 KB derrubariam o navegador. */
  const botaoCaptura = a.captura_ref
    ? `<button type="button" class="ver-tela rv-link mt-2" data-ref="${esc(a.captura_ref)}" data-apontamento="${Number(a.id)}" data-tela="${esc(a.tela_rotulo || a.tela_estimada || '')}">Ver a tela</button>`
    : '';
  const ids = idsDoGrupo(a, agrupar);
  const marcado = ids.every((id) => selecionados.has(id)) ? ' checked' : '';
  const destino = destinoDe(a);
  const classes = (CLASSE_LINHA_SEVERIDADE[a.severidade] || 'rv-item') + (a.status !== 'Pendente' ? ' rv-item--decidido' : '');
  const decidido = a.status !== 'Pendente';
  return `
    <tr class="${classes}" data-id="${Number(a.id)}">
      <td>
        <input type="checkbox" class="sel" data-ids="${ids.map(Number).join(',')}"${marcado}
               aria-label="Selecionar apontamento em ${esc(a.tela_rotulo || a.tela_estimada || a.arquivo)}">
      </td>
      <td>
        <div class="rv-item-topo">
          <span class="${CORES_SEVERIDADE[a.severidade] || 'rv-pill'} rv-pill--mini">${esc(ROTULO_SEVERIDADE[a.severidade] || a.severidade)}</span>
          <span class="rv-onde">${esc(a.tela_rotulo || a.tela_estimada || 'Local não identificado')}</span>
          ${marcaOcorrencias}${marcaEscopo}${marcaDivergente}
          <span class="rv-arquivo-nome">${esc(a.arquivo)}${esc(a.tipo_elemento ? ' · ' + a.tipo_elemento : '')}</span>
        </div>
        <div class="rv-frase">
          <span class="rv-original">${esc(a.trecho_original)}</span>
          <span class="rv-seta-diff" aria-hidden="true">→</span><span class="apenas-leitor">sugestão:</span>
          ${a.sugestao ? `<span class="rv-sugestao">${esc(a.sugestao)}</span>` : '<em class="rv-atenuado">sem sugestão</em>'}
        </div>
        ${a.data_edicao ? `<p class="rv-mini mt-1">Texto reescrito por você · a IA sugeria: <span class="rv-pre">${esc(a.sugestao_original)}</span></p>` : ''}
        <p class="rv-justificativa">${esc(a.justificativa)}${a.regra_origem ? ` <span class="rv-pill rv-pill--marca rv-pill--mini">regra: ${esc(a.regra_origem)}</span>` : ''}</p>
        <div class="${CLASSES_DESTINO[destino.tipo]}">${esc(destino.texto)}</div>${destino.motivo ? `<p class="rv-destino-motivo">${esc(destino.motivo)}</p>` : ''}
        ${botaoCaptura}
      </td>
      <td>
        <div class="rv-item-acoes">
          <span class="${CORES_STATUS[a.status] || 'rv-pill'}">${esc(a.status)}</span>
          ${decidido
            ? `<button type="button" data-id="${Number(a.id)}" data-acao="Pendente" class="acao rv-botao rv-botao--pequeno">Desfazer</button>`
            : `<button type="button" data-id="${Number(a.id)}" data-acao="Aceito" class="acao rv-botao rv-botao--ok rv-botao--pequeno">Aceitar</button>
               <button type="button" data-id="${Number(a.id)}" data-acao="Rejeitado" class="acao rv-botao rv-botao--erro rv-botao--pequeno">Rejeitar</button>`}
          <button type="button" data-id="${Number(a.id)}" class="editar rv-botao rv-botao--quieto rv-botao--pequeno">Editar</button>
        </div>
      </td>
    </tr>`;
}

['f-severidade', 'f-categoria', 'f-status', 'f-aplicacao', 'f-agrupar'].forEach((id) =>
  el(id).addEventListener('change', () => { selecionados.clear(); desenharTabela(); })
);

/* --- Selecao e acao em massa ------------------------------------------ */
function atualizarSelecao() {
  const n = selecionados.size;
  el('sel-contagem').textContent = n ? `${n} selecionado(s)` : '';
  el('btn-massa-aceitar').disabled = n === 0;
  el('btn-massa-rejeitar').disabled = n === 0;
  const caixas = Array.from(document.querySelectorAll('#corpo-tabela .sel'));
  el('sel-todos').checked = caixas.length > 0 && caixas.every((c) => c.checked);
}
el('sel-todos').addEventListener('change', () => {
  const marcar = el('sel-todos').checked;
  document.querySelectorAll('#corpo-tabela .sel').forEach((caixa) => {
    caixa.checked = marcar;
    caixa.dataset.ids.split(',').map(Number).forEach((id) => marcar ? selecionados.add(id) : selecionados.delete(id));
  });
  atualizarSelecao();
});

/* O lote aceita tudo que foi selecionado (decisao "b", 2026-09-08): a
   barreira que protege o arquivo do cliente vive na geracao do pacote, que so
   escreve o `auto_aplicavel`. `ids_alterados` e a fonte da verdade — nunca
   deduzir "aceito" de uma amostra de bloqueados (o defeito de 07/09). */
async function triarEmMassa(novoStatus) {
  const ids = Array.from(selecionados);
  if (!ids.length) return;
  const aceitar = novoStatus === 'Aceito';
  const botao = el(aceitar ? 'btn-massa-aceitar' : 'btn-massa-rejeitar');
  const idRevisao = revisaoAtual;
  try {
    await comBotaoOcupado(botao, 'Salvando…', async () => {
      const r = await apiJson('/api/v1/revisoes/' + idRevisao + '/triagem', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids: ids, status: novoStatus })
      });
      if (revisaoAtual !== idRevisao) return;
      const alvo = Array.isArray(r.ids_alterados)
        ? new Set(r.ids_alterados)
        : new Set();  // servidor antigo sem o campo: nao marca nada; recarrega abaixo
      apontamentosCache.forEach((a) => { if (alvo.has(a.id)) a.status = novoStatus; });
      if (!Array.isArray(r.ids_alterados)) await recarregarApontamentos(idRevisao);
      selecionados.clear();
      desenharTabela();
      await recarregarResumoAbas();
      atualizarBlocoPacote();
      mostrarAvisoDeMassa(r);
      if (r.ignorados) console.warn(r.ignorados + ' id(s) ignorados por não pertencerem à revisão.');
    });
  } catch (erro) {
    avisarErroTriagem('Não foi possível salvar as decisões: ' + erro.message);
  }
}
async function recarregarApontamentos(idRevisao) {
  const dados = await apiJson('/api/v1/revisoes/' + idRevisao + '/apontamentos');
  if (revisaoAtual === idRevisao) apontamentosCache = dados.apontamentos;
}

/* P0.1 — o que o servidor recusou aceitar em lote, com o motivo dele. */
function mostrarAvisoDeMassa(resposta) {
  const caixa = el('aviso-massa');
  const n = resposta.bloqueados || 0;
  if (!n) { caixa.textContent = ''; mostrar('aviso-massa', false); return; }
  const motivos = [];
  (resposta.itens_bloqueados || []).forEach((item) => {
    if (item.motivo && motivos.indexOf(item.motivo) === -1) motivos.push(item.motivo);
  });
  caixa.textContent = '';
  const titulo = document.createElement('p');
  titulo.className = 'font-semibold';
  titulo.textContent = n === 1
    ? '1 apontamento não foi aceito em lote e continua aguardando sua decisão.'
    : n + ' apontamentos não foram aceitos em lote e continuam aguardando sua decisão.';
  caixa.appendChild(titulo);
  const lista = document.createElement('ul');
  motivos.slice(0, 4).forEach((motivo) => {
    const li = document.createElement('li');
    li.textContent = motivo;   // pode conter trecho do material: textContent, nunca innerHTML
    lista.appendChild(li);
  });
  caixa.appendChild(lista);
  mostrar('aviso-massa', true);
}
function avisarErroTriagem(mensagem) {
  const caixa = el('aviso-massa');
  caixa.textContent = mensagem;
  mostrar('aviso-massa', true);
}
el('btn-massa-aceitar').addEventListener('click', () => triarEmMassa('Aceito'));
el('btn-massa-rejeitar').addEventListener('click', () => triarEmMassa('Rejeitado'));

/* As contagens das abas vem do servidor, para tela e planilha agruparem igual. */
async function recarregarResumoAbas() {
  const idRevisao = revisaoAtual;
  try {
    const dados = await apiJson('/api/v1/revisoes/' + idRevisao + '/apontamentos?limite=1');
    if (revisaoAtual === idRevisao) desenharAbas(dados.resumo.por_aba);
  } catch (_) { /* so deixa os numeros das abas velhos */ }
}

/* --- Triagem individual (RF-016) ----------------------------------------- */
async function triar(apontamentoId, novoStatus) {
  const idRevisao = revisaoAtual;
  try {
    const atualizado = await apiJson('/api/v1/apontamentos/' + apontamentoId, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: novoStatus, observacao_revisor: null })
    });
    if (revisaoAtual !== idRevisao) return;
    const i = apontamentosCache.findIndex((a) => a.id === apontamentoId);
    if (i >= 0) apontamentosCache[i] = atualizado;
    desenharTabela();
    recarregarResumoAbas();
    atualizarBlocoPacote();
  } catch (erro) {
    avisarErroTriagem('Não foi possível salvar a decisão: ' + erro.message);
  }
}

/* Edicao manual (RF-035b): o texto do revisor entra no pacote, e editar ja
   aceita — pedir dois cliques para a mesma decisao so criaria a chance de
   esquecer o segundo. Modal com textarea: preserva quebras de linha. */
let editandoId = null;
function editarSugestao(apontamentoId, acionador) {
  const atual = apontamentosCache.find((a) => a.id === apontamentoId);
  if (!atual) return;
  editandoId = apontamentoId;
  el('editar-original').textContent = atual.trecho_original;
  el('editar-texto').value = atual.sugestao || '';
  mostrar('erro-editar', false);
  abrirModal('modal-editar', { acionador: acionador || null, focoInicial: 'editar-texto' });
}
el('modal-editar-fechar').setAttribute('data-fecha-modal', '');
el('modal-editar-fechar').addEventListener('click', () => fecharModal('modal-editar'));
el('editar-cancelar').addEventListener('click', () => fecharModal('modal-editar'));
el('form-editar').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const atual = apontamentosCache.find((a) => a.id === editandoId);
  if (!atual) { fecharModal('modal-editar'); return; }
  const novo = el('editar-texto').value;
  if (!novo.trim()) {
    el('erro-editar').textContent = 'O texto não pode ficar vazio. Para não aplicar nada, rejeite o apontamento.';
    mostrar('erro-editar', true);
    return;
  }
  const idRevisao = revisaoAtual;
  try {
    await comBotaoOcupado(ev.submitter, 'Salvando…', async () => {
      const atualizado = await apiJson('/api/v1/apontamentos/' + editandoId, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: 'Aceito', observacao_revisor: atual.observacao_revisor || null, sugestao: novo.trim() })
      });
      if (revisaoAtual !== idRevisao) return;
      const i = apontamentosCache.findIndex((a) => a.id === editandoId);
      if (i >= 0) apontamentosCache[i] = atualizado;
    });
    fecharModal('modal-editar');
    desenharTabela();
    recarregarResumoAbas();
    atualizarBlocoPacote();
    if (telaAberta) desenharItensDaTela();
  } catch (erro) {
    el('erro-editar').textContent = 'Não foi possível salvar o texto: ' + erro.message;
    mostrar('erro-editar', true);
  }
});

/* --- Modo fila (direcao C) ----------------------------------------------
   Um apontamento por vez, grande, com teclas: A aceita, R rejeita, E edita,
   setas andam, Esc sai. A lista continua sendo o padrao; isto e um modo. */
let modoFila = false;
let filaIndice = 0;

function entrarNoModoFila() {
  modoFila = true;
  const { linhas } = linhasFiltradas();
  const primeiroPendente = linhas.findIndex((a) => a.status === 'Pendente');
  filaIndice = primeiroPendente === -1 ? 0 : primeiroPendente;
  el('btn-modo-fila').setAttribute('aria-pressed', 'true');
  el('btn-modo-fila').textContent = 'Sair do modo fila';
  mostrar('lista-apontamentos', false);
  mostrar('tabela-vazia', false);
  mostrar('fila-decisao', true);
  desenharFila();
  const primeiro = el('fila-corpo').querySelector('button');
  if (primeiro) primeiro.focus();
}
function sairDoModoFila(focar = true) {
  if (!modoFila) return;
  modoFila = false;
  el('btn-modo-fila').setAttribute('aria-pressed', 'false');
  el('btn-modo-fila').textContent = 'Modo fila';
  mostrar('fila-decisao', false);
  mostrar('lista-apontamentos', true);
  desenharTabela();
  if (focar) el('btn-modo-fila').focus();
}
el('btn-modo-fila').addEventListener('click', () => (modoFila ? sairDoModoFila() : entrarNoModoFila()));

function desenharFila() {
  const { linhas, ocorrencias, agrupar } = linhasFiltradas();
  if (!linhas.length) {
    el('fila-itens').innerHTML = '';
    el('fila-corpo').innerHTML = '<p class="rv-vazio">Nenhum apontamento com os filtros atuais.</p>';
    el('fila-progresso').textContent = '';
    return;
  }
  if (filaIndice >= linhas.length) filaIndice = linhas.length - 1;
  if (filaIndice < 0) filaIndice = 0;
  const decididos = linhas.filter((a) => a.status !== 'Pendente').length;
  el('fila-progresso').textContent = `${decididos} de ${linhas.length} decididos`;
  const pct = Math.round((decididos / linhas.length) * 100);
  el('fila-barra').style.width = pct + '%';
  el('fila-barra').parentElement.setAttribute('aria-valuenow', String(pct));

  // Trilha: uma janela em volta do item atual, para nao montar 300 botoes.
  const inicio = Math.max(0, filaIndice - 6);
  const fim = Math.min(linhas.length, inicio + 14);
  el('fila-itens').innerHTML = linhas.slice(inicio, fim).map((a, k) => {
    const i = inicio + k;
    const classes = 'rv-fila-item' + (i === filaIndice ? ' rv-fila-item--agora' : (a.status !== 'Pendente' ? ' rv-fila-item--feito' : ''));
    const rotulo = a.status !== 'Pendente' ? '✓' : '○';
    return `<button type="button" class="${classes}" data-fila="${Number(i)}" aria-current="${i === filaIndice ? 'true' : 'false'}"><span aria-hidden="true">${esc(rotulo)}</span><span>${esc(a.tela_rotulo || a.tela_estimada || a.arquivo)} · ${esc(a.trecho_original)}</span></button>`;
  }).join('') + (fim < linhas.length ? `<p class="rv-mini" style="padding:6px 12px">+ ${Number(linhas.length - fim)}</p>` : '');
  el('fila-itens').querySelectorAll('[data-fila]').forEach((b) =>
    b.addEventListener('click', () => { filaIndice = Number(b.dataset.fila); desenharFila(); }));

  const a = linhas[filaIndice];
  const qtd = ocorrencias ? ocorrencias[a.grupo_ocorrencia] : 1;
  const destino = destinoDe(a);
  const marcaOcorrencias = qtd > 1 ? `<span class="rv-pill rv-pill--inverso rv-pill--mini">${Number(qtd)} ocorrências</span>` : '';
  const marcaDivergente = a.passadas_que_acharam === 1 ? '<span class="rv-pill rv-pill--aviso rv-pill--mini">1 de 2 passadas</span>' : '';
  const decidido = a.status !== 'Pendente';
  el('fila-corpo').innerHTML = `
    <div class="flex flex-wrap items-center gap-2">
      <span class="${CORES_SEVERIDADE[a.severidade] || 'rv-pill'}">${esc(ROTULO_SEVERIDADE[a.severidade] || a.severidade)}</span>
      <strong>${esc(a.categoria)}</strong>${marcaOcorrencias}${marcaDivergente}
      <span class="${CORES_STATUS[a.status] || 'rv-pill'}">${esc(a.status)}</span>
      <span class="rv-mini ml-auto rv-quebra">${esc(a.tela_rotulo || a.tela_estimada || '')} · ${esc(a.arquivo)}</span>
    </div>
    <div class="rv-fila-contexto"><span class="rv-mini">Trecho como está no arquivo</span><br>${esc(a.trecho_original)}</div>
    <div class="rv-fila-frase">
      <span class="rv-original">${esc(a.trecho_original)}</span>
      <span class="rv-seta-diff" aria-hidden="true">→</span><span class="apenas-leitor">sugestão:</span>
      ${a.sugestao ? `<span class="rv-sugestao">${esc(a.sugestao)}</span>` : '<em class="rv-atenuado">sem sugestão</em>'}
    </div>
    <p class="rv-justificativa">${esc(a.justificativa)}${esc(a.regra_origem ? ' · regra: ' + a.regra_origem : '')}</p>
    <div class="${CLASSES_DESTINO[destino.tipo]}">${esc(destino.texto)}</div>${destino.motivo ? `<p class="rv-destino-motivo">${esc(destino.motivo)}</p>` : ''}
    <div class="rv-fila-acoes">
      ${decidido
        ? `<button type="button" class="rv-botao" data-fila-acao="Pendente" data-id="${Number(a.id)}">Desfazer decisão</button>`
        : `<button type="button" class="rv-botao rv-botao--ok" data-fila-acao="Aceito" data-id="${Number(a.id)}">Aceitar <span class="rv-kbd" aria-hidden="true">A</span></button>
           <button type="button" class="rv-botao rv-botao--erro" data-fila-acao="Rejeitado" data-id="${Number(a.id)}">Rejeitar <span class="rv-kbd" aria-hidden="true">R</span></button>`}
      <button type="button" class="rv-botao" data-fila-editar="${Number(a.id)}">Editar <span class="rv-kbd" aria-hidden="true">E</span></button>
      <span class="rv-mini">anterior <span class="rv-kbd" aria-hidden="true">←</span> · próximo <span class="rv-kbd" aria-hidden="true">→</span> · sair <span class="rv-kbd" aria-hidden="true">Esc</span></span>
    </div>`;
  el('fila-corpo').querySelectorAll('[data-fila-acao]').forEach((b) =>
    b.addEventListener('click', () => decidirNaFila(Number(b.dataset.id), b.dataset.filaAcao)));
  el('fila-corpo').querySelectorAll('[data-fila-editar]').forEach((b) =>
    b.addEventListener('click', () => editarSugestao(Number(b.dataset.filaEditar), b)));
}
async function decidirNaFila(id, status) {
  await triar(id, status);   // triar redesenha a tabela e, em modo fila, a fila
  const { linhas } = linhasFiltradas();
  const proximo = linhas.findIndex((a, i) => i > filaIndice && a.status === 'Pendente');
  if (proximo !== -1) { filaIndice = proximo; desenharFila(); }
  const foco = el('fila-corpo').querySelector('button');
  if (foco) foco.focus();
}
function andarNaFila(passo) {
  const { linhas } = linhasFiltradas();
  if (!linhas.length) return;
  filaIndice = Math.min(linhas.length - 1, Math.max(0, filaIndice + passo));
  desenharFila();
  const foco = el('fila-corpo').querySelector('button');
  if (foco) foco.focus();
}
document.addEventListener('keydown', (ev) => {
  if (!modoFila || modalNoTopo()) return;
  const alvoEditavel = ev.target && /^(input|textarea|select)$/i.test(ev.target.tagName);
  if (alvoEditavel || ev.ctrlKey || ev.metaKey || ev.altKey) return;
  const { linhas } = linhasFiltradas();
  const a = linhas[filaIndice];
  if (ev.key === 'Escape') { ev.preventDefault(); sairDoModoFila(); return; }
  if (ev.key === 'ArrowRight') { ev.preventDefault(); andarNaFila(1); return; }
  if (ev.key === 'ArrowLeft') { ev.preventDefault(); andarNaFila(-1); return; }
  if (!a) return;
  const tecla = ev.key.toLowerCase();
  if (tecla === 'a' && a.status === 'Pendente') { ev.preventDefault(); decidirNaFila(a.id, 'Aceito'); }
  else if (tecla === 'r' && a.status === 'Pendente') { ev.preventDefault(); decidirNaFila(a.id, 'Rejeitado'); }
  else if (tecla === 'e') { ev.preventDefault(); editarSugestao(a.id, el('fila-corpo').querySelector('[data-fila-editar]')); }
});

/* --- Painel de decisao e entrega -----------------------------------------
   Aceitar e decisao de triagem; gerar o pacote e outra operacao. O painel
   distingue aceitos, elegiveis (entram no arquivo), manuais, pendentes e
   rejeitados, com contagens do cache — que espelha `auto_aplicavel`. */
let pollPacote = null;

function contarAprovados() {
  const aceitos = apontamentosCache.filter((a) => a.status === 'Aceito');
  return {
    aceitos: aceitos.length,
    aplicaveis: aceitos.filter((a) => a.auto_aplicavel).length,
    manuais: aceitos.filter((a) => !a.auto_aplicavel),
    pendentes: apontamentosCache.filter((a) => a.status === 'Pendente').length,
    rejeitados: apontamentosCache.filter((a) => a.status === 'Rejeitado').length,
  };
}
function atualizarNumerosEntrega() {
  const c = contarAprovados();
  const caixa = el('entrega-numeros');
  caixa.innerHTML = '';
  [
    ['Aceitos', c.aceitos, false],
    ['Entram no arquivo', c.aplicaveis, true],
    ['Correção manual', c.manuais.length, false],
    ['Pendentes', c.pendentes, false],
    ['Rejeitados', c.rejeitados, false],
  ].forEach(([rotulo, valor, destaque]) => {
    const div = document.createElement('div');
    if (destaque) div.className = 'rv-destaque';
    const s = document.createElement('span'); s.textContent = rotulo;
    const b = document.createElement('strong'); b.textContent = String(valor);
    div.append(s, b);
    caixa.appendChild(div);
  });
}

function atualizarBlocoPacote(statusInfo) {
  if (statusInfo) ultimoStatus = statusInfo;
  const { aceitos, aplicaveis, manuais } = contarAprovados();
  const prontoAntes = !!(ultimoStatus && ultimoStatus.pacote_pronto);
  atualizarNumerosEntrega();
  if (aceitos === 0 && !prontoAntes) { mostrar('bloco-pacote', false); return; }
  mostrar('bloco-pacote', true);
  const botao = el('btn-gerar-pacote');
  botao.disabled = aplicaveis === 0;
  botao.textContent = aplicaveis ? `Gerar pacote com ${aplicaveis} ajuste(s)` : 'Gerar pacote revisado';
  el('pacote-texto').textContent = aplicaveis === 0
    ? `${aceitos} ajuste(s) aceito(s), nenhum elegível para escrita automática.`
    : `${aplicaveis} de ${aceitos} aceito(s) serão escritos no arquivo ao gerar. Os demais ficam para correção manual.`;

  // Nao aplicaveis agrupados por motivo, recolhidos (2026-09-07).
  const lista = el('pacote-motivos');
  if (manuais.length) {
    const grupos = new Map();
    manuais.forEach((a) => {
      const motivo = a.motivo_nao_aplicavel || 'não aplicável automaticamente';
      if (!grupos.has(motivo)) grupos.set(motivo, []);
      grupos.get(motivo).push(a.trecho_original);
    });
    const recolhida = el('pacote-recusas').dataset.aberta !== '1';
    lista.innerHTML = Array.from(grupos.entries()).map(([motivo, trechos]) => {
      const distintos = Array.from(new Set(trechos));
      const itensRecusa = recolhida ? '' : distintos
        .map((t) => `<li class="rv-mini">· ${esc(t.slice(0, 80))}</li>`).join('');
      return `<li><span class="font-semibold">${Number(trechos.length)} ajuste(s)</span> — ${esc(motivo)}`
        + (itensRecusa ? `<ul class="mt-1">${itensRecusa}</ul>` : '') + `</li>`;
    }).join('');
    el('pacote-recusas-toggle').textContent = recolhida ? `mostrar os ${Number(manuais.length)} itens` : 'recolher';
    el('pacote-recusas-toggle').setAttribute('aria-expanded', recolhida ? 'false' : 'true');
    mostrar('pacote-recusas', true);
  } else {
    mostrar('pacote-recusas', false);
  }
  mostrar('btn-baixar-pacote', prontoAntes);
  if (ultimoStatus && ultimoStatus.resumo_aplicacao) mostrarResumoAplicacao(ultimoStatus.resumo_aplicacao);
}
el('pacote-recusas-toggle').addEventListener('click', () => {
  const bloco = el('pacote-recusas');
  bloco.dataset.aberta = bloco.dataset.aberta === '1' ? '0' : '1';
  atualizarBlocoPacote();
});

/* Traduz o motivo TECNICO da recusa para algo que o revisor possa usar. */
function resumirMotivo(motivo) {
  const m = String(motivo);
  if (m.includes('Conteudo divergente') || m.includes('Conteúdo divergente')) {
    return 'O texto no arquivo não é mais o mesmo que foi analisado. Costuma acontecer quando o material foi editado depois da revisão — gere uma revisão nova a partir do arquivo atual.';
  }
  if (m.includes('outro ajuste aprovado')) {
    return 'Dois ajustes aceitos alteram o mesmo trecho; o sistema aplicou um e recusou o outro. Escolha um dos dois e rejeite o outro.';
  }
  if (m.includes('ancora') || m.includes('âncora')) {
    return 'O sistema não conseguiu localizar com segurança onde escrever este trecho. O ajuste está no relatório e pode ser aplicado à mão.';
  }
  if (m.includes('subjetivo')) return 'Ajuste subjetivo: precisa de decisão sua sobre a redação. Edite a sugestão para aplicá-lo.';
  if (m.includes('visual')) return 'Apontamento visual: corrigir exige mexer no layout, não no texto.';
  if (m.includes('JavaScript') || m.includes('chave de objeto')) return 'O texto está em código do curso; reescrevê-lo poderia quebrar o funcionamento. Ajuste à mão se for necessário.';
  if (m.includes('validacao') || m.includes('validação')) return 'O arquivo ficaria inválido com este ajuste, então nada foi gravado nele — o material original está intacto.';
  return m;
}

function mostrarResumoAplicacao(resumo) {
  const caixa = el('pacote-texto');
  if (resumo.erro) {
    caixa.textContent = 'Nenhum ajuste pôde ser aplicado. ' + resumirMotivo(resumo.erro);
    caixa.title = resumo.erro;
    return;
  }
  if (typeof resumo.aplicados !== 'number') return;
  const mb = (resumo.tamanho_bytes / 1048576).toFixed(1);
  caixa.textContent = `Pacote gerado: ${resumo.aplicados} de ${resumo.aprovados} ajuste(s) aplicado(s) em ${resumo.arquivos_alterados} arquivo(s) · ${mb} MB.`;
  if (resumo.recusados > 0 && Array.isArray(resumo.motivos) && resumo.motivos.length) {
    const unicos = [...new Set(resumo.motivos.map(resumirMotivo))];
    el('pacote-motivos').innerHTML = unicos.map((m) => `<li>· ${esc(m)}</li>`).join('');
    el('pacote-recusas-toggle').textContent = 'recusas da geração';
    mostrar('pacote-recusas', true);
  }
}

el('btn-gerar-pacote').addEventListener('click', async () => {
  const botao = el('btn-gerar-pacote');
  const { aplicaveis, aceitos } = contarAprovados();
  const ok = await confirmar({
    titulo: 'Gerar o pacote revisado?',
    texto: `${aplicaveis} de ${aceitos} ajuste(s) aceito(s) serão escritos no arquivo. Os aceitos sem elegibilidade não são tocados e ficam listados para correção manual. Gerar de novo substitui o pacote anterior.`,
    ok: `Gerar com ${aplicaveis} ajuste(s)`, acionador: botao,
  });
  if (!ok) return;
  const idRevisao = revisaoAtual;
  botao.disabled = true;
  botao.textContent = 'Gerando…';
  mostrar('btn-baixar-pacote', false);
  mostrar('pacote-recusas', false);
  el('pacote-texto').textContent = 'Aplicando os ajustes aceitos…';
  try {
    const r = await apiJson('/api/v1/revisoes/' + idRevisao + '/aplicar', { method: 'POST' });
    if (revisaoAtual !== idRevisao) return;
    el('pacote-texto').textContent = r.mensagem;
    acompanharPacote(idRevisao);
  } catch (erro) {
    if (revisaoAtual !== idRevisao) return;
    el('pacote-texto').textContent = 'Não foi possível gerar: ' + erro.message;
    botao.disabled = false;
    botao.textContent = 'Gerar pacote revisado';
  }
});

/* A geracao roda no worker; a tela consulta o status ate o pacote aparecer. */
function acompanharPacote(idRevisao) {
  clearInterval(pollPacote);
  let tentativas = 0;
  pollPacote = setInterval(async () => {
    tentativas += 1;
    if (revisaoAtual !== idRevisao) { clearInterval(pollPacote); return; }
    try {
      const st = await apiJson('/api/v1/revisoes/' + idRevisao + '/status');
      if (revisaoAtual !== idRevisao) { clearInterval(pollPacote); return; }
      const emCurso = st.status === 'Aplicando Ajustes' || st.status === 'Gerando Pacote';
      if (!emCurso) {
        clearInterval(pollPacote);
        ultimoStatus = st;
        atualizarBlocoPacote(st);
        if (!st.resumo_aplicacao && !st.pacote_pronto) el('pacote-texto').textContent = 'Pacote não foi gerado.';
      }
    } catch (erro) {
      clearInterval(pollPacote);
      el('pacote-texto').textContent = 'Erro ao acompanhar: ' + erro.message;
      atualizarBlocoPacote();
    }
    if (tentativas > 150) { clearInterval(pollPacote); atualizarBlocoPacote(); }
  }, 2000);
}

el('btn-baixar-pacote').addEventListener('click', () =>
  comBotaoOcupado(el('btn-baixar-pacote'), 'Baixando…', async () => {
    try { await baixarArquivo('/api/v1/revisoes/' + revisaoAtual + '/pacote', 'pacote-revisado.zip'); }
    catch (erro) { el('pacote-texto').textContent = 'Não foi possível baixar o pacote: ' + erro.message; }
  }));
el('btn-xlsx').addEventListener('click', () =>
  comBotaoOcupado(el('btn-xlsx'), 'Gerando…', async () => {
    try { await baixarArquivo('/api/v1/revisoes/' + revisaoAtual + '/exportar', 'relatorio-revisao-' + revisaoAtual + '.xlsx'); }
    catch (erro) { avisarErroTriagem('Falha ao gerar o Excel: ' + erro.message); }
  }));
el('btn-entregas-daqui').addEventListener('click', () => navegar('entregas'));
el('btn-nova').addEventListener('click', () => navegar('nova'));

/* --- Parecer andragogico ------------------------------------------------- */
const CORES_SITUACAO = {
  'Atende':               'rv-alerta rv-alerta--ok',
  'Atende parcialmente':  'rv-alerta rv-alerta--aviso',
  'Nao atende':           'rv-alerta rv-alerta--erro',
  'Nao se aplica':        'rv-alerta',
  'Nao avaliado':         'rv-alerta',
};
const ROTULO_SITUACAO = { 'Nao atende': 'Não atende', 'Nao se aplica': 'Não se aplica', 'Nao avaliado': 'Não avaliado' };

function desenharParecer(parecer) {
  if (!parecer || !Array.isArray(parecer.avaliacoes) || !parecer.avaliacoes.length) {
    mostrar('bloco-parecer', false);
    return;
  }
  el('parecer-sintese').textContent = parecer.sintese || '';
  mostrar('parecer-truncado', !!parecer.material_truncado);
  if (parecer.material_truncado) {
    el('parecer-truncado').textContent = 'O material excedeu o limite de análise e o parecer avaliou apenas o início dele. Não leia este parecer como avaliação do curso completo.';
  }
  const porBloco = new Map();
  parecer.avaliacoes.forEach((a) => {
    if (!porBloco.has(a.bloco)) porBloco.set(a.bloco, []);
    porBloco.get(a.bloco).push(a);
  });
  const partes = [];
  porBloco.forEach((itens, bloco) => {
    partes.push(`<p class="rv-mini uppercase mt-4 mb-1">${esc(bloco)}</p>`);
    itens.forEach((a) => {
      const cor = CORES_SITUACAO[a.situacao] || CORES_SITUACAO['Nao avaliado'];
      const rotulo = ROTULO_SITUACAO[a.situacao] || a.situacao;
      partes.push(`
        <div class="${cor}">
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <span class="font-semibold">${esc(a.titulo)}</span>
            <span class="rv-pill rv-pill--mini">${esc(rotulo)}</span>
          </div>
          <p class="text-xs mt-1">${esc(a.pergunta)}</p>
          ${a.evidencia ? `<p class="text-sm mt-2 border-l-2 pl-2 italic rv-quebra">${esc(a.evidencia)}</p>` : ''}
          ${a.observacao ? `<p class="text-sm mt-1">${esc(a.observacao)}</p>` : ''}
          ${a.recomendacao ? `<p class="text-sm mt-1"><strong>Recomendação:</strong> ${esc(a.recomendacao)}</p>` : ''}
        </div>`);
    });
  });
  el('parecer-itens').innerHTML = partes.join('');
  mostrar('parecer-itens', true);
  mostrar('parecer-sintese', true);
  el('btn-parecer').textContent = 'Recolher';
  el('btn-parecer').setAttribute('aria-expanded', 'true');
  mostrar('bloco-parecer', true);
}
el('btn-parecer').addEventListener('click', () => {
  const oculto = el('parecer-itens').hidden;
  mostrar('parecer-itens', oculto);
  mostrar('parecer-sintese', oculto);
  el('btn-parecer').textContent = oculto ? 'Recolher' : 'Mostrar';
  el('btn-parecer').setAttribute('aria-expanded', oculto ? 'true' : 'false');
});

/* --- Print da tela do apontamento (modal) --------------------------------
   Uma imagem por vez, buscada sob demanda (fetch autenticado -> blob) e
   liberada ao fechar. Os apontamentos DAQUELA tela ficam ao lado, com os
   mesmos botoes: da para triar sem sair do print. */
let urlTelaAberta = null;
let telaAberta = null;

function desenharItensDaTela() {
  const lista = el('modal-tela-itens');
  lista.innerHTML = '';
  if (!telaAberta) return;
  const daTela = apontamentosCache.filter((a) => a.captura_ref === telaAberta.ref);
  el('modal-tela-contagem').textContent = `· ${daTela.length}`;
  if (!daTela.length) {
    lista.innerHTML = '<li class="rv-fraco">Nenhum apontamento nesta tela.</li>';
    return;
  }
  daTela.forEach((a) => {
    const li = document.createElement('li');
    const corpo = document.createElement('div');
    corpo.className = 'rv-frase text-sm';
    const orig = document.createElement('span'); orig.className = 'rv-original'; orig.textContent = a.trecho_original;
    const seta = document.createElement('span'); seta.className = 'rv-seta-diff'; seta.setAttribute('aria-hidden', 'true'); seta.textContent = '→';
    const sug = document.createElement('span'); sug.className = 'rv-sugestao'; sug.textContent = a.sugestao || '(sem sugestão)';
    corpo.append(orig, seta, sug);
    const just = document.createElement('p'); just.className = 'rv-justificativa'; just.textContent = a.justificativa;
    const rodape = document.createElement('div');
    rodape.className = 'flex flex-wrap items-center gap-2 mt-2';
    const estado = document.createElement('span');
    estado.className = CORES_STATUS[a.status] || 'rv-pill';
    estado.textContent = a.status;
    rodape.appendChild(estado);
    [['Aceitar', 'Aceito', 'rv-botao rv-botao--ok rv-botao--pequeno'],
     ['Rejeitar', 'Rejeitado', 'rv-botao rv-botao--erro rv-botao--pequeno']].forEach(([rotulo, novo, classes]) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = classes;
      b.textContent = rotulo;
      b.addEventListener('click', async () => { await triar(a.id, novo); desenharItensDaTela(); });
      rodape.appendChild(b);
    });
    li.append(corpo, just, rodape);
    lista.appendChild(li);
  });
}

async function verTela(ref, rotulo, apontamentoId) {
  if (!ref) return;
  telaAberta = { ref, rotulo };
  el('modal-tela-titulo').textContent = rotulo || 'Tela do apontamento';
  el('modal-tela-erro').hidden = true;
  el('modal-tela-img').removeAttribute('src');
  el('modal-tela-img').hidden = true;   // so aparece quando a imagem chegar
  desenharItensDaTela();
  /* O foco volta pelo ID do apontamento, nao pelo no: `desenharTabela`
     reconstroi as linhas e destruiria o elemento guardado. */
  abrirModal('modal-tela', {
    acionador: '#corpo-tabela .ver-tela[data-apontamento="' + Number(apontamentoId) + '"]',
    focoInicial: 'modal-tela-fechar',
    aoFechar: () => {
      if (urlTelaAberta) { URL.revokeObjectURL(urlTelaAberta); urlTelaAberta = null; }
      telaAberta = null;
      desenharTabela();     // decisoes tomadas dentro do print mudaram a lista
      atualizarBlocoPacote();
    },
  });
  const idRevisao = revisaoAtual;
  try {
    const resposta = await api('/api/v1/revisoes/' + idRevisao + '/captura?ref=' + encodeURIComponent(ref));
    if (!telaAberta || telaAberta.ref !== ref) return;
    const blob = await resposta.blob();
    urlTelaAberta = URL.createObjectURL(blob);
    el('modal-tela-img').src = urlTelaAberta;
    el('modal-tela-img').hidden = false;
  } catch (erro) {
    if (!telaAberta || telaAberta.ref !== ref) return;
    el('modal-tela-erro').textContent = erro.status === 404
      ? 'A imagem desta tela não está mais disponível — o material original já passou do prazo de retenção. O apontamento continua válido.'
      : 'Não foi possível carregar a tela: ' + erro.message;
    el('modal-tela-erro').hidden = false;
  }
}
el('modal-tela-fechar').setAttribute('data-fecha-modal', '');
el('modal-tela-fechar').addEventListener('click', () => fecharModal('modal-tela'));

/* =========================================================================
   10. Entregas
   =========================================================================
   Os arquivos que cada revisao concluida produziu, separados da triagem. A
   lista nao traz `pacote_pronto`, entao cada revisao concluida (ate 20) tem o
   status consultado — e o status que confere o arquivo EM DISCO. */
const statusPorRevisao = new Map();

async function carregarEntregas(geracao) {
  mostrar('erro-entregas', false);
  try {
    await carregarHistorico(true);
  } catch (erro) {
    if (geracao !== geracaoRota) return;
    el('erro-entregas').textContent = 'Não foi possível carregar: ' + erro.message;
    mostrar('erro-entregas', true);
    return;
  }
  if (geracao !== geracaoRota) return;
  const concluidas = cacheRevisoes.filter(concluida).slice(0, 20);
  el('entregas-lista').innerHTML = concluidas.length && !statusPorRevisao.size
    ? '<div class="rv-superficie"><span class="rv-esqueleto"></span><span class="rv-esqueleto"></span></div>'
    : '';
  const resultados = await Promise.allSettled(concluidas.map((r) =>
    apiJson('/api/v1/revisoes/' + r.id + '/status').then((s) => statusPorRevisao.set(r.id, s))));
  if (geracao !== geracaoRota) return;
  resultados.forEach((res, i) => {
    if (res.status === 'rejected') statusPorRevisao.set(concluidas[i].id, { indisponivel: res.reason && res.reason.message });
  });
  desenharEntregas();
}

function desenharEntregas() {
  const concluidas = cacheRevisoes.filter(concluida).filter(casaBusca).slice(0, 20);
  mostrar('entregas-vazio', concluidas.length === 0 && !termoBusca);
  el('entregas-lista').innerHTML = concluidas.map((r) => {
    const s = statusPorRevisao.get(r.id) || {};
    const prazo = prazoDeRecuperacao(r.data_expiracao);
    const expirada = prazo.vencido;
    const classes = classeStatusRevisao(r.status);
    const resumo = s.resumo_aplicacao || null;
    const partes = [];
    if (s.indisponivel) {
      partes.push(`<div class="rv-doc"><div class="rv-doc-icone" aria-hidden="true">!</div><div><strong>Não foi possível consultar esta revisão</strong><span>${esc(s.indisponivel)}</span></div><div></div></div>`);
    } else {
      // Pacote revisado
      let pacoteTexto, html;
      if (expirada) {
        pacoteTexto = 'Arquivos removidos pela retenção. O relatório em XLSX também não está mais disponível.';
        html = '';
      } else if (s.pacote_pronto) {
        pacoteTexto = resumo && typeof resumo.aplicados === 'number'
          ? `${Number(resumo.aplicados)} de ${Number(resumo.aprovados)} ajuste(s) aplicado(s) em ${Number(resumo.arquivos_alterados)} arquivo(s)` + (resumo.recusados ? ` · ${Number(resumo.recusados)} recusado(s)` : '')
          : 'Pacote gerado';
        html = `<button type="button" class="rv-botao rv-botao--primario rv-botao--pequeno" data-baixar-pacote="${Number(r.id)}">Baixar</button>`;
      } else if (resumo && resumo.erro) {
        pacoteTexto = 'Geração recusada: ' + resumirMotivo(resumo.erro);
        html = `<button type="button" class="rv-botao rv-botao--pequeno" data-abrir="${Number(r.id)}">Rever</button>`;
      } else if (s.status === 'Aplicando Ajustes' || s.status === 'Gerando Pacote') {
        pacoteTexto = 'Geração em andamento';
        html = `<button type="button" class="rv-botao rv-botao--pequeno" data-abrir="${Number(r.id)}">Acompanhar</button>`;
      } else {
        pacoteTexto = Number(r.total_pendentes) > 0
          ? `ainda não gerado · ${Number(r.total_pendentes)} apontamento(s) por decidir`
          : 'ainda não gerado · gere na triagem';
        html = `<button type="button" class="rv-botao rv-botao--pequeno" data-abrir="${Number(r.id)}">Ir para a triagem</button>`;
      }
      partes.push(`<div class="rv-doc"><div class="rv-doc-icone"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><path d="m3.3 7 8.7 5 8.7-5M12 22V12"/></svg></div><div><strong>Pacote revisado · ${esc(formatoDe(r.nome_arquivo_original))}</strong><span>${esc(pacoteTexto)}</span></div><div class="rv-acoes">${html}</div></div>`);
      // Relatorio XLSX: existe enquanto a revisao nao expirou (o servidor devolve 410 depois).
      if (!expirada) {
        partes.push(`<div class="rv-doc"><div class="rv-doc-icone"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3v4a1 1 0 0 0 1 1h4"/><path d="M17 21H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h7l5 5v11a2 2 0 0 1-2 2z"/><path d="M8 13h8M8 17h8"/></svg></div><div><strong>Relatório de apontamentos · XLSX</strong><span>${Number(r.total_apontamentos)} apontamento(s)${s.pacote_pronto ? ' · inclui a aba “Ajustes no pacote”' : ''}</span></div><div class="rv-acoes"><button type="button" class="rv-botao rv-botao--pequeno" data-baixar-xlsx="${Number(r.id)}">Baixar</button></div></div>`);
      }
      // Parecer: vive na triagem (nao ha arquivo proprio).
      if (s.parecer && Array.isArray(s.parecer.avaliacoes) && s.parecer.avaliacoes.length) {
        partes.push(`<div class="rv-doc"><div class="rv-doc-icone"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg></div><div><strong>Parecer andragógico</strong><span>${Number(s.parecer.avaliacoes.length)} critério(s) avaliado(s)${s.parecer.material_truncado ? ' · só o início do material' : ''} · leitura na triagem</span></div><div class="rv-acoes"><button type="button" class="rv-botao rv-botao--pequeno" data-abrir="${Number(r.id)}">Ver</button></div></div>`);
      }
    }
    const linhas = partes.join('');
    return `
      <article class="rv-superficie" aria-label="Entregas da revisão ${Number(r.id)}">
        <div class="rv-secao-cab" style="margin-top:0">
          <div class="min-w-0">
            <h2 class="rv-h2 rv-quebra">${esc(r.nome_arquivo_original)}</h2>
            <p class="rv-fraco">${esc(r.projeto_nome)} · revisão #${Number(r.id)} · ${esc(dataCurta(r.data_criacao))}${esc(s.custo_usd != null ? ' · custo estimado ' + usd(s.custo_usd) : '')}</p>
          </div>
          <div class="flex flex-wrap gap-2 items-center">
            <span class="${classes}">${esc(rotuloStatusRevisao(r.status))}</span>
            ${prazo.confiavel ? `<span class="${expirada ? 'rv-pill rv-pill--erro' : 'rv-pill rv-pill--contorno'}">${esc(prazo.texto)}</span>` : ''}
          </div>
        </div>
        <div class="rv-docs">${linhas}</div>
      </article>`;
  }).join('');
}
el('entregas-lista').addEventListener('click', async (ev) => {
  const bp = ev.target.closest('[data-baixar-pacote]');
  const bx = ev.target.closest('[data-baixar-xlsx]');
  if (!bp && !bx) return;
  const botao = bp || bx;
  const id = Number(botao.dataset.baixarPacote || botao.dataset.baixarXlsx);
  try {
    await comBotaoOcupado(botao, 'Baixando…', () => (bp
      ? baixarArquivo('/api/v1/revisoes/' + id + '/pacote', 'pacote-revisado.zip')
      : baixarArquivo('/api/v1/revisoes/' + id + '/exportar', 'relatorio-revisao-' + id + '.xlsx')));
  } catch (erro) {
    el('erro-entregas').textContent = 'Não foi possível baixar: ' + erro.message;
    mostrar('erro-entregas', true);
  }
});
el('btn-entregas-atualizar').addEventListener('click', () =>
  comBotaoOcupado(el('btn-entregas-atualizar'), 'Atualizando…', () => carregarEntregas(geracaoRota)));

/* =========================================================================
   11. Gestao (administracao) — P1.6, CFG-1, P0.12
   =========================================================================
   Tudo aqui exige Admin no SERVIDOR (403 para os demais). A tela esconde o
   item de menu por cortesia; a autorizacao e do endpoint. */
let clienteSelecionado = null;
let usuarioSelecionado = null;
let temAcessoCadastro = false;
let acessoCadastroDecidido = false;

/* Quem decide se a pessoa E admin e UMA chamada (M1): `/admin/clientes`
   responde "voce e admin?" (403 => nao e). As demais cargas rodam em
   `allSettled`, e uma que falhe degrada o proprio bloco, nao a secao. */
async function carregarCadastro() {
  try {
    await desenharClientes();
  } catch (erro) {
    acessoCadastroDecidido = true;
    temAcessoCadastro = false;
    mostrar('nav-admin', false);
    el('lateral-papel').textContent = 'Acesso de revisão';
    if (erro.status !== 403) console.error('Cadastro indisponível (não é 403):', erro);
    if (lerRota().nome === 'gestao') mostrarTela('sem-acesso');
    return;
  }
  temAcessoCadastro = true;
  acessoCadastroDecidido = true;
  mostrar('nav-admin', true);
  el('lateral-papel').textContent = 'Acesso de administração';
  montarAbasCadastro();
  const cargas = [
    ['papéis', carregarPapeis], ['usuários', desenharUsuarios],
    ['alvo do cadastro', carregarSeletorAlvo], ['tipos de regra', carregarTiposRegra],
    ['regras', desenharRegras], ['critérios', desenharCriterios],
    ['guias', desenharGuias], ['paletas', desenharPaletas],
    ['configuração de IA', desenharConfigIA], ['custos', carregarPainelCustos],
  ];
  const resultados = await Promise.allSettled(cargas.map(([, fn]) => fn()));
  resultados.forEach((r, i) => {
    if (r.status === 'rejected') console.error(`Gestão: o bloco "${cargas[i][0]}" não carregou.`, r.reason);
  });
}

const ABAS_CADASTRO = [
  { id: 'clientes', rotulo: 'Clientes e projetos' },
  { id: 'usuarios', rotulo: 'Membros e acessos' },
  { id: 'regras',   rotulo: 'Regras, critérios e guias' },
  { id: 'ia',       rotulo: 'Provedores e modelos' },
  { id: 'custos',   rotulo: 'Custos e limites' },
];
let abaCadastro = ABAS_CADASTRO[0].id;

function montarAbasCadastro() {
  const caixa = el('abas-cadastro');
  caixa.innerHTML = '';
  ABAS_CADASTRO.forEach((aba, indice) => {
    const botao = document.createElement('button');
    botao.type = 'button';
    botao.id = `aba-cad-${aba.id}`;
    botao.setAttribute('role', 'tab');
    botao.setAttribute('aria-controls', `painel-cad-${aba.id}`);
    botao.textContent = aba.rotulo;
    botao.className = 'rv-aba';
    botao.addEventListener('click', () => { selecionarAbaCadastro(aba.id); sincronizarHash('gestao/' + aba.id); });
    botao.addEventListener('keydown', (evento) => {
      const passo = evento.key === 'ArrowRight' ? 1 : evento.key === 'ArrowLeft' ? -1 : 0;
      if (!passo) return;
      evento.preventDefault();
      const alvoAba = ABAS_CADASTRO[(indice + passo + ABAS_CADASTRO.length) % ABAS_CADASTRO.length];
      selecionarAbaCadastro(alvoAba.id);
      sincronizarHash('gestao/' + alvoAba.id);
      el(`aba-cad-${alvoAba.id}`).focus();
    });
    caixa.appendChild(botao);
  });
  selecionarAbaCadastro(abaCadastro);
}
function selecionarAbaCadastro(id) {
  if (!ABAS_CADASTRO.some((a) => a.id === id)) return;
  abaCadastro = id;
  ABAS_CADASTRO.forEach((aba) => {
    const ativo = aba.id === id;
    const botao = el(`aba-cad-${aba.id}`);
    if (botao) { botao.setAttribute('aria-selected', ativo ? 'true' : 'false'); botao.tabIndex = ativo ? 0 : -1; }
    const painel = el(`painel-cad-${aba.id}`);
    if (painel) painel.hidden = !ativo;
  });
}
function abrirGestao(aba) {
  if (aba && ABAS_CADASTRO.some((a) => a.id === aba)) abaCadastro = aba;
  if (el('abas-cadastro').children.length) selecionarAbaCadastro(abaCadastro);
}

async function carregarPapeis() {
  const papeis = await apiAdmin('/api/v1/admin/papeis');
  el('novo-papel').innerHTML = papeis.map((p) => `<option value="${esc(p)}">${esc(p)}</option>`).join('');
}

function erroAdmin(mensagem) {
  el('admin-erro').textContent = mensagem;
  mostrar('admin-erro', !!mensagem);
  if (mensagem) el('admin-erro').scrollIntoView({ block: 'nearest' });
}

/* `detail` do FastAPI vira a mensagem; sem isto "ja existe cliente com esse
   nome" viraria "HTTP 409" na tela. */
async function apiAdmin(caminho, opcoes) {
  const r = await api(caminho, opcoes);
  return r.status === 204 ? null : r.json();
}

function linhaCadastro(item, rotuloExtra, aoRenomear, aoAlternar, aoSelecionar) {
  const li = document.createElement('li');
  const nome = document.createElement(aoSelecionar ? 'button' : 'span');
  if (aoSelecionar) nome.type = 'button';
  nome.textContent = item.nome;
  nome.className = item.is_active ? 'rv-nome' : 'rv-nome rv-nome--inativo';
  if (aoSelecionar) nome.addEventListener('click', () => aoSelecionar(item));
  const extra = document.createElement('span');
  extra.className = 'rv-fraco';
  extra.textContent = rotuloExtra;
  const acoes = document.createElement('span');
  acoes.className = 'rv-acoes-linha';
  const btnNome = document.createElement('button');
  btnNome.type = 'button';
  btnNome.className = 'rv-link';
  btnNome.textContent = 'renomear';
  btnNome.addEventListener('click', () => aoRenomear(item, btnNome));
  const btnEstado = document.createElement('button');
  btnEstado.type = 'button';
  btnEstado.className = 'rv-link';
  btnEstado.textContent = item.is_active ? 'desativar' : 'reativar';
  btnEstado.addEventListener('click', () => aoAlternar(item, btnEstado));
  acoes.append(btnNome, btnEstado);
  li.append(nome, extra, acoes);
  return li;
}

async function desenharClientes() {
  const clientes = await apiAdmin('/api/v1/admin/clientes');
  const lista = el('lista-clientes');
  lista.innerHTML = '';
  if (!clientes.length) lista.innerHTML = '<li class="rv-fraco">Nenhum cliente cadastrado ainda.</li>';
  clientes.forEach((c) => {
    lista.appendChild(linhaCadastro(c, `${c.projetos_ativos}/${c.projetos} projeto(s)`, renomearCliente, alternarCliente, selecionarCliente));
  });
  if (clienteSelecionado) {
    const atual = clientes.find((c) => c.id === clienteSelecionado.id);
    if (atual) await selecionarCliente(atual);
  }
}

async function selecionarCliente(cliente) {
  clienteSelecionado = cliente;
  el('admin-cliente-atual').textContent = `· ${cliente.nome}`;
  if (el('alvo-cliente').value !== String(cliente.id)) el('alvo-cliente').value = String(cliente.id);
  const projetos = await apiAdmin('/api/v1/admin/projetos?cliente_id=' + cliente.id);
  const lista = el('lista-projetos');
  lista.innerHTML = '';
  if (!projetos.length) lista.innerHTML = '<li class="rv-fraco">Nenhum projeto neste cliente.</li>';
  projetos.forEach((p) => {
    lista.appendChild(linhaCadastro(p, `${p.revisoes} revisão(ões)`, renomearProjeto, alternarProjeto, null));
  });
  await carregarSeletorRegras();
}

/* `botao` e opcional: desabilitar e trocar o rotulo da o retorno que faltava
   nos primeiros testes e impede o clique duplo que criaria dois registros. */
async function acaoAdmin(fn, botao, emAndamento) {
  erroAdmin('');
  try {
    await comBotaoOcupado(botao, emAndamento || 'Enviando…', async () => {
      await fn();
      await desenharClientes();
    });
  } catch (erro) {
    erroAdmin(erro.message || 'Não foi possível concluir a operação.');
  }
}

el('form-cliente').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const nome = el('novo-cliente').value.trim();
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/clientes', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ nome }) });
    el('novo-cliente').value = '';
  }, ev.submitter);
});
el('form-projeto').addEventListener('submit', (ev) => {
  ev.preventDefault();
  if (!clienteSelecionado) { erroAdmin('Selecione um cliente na lista ao lado antes de criar o projeto.'); return; }
  const nome = el('novo-projeto').value.trim();
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/projetos', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cliente_id: clienteSelecionado.id, nome }) });
    el('novo-projeto').value = '';
  }, ev.submitter);
});

async function renomear(caminho, item, botao) {
  const novo = await perguntarTexto({ titulo: 'Renomear', rotulo: 'Novo nome', valor: item.nome, acionador: botao });
  if (novo === null || novo.trim() === item.nome || !novo.trim()) return;
  acaoAdmin(() => apiAdmin(caminho, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ nome: novo.trim() }) }));
}
async function alternar(caminho, item, avisoAoDesativar, botao) {
  if (item.is_active) {
    const ok = await confirmar({ titulo: `Desativar "${item.nome}"?`, texto: avisoAoDesativar, ok: 'Desativar', perigo: true, acionador: botao });
    if (!ok) return;
  }
  acaoAdmin(() => apiAdmin(caminho, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ is_active: !item.is_active }) }));
}
const renomearCliente = (c, b) => renomear('/api/v1/admin/clientes/' + c.id, c, b);
const renomearProjeto = (p, b) => renomear('/api/v1/admin/projetos/' + p.id, p, b);
const alternarCliente = (c, b) => alternar('/api/v1/admin/clientes/' + c.id, c,
  'Os projetos dele deixam de aceitar novos envios. O histórico e os relatórios continuam disponíveis.', b);
const alternarProjeto = (p, b) => alternar('/api/v1/admin/projetos/' + p.id, p,
  'Ele deixa de aceitar novos envios. O histórico e os relatórios continuam disponíveis.', b);

/* --- Membros, papeis e vinculos ---------------------------------------- */
async function desenharUsuarios() {
  const usuarios = await apiAdmin('/api/v1/admin/usuarios');
  const lista = el('lista-usuarios');
  lista.innerHTML = '';
  // Os papeis vem de `carregarPapeis`, que roda em PARALELO: dependencia explicita.
  if (!el('novo-papel').options.length) await carregarPapeis();
  const papeis = [...el('novo-papel').options].map((o) => o.value);

  usuarios.forEach((u) => {
    const li = document.createElement('li');
    /* O e-mail toma a linha inteira (w-full): com flex-1 ele disputava a linha
       com o <select> e as acoes, e o navegador preferia encolhe-lo letra a
       letra (visto no servidor, 2026-09-06). */
    const nome = document.createElement('button');
    nome.type = 'button';
    nome.textContent = u.email;
    nome.className = u.is_active ? 'rv-nome rv-nome--linha' : 'rv-nome rv-nome--inativo rv-nome--linha';
    nome.addEventListener('click', () => selecionarUsuario(u));

    const papel = document.createElement('select');
    papel.className = 'rv-input rv-input--pequeno';
    papel.style.width = 'auto';
    papel.setAttribute('aria-label', `Papel de ${u.email}`);
    papel.innerHTML = papeis.map((p) => `<option value="${esc(p)}"${p === u.role ? ' selected' : ''}>${esc(p)}</option>`).join('');
    papel.addEventListener('change', () => acaoAdmin(async () => {
      await apiAdmin('/api/v1/admin/usuarios/' + u.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ role: papel.value }) });
      await desenharUsuarios();
    }));

    const acoes = document.createElement('span');
    acoes.className = 'rv-acoes-linha';
    const btnSenha = document.createElement('button');
    btnSenha.type = 'button';
    btnSenha.className = 'rv-link';
    btnSenha.textContent = 'redefinir senha';
    btnSenha.addEventListener('click', async () => {
      const nova = await perguntarTexto({ titulo: `Nova senha para ${u.email}`, texto: 'Mínimo de 8 caracteres. A senha nunca aparece em log nem em auditoria.', rotulo: 'Senha nova', tipo: 'password', ok: 'Redefinir', acionador: btnSenha });
      if (!nova) return;
      acaoAdmin(async () => {
        await apiAdmin('/api/v1/admin/usuarios/' + u.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ senha: nova }) });
        await desenharUsuarios();
      });
    });
    const btnEstado = document.createElement('button');
    btnEstado.type = 'button';
    btnEstado.className = 'rv-link';
    btnEstado.textContent = u.is_active ? 'desativar' : 'reativar';
    btnEstado.addEventListener('click', () => acaoAdmin(async () => {
      await apiAdmin('/api/v1/admin/usuarios/' + u.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ is_active: !u.is_active }) });
      await desenharUsuarios();
    }));
    /* EST-1: derrubar as sessoes sem desativar a conta — a alavanca
       proporcional para um token suspeito. */
    const btnSessoes = document.createElement('button');
    btnSessoes.type = 'button';
    btnSessoes.className = 'rv-link';
    btnSessoes.textContent = 'derrubar sessões';
    btnSessoes.addEventListener('click', async () => {
      const meu = pegarEmail() && pegarEmail() === u.email;
      const ok = await confirmar({
        titulo: `Derrubar todas as sessões de ${u.email}?`,
        texto: 'A conta continua ativa. Quem estiver usando um token dessa conta perde o acesso na próxima requisição e precisa entrar de novo.'
          + (meu ? '\n\nESTA É A SUA CONTA: você também será desconectado.' : ''),
        ok: 'Derrubar sessões', perigo: true, acionador: btnSessoes,
      });
      if (!ok) return;
      acaoAdmin(async () => {
        await apiAdmin('/api/v1/admin/usuarios/' + u.id + '/revogar-sessoes', { method: 'POST' });
        await desenharUsuarios();
      });
    });
    acoes.append(btnSenha, btnSessoes, btnEstado);

    const contagem = document.createElement('span');
    contagem.className = 'rv-fraco';
    contagem.textContent = `${u.projetos} projeto(s)`;
    li.append(nome, papel, contagem, acoes);
    lista.appendChild(li);
  });

  if (usuarioSelecionado) {
    const atual = usuarios.find((u) => u.id === usuarioSelecionado.id);
    if (atual) await selecionarUsuario(atual);
  }
}

async function selecionarUsuario(usuario) {
  usuarioSelecionado = usuario;
  el('admin-usuario-atual').textContent = `· ${usuario.email}`;
  const [vinculos, projetos] = await Promise.all([
    apiAdmin('/api/v1/admin/usuarios/' + usuario.id + '/projetos'),
    apiAdmin('/api/v1/admin/projetos'),
  ]);
  const jaTem = new Set(vinculos.map((v) => v.projeto_id));
  el('vinculo-projeto').innerHTML = projetos
    .filter((p) => !jaTem.has(p.id))
    .map((p) => `<option value="${Number(p.id)}">${esc(p.cliente_nome)} · ${esc(p.nome)}</option>`)
    .join('') || '<option value="">Nenhum projeto disponível</option>';
  const lista = el('lista-vinculos');
  lista.innerHTML = '';
  if (!vinculos.length) lista.innerHTML = '<li class="rv-fraco">Nenhum projeto vinculado.</li>';
  vinculos.forEach((v) => {
    const li = document.createElement('li');
    const nome = document.createElement('span');
    const vigente = v.projeto_ativo && v.cliente_ativo;
    nome.className = vigente ? 'rv-nome' : 'rv-nome rv-nome--inativo';
    nome.textContent = `${v.cliente_nome} · ${v.projeto_nome}`;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'rv-link';
    btn.textContent = 'remover';
    btn.addEventListener('click', () => acaoAdmin(async () => {
      await apiAdmin(`/api/v1/admin/usuarios/${usuario.id}/projetos/${v.projeto_id}`, { method: 'DELETE' });
      await desenharUsuarios();
    }));
    li.append(nome, btn);
    lista.appendChild(li);
  });
}
el('form-usuario').addEventListener('submit', (ev) => {
  ev.preventDefault();
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/usuarios', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: el('novo-email').value.trim(), senha: el('nova-senha').value, role: el('novo-papel').value })
    });
    el('novo-email').value = '';
    el('nova-senha').value = '';
    await desenharUsuarios();
  }, ev.submitter);
});
el('form-vinculo').addEventListener('submit', (ev) => {
  ev.preventDefault();
  if (!usuarioSelecionado) { erroAdmin('Selecione um membro na lista ao lado antes de vincular.'); return; }
  const projetoId = el('vinculo-projeto').value;
  if (!projetoId) return;
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/usuarios/' + usuarioSelecionado.id + '/projetos', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ projeto_id: Number(projetoId) }) });
    await desenharUsuarios();
  }, ev.submitter);
});

/* --- Regras, criterios, guias, paletas ----------------------------------- */
const CORES_NIVEL = {
  casa: 'rv-pill rv-pill--inverso',
  cliente: 'rv-pill rv-pill--marca',
  projeto: 'rv-pill rv-pill--ok',
  revisao: 'rv-pill',
};
function seloNivel(nivel, alvoNome, titulo) {
  const s = document.createElement('span');
  s.className = (CORES_NIVEL[nivel] || CORES_NIVEL.revisao) + ' rv-pill--mini';
  s.textContent = alvoNome ? `${nivel}: ${alvoNome}` : nivel;
  if (titulo) s.title = titulo;
  return s;
}

async function carregarSeletorAlvo() {
  const clientes = await apiAdmin('/api/v1/admin/clientes');
  el('alvo-cliente').innerHTML =
    '<option value="">nenhum cliente (só padrão da casa)</option>' +
    clientes.map((c) => `<option value="${Number(c.id)}"${clienteSelecionado && clienteSelecionado.id === c.id ? ' selected' : ''}>${esc(c.nome)}${c.is_active ? '' : ' (inativo)'}</option>`).join('');
  await carregarSeletorRegras();
}
async function carregarSeletorRegras() {
  const projetos = clienteSelecionado ? await apiAdmin('/api/v1/admin/projetos?cliente_id=' + clienteSelecionado.id) : [];
  const anterior = el('regras-projeto').value;
  el('regras-projeto').innerHTML = '<option value="">todos os projetos do cliente</option>' +
    projetos.map((p) => `<option value="${Number(p.id)}">${esc(p.nome)}</option>`).join('');
  if (anterior && projetos.some((p) => String(p.id) === anterior)) el('regras-projeto').value = anterior;
  el('regras-projeto').disabled = !clienteSelecionado;
  atualizarResumoAlvo();
}
function atualizarResumoAlvo() {
  const sel = el('regras-projeto');
  const projeto = sel.value ? sel.options[sel.selectedIndex].textContent : '';
  el('alvo-resumo').textContent = !clienteSelecionado
    ? 'Sem cliente escolhido: só dá para cadastrar no padrão da casa, que vale para todos os clientes.'
    : (projeto
        ? `Cliente "${clienteSelecionado.nome}", projeto "${projeto}". A lista abaixo mostra o catálogo como ele chega neste projeto.`
        : `Cliente "${clienteSelecionado.nome}". Escolha um projeto ao lado para cadastrar no nível de projeto.`);
}
el('alvo-cliente').addEventListener('change', () => acaoAdmin(async () => {
  const id = el('alvo-cliente').value;
  if (!id) {
    clienteSelecionado = null;
    el('admin-cliente-atual').textContent = '';
    el('lista-projetos').innerHTML = '<li class="rv-fraco">Escolha um cliente para ver os projetos.</li>';
    await carregarSeletorRegras();
  } else {
    const clientes = await apiAdmin('/api/v1/admin/clientes');
    const cliente = clientes.find((c) => c.id === Number(id));
    if (cliente) await selecionarCliente(cliente);
  }
  await desenharRegras();
  await desenharCriterios();
  await desenharGuias();
  await desenharPaletas();
}));
el('regras-projeto').addEventListener('change', () => acaoAdmin(async () => {
  await desenharRegras();
  await desenharCriterios();
  await desenharPaletas();
}));

async function carregarTiposRegra() {
  el('regra-tipo').innerHTML = opcoesDeTipoDeRegra();
}

/* O filtro das listas de catalogo segue a barra "Cadastrando para", nos TRES
   casos: projeto escolhido (`projeto_id`), cliente sem projeto (`cliente_id`)
   e nenhum dos dois (catalogo inteiro). Ate 2026-09-08 a tela so conhecia o
   primeiro e o ultimo: com um cliente escolhido e nenhum projeto, mostrava as
   46 regras do catalogo inteiro, e a etiqueta de escopo era a unica pista
   (defeito visto em producao). O servidor ja aceitava `cliente_id`. */
function filtroDeAlvo() {
  const projetoId = el('regras-projeto').value;
  if (projetoId) return '?projeto_id=' + encodeURIComponent(projetoId);
  if (clienteSelecionado) return '?cliente_id=' + encodeURIComponent(clienteSelecionado.id);
  return '';
}
function descricaoDoAlvo() {
  const sel = el('regras-projeto');
  const projeto = sel.value ? sel.options[sel.selectedIndex].textContent : '';
  if (projeto && clienteSelecionado) return `casa + ${clienteSelecionado.nome} + ${projeto}`;
  if (clienteSelecionado) return `casa + ${clienteSelecionado.nome}`;
  return 'catálogo inteiro (todos os clientes)';
}

async function desenharRegras() {
  const regras = await apiAdmin('/api/v1/admin/regras' + filtroDeAlvo());
  const lista = el('lista-regras');
  lista.innerHTML = '';
  // A contagem no cabecalho responde "quantas sao?" sem contar na tela, e diz
  // de que escopo ela e — a mesma pergunta que a etiqueta responde item a item.
  el('regras-contagem').textContent = regras.length
    ? `${regras.length} regra(s) · ${descricaoDoAlvo()}`
    : `nenhuma regra · ${descricaoDoAlvo()}`;
  if (!regras.length) { lista.innerHTML = '<li class="rv-fraco">Nenhuma regra cadastrada neste escopo.</li>'; return; }
  regras.forEach((r) => {
    const li = document.createElement('li');
    const nivel = seloNivel(r.nivel, r.alvo_nome, r.alvo_nome ? `Esta regra vale só para ${r.alvo_nome}.` : '');
    const texto = document.createElement('span');
    texto.className = r.is_active ? 'rv-nome' : 'rv-nome rv-nome--inativo';
    texto.textContent = `${r.termo} → ${r.recomendacao}`;
    const marcas = document.createElement('span');
    marcas.className = 'flex gap-2 items-center';
    if (r.nao_negociavel) { const nn = document.createElement('span'); nn.className = 'rv-pill rv-pill--inverso rv-pill--mini'; nn.textContent = 'não-negociável'; marcas.appendChild(nn); }
    if (r.vigente === true) { const v = document.createElement('span'); v.className = 'rv-pill rv-pill--ok rv-pill--mini'; v.textContent = 'vigente'; marcas.appendChild(v); }
    else if (r.vigente === false && r.observacao) { const v = document.createElement('span'); v.className = 'rv-fraco'; v.textContent = r.observacao; marcas.appendChild(v); }
    const acoes = document.createElement('span');
    acoes.className = 'rv-acoes-linha';
    const btnRec = document.createElement('button');
    btnRec.type = 'button';
    btnRec.className = 'rv-link';
    btnRec.textContent = 'editar';
    btnRec.addEventListener('click', async () => {
      const nova = await perguntarTexto({ titulo: `Recomendação para "${r.termo}"`, rotulo: 'O que usar no lugar', valor: r.recomendacao, acionador: btnRec });
      if (nova === null || nova.trim() === r.recomendacao || !nova.trim()) return;
      acaoAdmin(async () => {
        await apiAdmin('/api/v1/admin/regras/' + r.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ recomendacao: nova.trim() }) });
        await desenharRegras();
      });
    });
    const btnEstado = document.createElement('button');
    btnEstado.type = 'button';
    btnEstado.className = 'rv-link';
    btnEstado.textContent = r.is_active ? 'desativar' : 'reativar';
    btnEstado.addEventListener('click', () => acaoAdmin(async () => {
      await apiAdmin('/api/v1/admin/regras/' + r.id, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ is_active: !r.is_active }) });
      await desenharRegras();
    }));
    acoes.append(btnRec, btnEstado);
    li.append(nivel, texto, marcas, acoes);
    lista.appendChild(li);
  });
}
el('form-regra').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const nivel = el('regra-nivel').value;
  const corpo = {
    tipo: el('regra-tipo').value, termo: el('regra-termo').value.trim(),
    recomendacao: el('regra-recomendacao').value.trim(), severidade: el('regra-severidade').value,
    nao_negociavel: el('regra-inegociavel').checked
  };
  if (nivel === 'cliente') {
    if (!clienteSelecionado) { erroAdmin('Escolha o cliente em "Cadastrando para" antes de criar uma regra de cliente.'); return; }
    corpo.cliente_id = clienteSelecionado.id;
  } else if (nivel === 'projeto') {
    const projetoId = el('regras-projeto').value;
    if (!projetoId) { erroAdmin('Escolha o projeto em "Cadastrando para" antes de criar uma regra de projeto.'); return; }
    corpo.projeto_id = Number(projetoId);
  }
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/regras', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo) });
    el('regra-termo').value = '';
    el('regra-recomendacao').value = '';
    el('regra-inegociavel').checked = false;
    await desenharRegras();
  }, ev.submitter);
});

/* --- Criterios ------------------------------------------------------------ */
function alvoCriterio() {
  const nivel = el('criterio-nivel').value;
  if (nivel === 'cliente') {
    if (!clienteSelecionado) return { erro: 'Escolha o cliente em "Cadastrando para", no alto desta seção.' };
    return { cliente_id: clienteSelecionado.id };
  }
  if (nivel === 'projeto') {
    const projetoId = el('regras-projeto').value;
    if (!projetoId) return { erro: 'Escolha o projeto em "Cadastrando para", no alto desta seção.' };
    return { projeto_id: Number(projetoId) };
  }
  return {};
}
function avisarCategoriasVazias() {
  const total = document.querySelectorAll('.cat-check').length;
  const marcadas = document.querySelectorAll('.cat-check:checked').length;
  mostrar('aviso-categorias-vazias', total > 0 && marcadas === 0);
}
async function desenharCriterios() {
  const projetoId = el('regras-projeto').value;
  const dados = await apiAdmin('/api/v1/admin/criterios' + filtroDeAlvo());
  /* Ausente = "nao configurado, todas valem": as caixas nascem TODAS MARCADAS.
     Desmarcar todas e ato explicito e envia `[]` (P0.1). */
  const vigentes = dados.vigente && dados.vigente.categorias_ativas;
  const marcadas = new Set(vigentes || dados.categorias_disponiveis);
  el('criterio-categorias').innerHTML = dados.categorias_disponiveis.map((c) => `
    <label class="rv-check rv-check--linha">
      <input type="checkbox" class="cat-check" value="${esc(c)}" aria-label="Reportar categoria ${esc(c)}" ${marcadas.has(c) ? 'checked' : ''}>
      <span>${esc(c)}</span>
    </label>`).join('');
  document.querySelectorAll('.cat-check').forEach((c) => c.addEventListener('change', avisarCategoriasVazias));
  avisarCategoriasVazias();
  const vig = dados.vigente;
  el('criterio-vigente').textContent = !projetoId
    ? 'Escolha um projeto acima para ver o critério combinado que vale nele.'
    : (vig && Object.keys(vig).length
        ? `Vale neste projeto — tom: ${vig.tom || '—'} · público: ${vig.publico_alvo || '—'}`
          + ` · categorias: ${!vig.categorias_ativas ? 'todas' : (vig.categorias_ativas.length ? vig.categorias_ativas.join(', ') : 'NENHUMA (a IA não analisa este projeto)')}`
        : 'Nenhum critério configurado para este projeto.');
  const lista = el('lista-criterios');
  lista.innerHTML = '';
  dados.registros.forEach((c) => {
    const li = document.createElement('li');
    const nivel = seloNivel(c.nivel, null, '');
    const texto = document.createElement('span');
    texto.className = c.is_active ? 'rv-nome' : 'rv-nome rv-nome--inativo';
    texto.textContent = [
      c.tom && `tom: ${c.tom}`, c.publico_alvo && `público: ${c.publico_alvo}`,
      c.instrucoes && 'instruções', c.categorias_ativas && `${c.categorias_ativas.length} categoria(s)`,
    ].filter(Boolean).join(' · ') || '(vazio)';
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'rv-link';
    btn.textContent = c.is_active ? 'desativar' : 'reativar';
    btn.addEventListener('click', () => acaoAdmin(async () => {
      await apiAdmin(`/api/v1/admin/criterios/${c.id}?ativo=${!c.is_active}`, { method: 'PATCH' });
      await desenharCriterios();
    }));
    li.append(nivel, texto, btn);
    lista.appendChild(li);
  });
}
el('form-criterio').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const alvoDoCriterio = alvoCriterio();
  if (alvoDoCriterio.erro) { erroAdmin(alvoDoCriterio.erro); return; }
  const marcadas = [...document.querySelectorAll('.cat-check')].filter((c) => c.checked).map((c) => c.value);
  const corpo = { ...alvoDoCriterio };
  const tom = el('criterio-tom').value.trim();
  const publico = el('criterio-publico').value.trim();
  const instrucoes = el('criterio-instrucoes').value.trim();
  if (tom) corpo.tom = tom;
  if (publico) corpo.publico_alvo = publico;
  if (instrucoes) corpo.instrucoes = instrucoes;
  corpo.categorias_ativas = marcadas;   // SEMPRE, inclusive vazio (P0.1)
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/criterios', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo) });
    el('criterio-tom').value = '';
    el('criterio-publico').value = '';
    el('criterio-instrucoes').value = '';
    await desenharCriterios();
  }, ev.submitter);
});

/* --- Guias e candidatas --------------------------------------------------- */
const CORES_STATUS_GUIA = {
  Pendente: 'rv-pill rv-pill--contorno', Processando: 'rv-pill rv-pill--aviso',
  Processado: 'rv-pill rv-pill--ok', Falha: 'rv-pill rv-pill--erro',
};
async function desenharGuias() {
  const guias = await apiAdmin('/api/v1/admin/guias');
  const lista = el('lista-guias');
  lista.innerHTML = '';
  if (!guias.length) { lista.innerHTML = '<li class="rv-fraco">Nenhum guia enviado ainda.</li>'; return; }
  guias.forEach((g) => {
    const li = document.createElement('li');
    const nivel = seloNivel(g.nivel, g.alvo_nome, g.alvo_nome ? `As regras aprovadas deste guia valem só para ${g.alvo_nome}.` : '');
    const nome = document.createElement('span');
    nome.className = 'rv-nome';
    nome.textContent = `${g.nome_arquivo} (${g.formato})`;
    const estado = document.createElement('span');
    estado.className = (CORES_STATUS_GUIA[g.status] || 'rv-pill') + ' rv-pill--mini';
    estado.textContent = g.status === 'Processado'
      ? `${g.pendentes} pendente(s) · ${g.aprovadas} aprovada(s) · ${g.rejeitadas} rejeitada(s)`
      : (g.erro ? `${g.status}: ${g.erro}` : g.status);
    const acoes = document.createElement('span');
    acoes.className = 'rv-acoes-linha';
    if (g.status !== 'Processado') {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'rv-link';
      btn.textContent = 'extrair regras';
      btn.addEventListener('click', async () => {
        const ok = await confirmar({
          titulo: `Ler "${g.nome_arquivo}" com a IA para propor regras?`,
          texto: 'A leitura pode levar alguns minutos, dependendo do tamanho do guia, e consome a IA configurada. As regras propostas ficam como candidatas e só passam a valer depois que você aprovar uma a uma.',
          ok: 'Ler o guia', acionador: btn,
        });
        if (!ok) return;
        estado.textContent = 'lendo com a IA… (pode levar alguns minutos)';
        estado.className = 'rv-pill rv-pill--marca rv-pill--mini animate-pulse';
        acaoAdmin(async () => {
          try {
            await apiAdmin(`/api/v1/admin/guias/${g.id}/extrair`, { method: 'POST' });
          } finally {
            /* Repinta TAMBEM quando falha: senao a linha ficaria em "lendo com a
               IA…" para sempre, indistinguivel de leitura em curso. */
            await desenharGuias();
          }
          await verCandidatas(g);
        }, btn, 'lendo o guia…');
      });
      acoes.appendChild(btn);
    }
    if (g.total_candidatas) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'rv-link';
      btn.textContent = 'ver propostas';
      btn.addEventListener('click', () => acaoAdmin(() => verCandidatas(g)));
      acoes.appendChild(btn);
    }
    li.append(nivel, nome, estado, acoes);
    /* O que a IA entendeu do documento, ANTES da lista de propostas. */
    if (g.leitura) {
      const box = document.createElement('div');
      box.className = 'w-full mt-1 ' + (g.leitura.e_guia_de_estilo ? 'rv-alerta' : 'rv-alerta rv-alerta--aviso');
      const partes = [];
      if (!g.leitura.e_guia_de_estilo) partes.push('<p class="font-semibold mb-1">A IA não reconheceu este arquivo como um guia de estilo. Confira o documento antes de aprovar as regras — regra tirada de outro tipo de material tende a ser invenção.</p>');
      if (g.leitura.resumo) partes.push(`<p><strong>Entendimento:</strong> ${esc(g.leitura.resumo)}</p>`);
      if ((g.leitura.temas || []).length) partes.push('<p class="mt-1"><strong>Temas:</strong> ' + g.leitura.temas.map((t) => esc(t)).join(' · ') + '</p>');
      if (g.leitura.nao_extraido) partes.push(`<p class="mt-1"><strong>Não virou regra:</strong> ${esc(g.leitura.nao_extraido)}</p>`);
      box.innerHTML = partes.join('');
      if (partes.length) li.appendChild(box);
    }
    lista.appendChild(li);
  });
}
async function verCandidatas(guia) {
  const candidatas = await apiAdmin(`/api/v1/admin/guias/${guia.id}/candidatas`);
  el('candidatas-guia').textContent = guia.alvo_nome
    ? `· ${guia.nome_arquivo} · aprovar cria regra para ${guia.alvo_nome}`
    : `· ${guia.nome_arquivo} · aprovar cria regra no padrão da casa (todos os clientes)`;
  const lista = el('lista-candidatas');
  lista.innerHTML = '';
  if (!candidatas.length) lista.innerHTML = '<li class="rv-fraco">Nenhuma regra proposta neste guia.</li>';
  candidatas.forEach((c) => {
    const li = document.createElement('li');
    const texto = document.createElement('span');
    texto.className = c.status === 'Pendente' ? 'rv-nome' : 'rv-nome rv-nome--inativo';
    texto.textContent = `${c.termo} → ${c.recomendacao}`;
    if (c.trecho_origem) texto.title = c.trecho_origem;
    const estado = document.createElement('span');
    estado.className = (c.status === 'Aprovada' ? 'rv-pill rv-pill--ok' : c.status === 'Rejeitada' ? 'rv-pill' : 'rv-pill rv-pill--aviso') + ' rv-pill--mini';
    estado.textContent = c.status;
    li.append(texto, estado);
    if (c.status === 'Pendente') {
      const acoes = document.createElement('span');
      acoes.className = 'rv-acoes-linha';
      [['aprovar', 'aprovar'], ['rejeitar', 'rejeitar']].forEach(([rotulo, acao]) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'rv-link';
        btn.textContent = rotulo;
        btn.addEventListener('click', () => acaoAdmin(async () => {
          await apiAdmin(`/api/v1/admin/candidatas/${c.id}/${acao}`, { method: 'POST' });
          await desenharGuias();
          await verCandidatas(guia);
          await desenharRegras();
        }));
        acoes.appendChild(btn);
      });
      li.appendChild(acoes);
    }
    lista.appendChild(li);
  });
  mostrar('bloco-candidatas', true);
}
el('form-guia').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const arquivo = el('guia-arquivo').files[0];
  if (!arquivo) { erroAdmin('Escolha o arquivo do guia.'); return; }
  const LIMITE_GUIA = 23 * 1024 * 1024;   // espelha GUIA_MAX_BYTES no servidor
  if (arquivo.size > LIMITE_GUIA) {
    erroAdmin(`O guia tem ${formatarTamanho(arquivo.size)} e o limite é 23 MB. Envie um arquivo menor ou divida o guia em partes.`);
    return;
  }
  const nivel = el('guia-nivel').value;
  const dados = new FormData();
  dados.append('arquivo', arquivo);
  if (nivel === 'cliente') {
    if (!clienteSelecionado) { erroAdmin('Escolha o cliente em "Cadastrando para" antes de enviar um guia de cliente.'); return; }
    dados.append('cliente_id', clienteSelecionado.id);
  } else if (nivel === 'projeto') {
    const projetoId = el('regras-projeto').value;
    if (!projetoId) { erroAdmin('Escolha o projeto em "Cadastrando para" antes de enviar um guia de projeto.'); return; }
    dados.append('projeto_id', projetoId);
  }
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/guias', { method: 'POST', body: dados });   // FormData: o navegador gera o boundary
    el('guia-arquivo').value = '';
    await desenharGuias();
  }, ev.submitter);
});

/* --- Paleta de marca (RF-050; formulario escondido desde 2026-09-06) ------ */
async function desenharPaletas() {
  const dados = await apiAdmin('/api/v1/admin/paletas' + filtroDeAlvo());
  const lista = el('lista-paletas');
  lista.innerHTML = '';
  if (!dados.registros.length) lista.innerHTML = '<li class="rv-fraco">Nenhuma paleta cadastrada — a verificação de cor não roda.</li>';
  dados.registros.forEach((p) => {
    const li = document.createElement('li');
    li.appendChild(seloNivel(p.nivel, null, ''));
    [['proibidas', p.cores_proibidas], ['permitidas', p.cores_permitidas]].forEach(([rotulo, cores]) => {
      if (!cores || !cores.length) return;
      const bloco = document.createElement('span');
      bloco.className = 'flex items-center gap-1 rv-fraco';
      bloco.textContent = `${rotulo}:`;
      cores.forEach((c) => {
        const amostra = document.createElement('span');
        amostra.className = 'inline-block h-3 w-3 rounded border';
        amostra.style.backgroundColor = c;
        amostra.setAttribute('aria-hidden', 'true');
        const codigo = document.createElement('span');
        codigo.textContent = c;   // o codigo vem escrito ao lado: nao depende de cor
        bloco.append(amostra, codigo);
      });
      li.appendChild(bloco);
    });
    lista.appendChild(li);
  });
  el('paleta-aviso').textContent = dados.aviso;
}
el('form-paleta').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const nivel = el('paleta-nivel').value;
  const corpo = {};
  if (nivel === 'cliente') {
    if (!clienteSelecionado) { erroAdmin('Selecione um cliente em "Cadastrando para".'); return; }
    corpo.cliente_id = clienteSelecionado.id;
  } else if (nivel === 'projeto') {
    const projetoId = el('regras-projeto').value;
    if (!projetoId) { erroAdmin('Escolha um projeto em "Cadastrando para".'); return; }
    corpo.projeto_id = Number(projetoId);
  }
  corpo[el('paleta-lista').value] = el('paleta-cores').value.split(',').map((c) => c.trim()).filter(Boolean);
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/paletas', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo) });
    el('paleta-cores').value = '';
    await desenharPaletas();
  }, ev.submitter);
});

/* --- Qual IA revisa o que (CFG-1) ----------------------------------------- */
const ROTULO_TIPO_IA = { texto: 'Texto do material', visual: 'Telas (imagens)', guia: 'Leitura de guia de estilo' };
let provedoresIA = [];
let modelosComPreco = [];

async function desenharConfigIA() {
  const dados = await apiAdmin('/api/v1/admin/config-ia');
  provedoresIA = dados.provedores || [];
  modelosComPreco = dados.modelos_com_preco || [];
  el('lista-config-ia').innerHTML = (dados.linhas || []).map((linha) => {
    const daPlataforma = linha.origem === 'plataforma';
    /* Nome NOVO para HTML NOVO: a lista de excecoes do lint autoriza por nome. */
    const seloOrigem = daPlataforma
      ? '<span class="rv-pill rv-pill--marca rv-pill--mini">definido aqui</span>'
      : '<span class="rv-pill rv-pill--contorno rv-pill--mini">herdado do servidor</span>';
    const opcoesProvedor = provedoresIA.map(
      (p) => `<option value="${esc(p)}"${p === linha.provedor ? ' selected' : ''}>${esc(p)}</option>`).join('');
    const itensAviso = (linha.avisos || []).map((a) => `<li>${esc(a)}</li>`).join('');
    const blocoAvisos = itensAviso ? `<ul class="rv-alerta rv-alerta--aviso mt-2">${itensAviso}</ul>` : '';
    return `
      <div class="rv-superficie-2" data-tipo="${esc(linha.tipo)}">
        <div class="flex flex-wrap items-center gap-2">
          <span class="font-semibold min-w-0 flex-1 rv-quebra">${esc(ROTULO_TIPO_IA[linha.tipo] || linha.tipo)}</span>
          ${seloOrigem}
        </div>
        <div class="flex flex-wrap items-center gap-2 mt-2">
          <label for="config-prov-${esc(linha.tipo)}" class="apenas-leitor">Provedor de ${esc(ROTULO_TIPO_IA[linha.tipo] || linha.tipo)}</label>
          <select id="config-prov-${esc(linha.tipo)}" class="rv-input rv-input--pequeno" style="width:auto">${opcoesProvedor}</select>
          <label for="config-modelo-${esc(linha.tipo)}" class="apenas-leitor">Modelo de ${esc(ROTULO_TIPO_IA[linha.tipo] || linha.tipo)}</label>
          <input id="config-modelo-${esc(linha.tipo)}" type="text" list="modelos-com-preco" value="${esc(linha.modelo || '')}" placeholder="modelo" class="rv-input rv-input--pequeno flex-1">
          <button type="button" data-salvar="${esc(linha.tipo)}" class="rv-botao rv-botao--primario rv-botao--pequeno">Salvar</button>
          <button type="button" data-herdar="${esc(linha.tipo)}"${daPlataforma ? '' : ' disabled'} class="rv-botao rv-botao--pequeno">Voltar ao servidor</button>
        </div>
        ${blocoAvisos}
      </div>`;
  }).join('');
  el('modelos-com-preco').innerHTML = modelosComPreco.map((m) => `<option value="${esc(m)}"></option>`).join('');
}
function erroConfigIA(mensagem) {
  const p = el('config-ia-erro');
  p.textContent = mensagem || '';
  p.hidden = !mensagem;
}
el('lista-config-ia').addEventListener('click', async (ev) => {
  const salvar = ev.target.closest('[data-salvar]');
  const herdar = ev.target.closest('[data-herdar]');
  if (!salvar && !herdar) return;
  const botao = salvar || herdar;
  const tipo = botao.dataset.salvar || botao.dataset.herdar;
  erroConfigIA('');
  const corpo = herdar ? { provedor: null } : { provedor: el(`config-prov-${tipo}`).value, modelo: el(`config-modelo-${tipo}`).value };
  try {
    await comBotaoOcupado(botao, 'Salvando…', async () => {
      await apiAdmin(`/api/v1/admin/config-ia/${encodeURIComponent(tipo)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(corpo),
      });
    });
    await desenharConfigIA();
    carregarPainelCustos();
  } catch (erro) {
    erroConfigIA(erro.message);   // a recusa do servidor nomeia modelo, provedor e padrao
  }
});

/* --- Custos e limites (P0.12) -------------------------------------------- */
const CORES_BARRA = {
  bloqueado: 'rv-trilho-barra bg-erro',
  alerta: 'rv-trilho-barra bg-aviso',
  ok: 'rv-trilho-barra',
  desligado: 'rv-trilho-barra bg-linha',
};
async function carregarPainelCustos() {
  let d;
  try {
    d = await apiJson('/api/v1/admin/custos');
  } catch (erro) {
    mostrar('painel-custos', false);
    el('custos-indisponivel').textContent = erro.status === 403
      ? 'O painel de custos é só de quem administra.'
      : 'Não foi possível carregar o painel de custos: ' + erro.message;
    mostrar('custos-indisponivel', true);
    return;
  }
  mostrar('custos-indisponivel', false);
  el('custos-mes').textContent = `${d.mes} · provedor ativo: ${d.provedor_ativo}` + (d.precos_configurados ? '' : ' · sem tabela de preços configurada');
  el('custos-provedores').innerHTML = d.provedores.map((p) => {
    const cor = CORES_BARRA[p.estado] || CORES_BARRA.ok;
    const barra = p.percentual == null ? '' : `
      <div class="rv-trilho mt-2" role="progressbar" aria-label="Consumo do teto mensal" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Number(Math.min(100, p.percentual))}"><span class="${cor}" style="width: ${Number(Math.min(100, p.percentual))}%"></span></div>`;
    const teto = p.teto_usd == null
      ? '<span class="rv-fraco">sem teto configurado</span>'
      : `${usd(p.consumido_usd)} de ${usd(p.teto_usd)} (${Number(p.percentual)}%)`;
    return `
      <div class="rv-superficie-2">
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <p class="font-semibold">${esc(p.provedor)}${p.ativo ? ' <span class="rv-pill rv-pill--marca rv-pill--mini">em uso</span>' : ''}</p>
          <p class="text-sm">${teto}</p>
        </div>
        <p class="rv-fraco mt-1">${Number(p.revisoes)} revisão(ões) com custo medido${p.revisoes_sem_preco ? ` · <strong>${Number(p.revisoes_sem_preco)} sem preço configurado</strong> (fora desta soma)` : ''}</p>
        ${barra}
      </div>`;
  }).join('');
  const ativo = d.provedores.find((p) => p.ativo);
  if (ativo && (ativo.estado === 'alerta' || ativo.estado === 'bloqueado')) {
    el('custos-alerta').textContent = ativo.estado === 'bloqueado'
      ? `Teto do mês atingido em ${ativo.provedor} (${usd(ativo.consumido_usd)} de ${usd(ativo.teto_usd)}). Novos envios estão sendo recusados.`
      : `Consumo em ${ativo.percentual}% do teto do mês em ${ativo.provedor} (${usd(ativo.consumido_usd)} de ${usd(ativo.teto_usd)}).`;
    mostrar('custos-alerta', true);
  } else {
    mostrar('custos-alerta', false);
  }
  // Pior caso por revisao (P1.2): o teto mensal so age depois; este e o freio de antes.
  const pior = d.pior_caso || null;
  if (pior && (pior.resumo || pior.usd != null)) {
    el('custos-pior-caso').textContent = '';
    const t = document.createElement('p'); t.className = 'rv-mini'; t.textContent = 'Pior caso configurado por revisão';
    const v = document.createElement('p'); v.className = 'font-semibold mt-1'; v.textContent = pior.usd == null ? 'não estimável (modelo sem preço)' : usd(pior.usd);
    const r = document.createElement('p'); r.className = 'rv-fraco mt-1'; r.textContent = [pior.resumo, pior.aviso].filter(Boolean).join(' ');
    el('custos-pior-caso').append(t, v, r);
    mostrar('custos-pior-caso', true);
  } else {
    mostrar('custos-pior-caso', false);
  }
  el('custos-ultimas').innerHTML = d.ultimas_revisoes.length ? `
    <p class="rv-mini mb-2">Últimas revisões com consumo medido</p>
    <div class="overflow-x-auto">
      <table class="rv-tabela-simples">
        <caption class="apenas-leitor">Últimas revisões com consumo de IA medido</caption>
        <thead><tr>
          <th scope="col">Arquivo</th><th scope="col">Modelo</th>
          <th scope="col" class="rv-num">Tokens</th><th scope="col" class="rv-num">Custo</th>
        </tr></thead>
        <tbody>
          ${d.ultimas_revisoes.slice(0, 5).map((r) => `
            <tr>
              <td>${esc(r.arquivo)}</td>
              <td>${esc(r.modelo)}</td>
              <td class="rv-num">${r.tokens == null ? '—' : Number(r.tokens).toLocaleString('pt-BR')}</td>
              <td class="rv-num">${r.custo_usd == null ? 'sem preço' : usd(r.custo_usd)}</td>
            </tr>`).join('')}
        </tbody>
      </table>
    </div>` : '';
  el('custos-aviso').textContent = d.aviso;
  mostrar('painel-custos', true);
}

/* =========================================================================
   12. Perfil e a propria senha
   ========================================================================= */
/* A rota da troca de senha vive em `/api/v1/auth/senha`. A constante guarda o
   sufixo porque e o que a verificacao de autenticacao procura no fonte. */
const CAMINHO_SENHA = '/auth/senha';

function mostrarMsgSenha(texto, ok) {
  const p = el('msg-minha-senha');
  p.textContent = texto;
  p.className = ok ? 'rv-alerta rv-alerta--ok' : 'rv-alerta rv-alerta--erro';
  p.hidden = false;
}
el('btn-minha-senha').addEventListener('click', () => {
  fecharPopovers();
  mostrar('msg-minha-senha', false);
  abrirModal('painel-minha-senha', { acionador: el('btn-perfil'), focoInicial: 'senha-atual' });
});
el('fechar-minha-senha').setAttribute('data-fecha-modal', '');
el('fechar-minha-senha').addEventListener('click', () => fecharModal('painel-minha-senha'));
el('form-minha-senha').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  try {
    await comBotaoOcupado(ev.submitter, 'Trocando…', async () => {
      // Passa por api(): renova o token e trata 401. Senha atual errada e 422, nao 401.
      const r = await api('/api/v1' + CAMINHO_SENHA, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ senha_atual: el('senha-atual').value, senha_nova: el('senha-nova').value })
      });
      if (r.status === 204) {
        el('senha-atual').value = '';   // senha que fica na tela e senha lida por cima do ombro
        el('senha-nova').value = '';
        mostrarMsgSenha('Senha trocada. Use a nova no próximo login.', true);
      }
    });
  } catch (e) {
    mostrarMsgSenha(e.message || 'Não foi possível trocar a senha.', false);
  }
});
el('btn-sair').addEventListener('click', () => { rotaPendente = null; sair(false); });

/* =========================================================================
   13. Inicializacao
   ========================================================================= */
function iniciais(email) {
  const nome = String(email || '').split('@')[0];
  const partes = nome.split(/[._-]+/).filter(Boolean);
  const letras = partes.slice(0, 2).map((p) => p.charAt(0).toUpperCase()).join('');
  return letras || '?';
}
function primeiroNome(email) {
  const primeiro = String(email || '').split('@')[0].split('.')[0];
  return primeiro ? primeiro.charAt(0).toUpperCase() + primeiro.slice(1) : email;
}

async function iniciarApp() {
  mostrar('tela-login', false);
  mostrar('app', true);
  const email = pegarEmail();
  el('lateral-nome').textContent = primeiroNome(email);
  el('lateral-papel').textContent = 'Acesso de revisão';
  el('perfil-nome').textContent = primeiroNome(email);
  el('perfil-email').textContent = email;
  el('btn-perfil').textContent = iniciais(email);
  el('btn-perfil').setAttribute('aria-label', 'Conta e sessão de ' + email);
  aplicarTema(lerTema(), false);
  montarAbasEntrada();          // antes dos projetos: define o `accept` do campo
  await carregarCapacidades();  // o que o servidor faz — antes de oferecer
  carregarProjetos();           // sem await: o seletor enche enquanto a tela abre
  carregarCadastro();           // decide o menu de Gestao pelo 403
  // Destino: o que estava aberto quando a sessao expirou, ou a rota do endereco,
  // ou a visao geral.
  if (rotaPendente) { const destino = rotaPendente; rotaPendente = null; location.hash = destino; }
  else if (!location.hash || location.hash === '#/' || location.hash === '#') location.hash = '#/visao-geral';
  aplicarRota();
}

el('form-login').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  mostrar('erro-login', false);
  try {
    await comBotaoOcupado(el('btn-login'), 'Entrando…', async () => {
      // OAuth2: formulario com "username" e "password".
      const corpo = new URLSearchParams({ username: el('email').value.trim(), password: el('senha').value });
      const resposta = await fetch(API + '/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: corpo
      });
      if (resposta.status === 429) throw new Error('Muitas tentativas. Aguarde um pouco antes de tentar de novo.');
      if (!resposta.ok) throw new Error('E-mail ou senha incorretos.');
      const dados = await resposta.json();
      salvarToken(dados.access_token);
      salvarEmail(el('email').value.trim());
      el('senha').value = '';
      await iniciarApp();
    });
  } catch (erro) {
    el('erro-login').textContent = erro.message;
    mostrar('erro-login', true);
  }
});

/* =========================================================================
   QA do curso (Revvisa 2.0, 2026-12-03)
   =========================================================================
   O QA nao roda no servidor: roda no Claude Code de quem revisa, aberto por um
   .bat que leva so o endereco da API, o numero do pedido e um token de 24 h.
   Estas telas pedem o QA, entregam o .bat e acompanham o que o kit avisa.
   Todo dado vindo do servidor passa por esc()/Number(): o andamento e escrito
   pela IA, e a IA le o curso do cliente — entrada nao confiavel. */

const ROTULO_SITUACAO_QA = {
  aguardando: 'Esperando o .bat', em_andamento: 'Em andamento', concluido: 'Concluído',
  parcial: 'Parcial', falhou: 'Falhou', cancelado: 'Cancelado',
};
const CLASSE_SITUACAO_QA = {
  aguardando: 'rv-pill rv-pill--contorno', em_andamento: 'rv-pill rv-pill--marca',
  concluido: 'rv-pill rv-pill--ok', parcial: 'rv-pill rv-pill--aviso',
  falhou: 'rv-pill rv-pill--erro', cancelado: 'rv-pill',
};
const ETAPA_PROJETO_QA = { alfa: 'Alfa', beta: 'Beta', final: 'Final' };
const qaAtivo = (q) => q.situacao === 'aguardando' || q.situacao === 'em_andamento';
const CRITERIOS_QA = [
  ['rq', 'Ajustes do RQ (30%)'], ['funcionalidade', 'Funcionalidade (25%)'],
  ['conteudo', 'Português e conteúdo (20%)'], ['responsividade', 'Responsividade (15%)'],
  ['tecnico', 'Técnico e acessibilidade (10%)'],
];
const notaBr = (n) => (n == null ? '—' : Number(n).toFixed(1).replace('.', ','));
const pillSituacaoQa = (s) => `<span class="${CLASSE_SITUACAO_QA[s] || 'rv-pill'}">${esc(ROTULO_SITUACAO_QA[s] || s)}</span>`;

async function criarPedidoQa(revisaoId) {
  const dados = new FormData();
  dados.append('projeto_id', el('projeto').value);
  if (revisaoId) dados.append('revisao_id', String(revisaoId));
  dados.append('link_curso', el('qa-link').value.trim());
  dados.append('pmf', el('qa-pmf').value.trim());
  dados.append('ferramenta_autoria', el('qa-ferramenta').value);
  dados.append('etapa_projeto', el('qa-etapa').value);
  dados.append('rodada', String(Math.max(1, Number(el('qa-rodada').value) || 1)));
  dados.append('fora_de_proposito', el('qa-fora').value);
  dados.append('observacoes', el('qa-obs').value);
  const rq = el('qa-rq').files && el('qa-rq').files[0];
  if (rq) dados.append('rq', rq);
  return apiJson('/api/v1/qa/pedidos', { method: 'POST', body: dados });
}

function limparCamposQa() {
  ['qa-link', 'qa-pmf', 'qa-fora', 'qa-obs'].forEach((id) => { el(id).value = ''; });
  el('qa-rq').value = '';
  el('qa-rodada').value = '1';
  el('esc-qa').checked = false;
  atualizarAvisoEscopo();
}

/* --- Lista -------------------------------------------------------------- */
async function carregarListaQa(geracao) {
  mostrar('erro-qa-lista', false);
  let pedidos;
  try {
    pedidos = await apiJson('/api/v1/qa/pedidos');
  } catch (erro) {
    if (geracao !== geracaoRota) return;
    el('erro-qa-lista').textContent = erro.message;
    mostrar('erro-qa-lista', true);
    return;
  }
  if (geracao !== geracaoRota) return;
  el('qa-lista').innerHTML = pedidos.map((q) => `
    <div class="rv-linha">
      <div>
        <strong>${esc(q.projeto_nome)}${esc(q.pmf ? ' · PMF ' + q.pmf : '')}</strong>
        <small>${esc(q.cliente_nome)} · ${esc(ETAPA_PROJETO_QA[q.etapa_projeto] || q.etapa_projeto)} · rodada ${Number(q.rodada)} · ${esc(dataCurta(q.data_criacao))} · #${Number(q.id)}</small>
      </div>
      <div class="rv-celula">${q.nota_final != null ? `Nota <strong class="rv-quebra">${esc(notaBr(q.nota_final))}</strong>` : esc(q.etapa_atual || '')}</div>
      <div class="rv-celula">${q.situacao === 'concluido'
        ? (q.validado_em ? '<span class="rv-pill rv-pill--ok">Validado</span>' : '<span class="rv-pill rv-pill--aviso">Para validar</span>')
        : `<span class="${esc(CLASSE_SITUACAO_QA[q.situacao] || 'rv-pill')}">${esc(ROTULO_SITUACAO_QA[q.situacao] || q.situacao)}</span>`}</div>
      <div class="rv-linha-acoes">
        <button type="button" class="rv-botao rv-botao--pequeno" data-abrir-qa="${Number(q.id)}">${qaAtivo(q) ? 'Acompanhar' : (q.situacao === 'concluido' && !q.validado_em ? 'Validar' : 'Abrir')}</button>
      </div>
    </div>`).join('');
  mostrar('qa-lista-vazio', pedidos.length === 0);
  pararAtualizacaoDeLista();
  if (pedidos.some(qaAtivo)) timerLista = setInterval(() => carregarListaQa(geracao), 8000);
}
document.addEventListener('click', (ev) => {
  const botao = ev.target.closest('[data-abrir-qa]');
  if (botao) navegar('qa/' + Number(botao.dataset.abrirQa));
});
el('btn-qa-atualizar').addEventListener('click', () =>
  comBotaoOcupado(el('btn-qa-atualizar'), 'Atualizando…', () => carregarListaQa(geracaoRota)));
el('btn-qa-novo').addEventListener('click', () => {
  el('esc-qa').checked = true;
  navegar('nova');
});
el('btn-qa-lista').addEventListener('click', () => navegar('qa'));

/* --- Acompanhar ---------------------------------------------------------- */
let qaAberto = null;

async function abrirQa(id, geracao) {
  qaAberto = null;
  qaAba = 'achados';
  qaEditando = null;
  mostrar('erro-qa-triagem', false);
  el('qa-id').textContent = '#' + Number(id);
  el('qa-titulo').textContent = 'Carregando…';
  el('qa-subtitulo').textContent = '';
  el('qa-eventos').innerHTML = '';
  el('qa-dados').innerHTML = '';
  mostrar('erro-qa', false);
  mostrar('qa-plano-b', false);
  mostrar('qa-bat-validade', false);
  await consultarQa(id, geracao);
  if (timerPolling) clearInterval(timerPolling);
  timerPolling = setInterval(() => consultarQa(id, geracao), 4000);
}

async function consultarQa(id, geracao) {
  let q;
  try {
    q = await apiJson('/api/v1/qa/pedidos/' + Number(id));
  } catch (erro) {
    if (geracao !== geracaoRota) return;
    el('qa-titulo').textContent = 'Pedido de QA #' + Number(id);
    el('erro-qa').textContent = erro.status === 404 ? 'Pedido não encontrado ou sem acesso.' : erro.message;
    mostrar('erro-qa', true);
    pararPolling();
    return;
  }
  if (geracao !== geracaoRota) return;
  qaAberto = q;
  desenharQa(q);
  if (!qaAtivo(q)) pararPolling();
}

function desenharQa(q) {
  el('qa-titulo').textContent = q.projeto_nome + (q.pmf ? ' · PMF ' + q.pmf : '');
  el('qa-subtitulo').textContent = `${q.cliente_nome} · etapa ${ETAPA_PROJETO_QA[q.etapa_projeto] || q.etapa_projeto} · rodada ${q.rodada}`;
  el('qa-situacao').innerHTML = pillSituacaoQa(q.situacao);
  el('qa-atualizado').textContent = 'atualizado ' + new Date().toLocaleTimeString('pt-BR');
  mostrar('qa-barra', q.situacao === 'em_andamento');
  mostrar('qa-cancelar-caixa', qaAtivo(q));
  mostrar('qa-texto-caixa', !!q.revisao_id);
  mostrar('qa-abrir', qaAtivo(q));

  const agora = el('qa-etapa-agora');
  if (q.situacao === 'em_andamento' && q.etapa_atual) {
    agora.textContent = 'Agora: ' + q.etapa_atual;
    mostrar('qa-etapa-agora', true);
  } else if (q.situacao === 'aguardando') {
    agora.textContent = 'Esperando quem revisa abrir o .bat no próprio computador.';
    mostrar('qa-etapa-agora', true);
  } else {
    mostrar('qa-etapa-agora', false);
  }

  // Resultado: nota previa e o resumo do que voltou. A validacao de cada
  // achado fica na triagem, abaixo (desenharTriagemQa).
  const r = q.resumo;
  mostrar('qa-resultado', q.nota_final != null);
  if (q.nota_final != null) {
    el('qa-nota').textContent = notaBr(q.nota_final);
    el('qa-resultado-ajuda').textContent = q.validado_em
      ? `Achados validados por ${q.validado_por_email || 'quem revisa'} em ${dataCurta(q.validado_em)}.`
      : 'Os achados ainda precisam ser validados por quem revisa. A IA não decide.';
    const criterios = (q.nota && q.nota.criterios) || {};
    el('qa-criterios').innerHTML = CRITERIOS_QA
      .filter(([chave]) => chave in criterios)
      .map(([chave, rotulo]) => `
        <div class="rv-doc" style="grid-template-columns: minmax(0,1fr) auto">
          <dt class="rv-fraco">${esc(rotulo)}</dt><dd class="font-semibold">${esc(criterios[chave] == null ? 'não avaliado' : notaBr(criterios[chave]))}</dd>
        </div>`).join('')
      + (q.nota && q.nota.observacao ? `<p class="rv-mini mt-1">${esc(q.nota.observacao)}</p>` : '');
    const itens = r ? [
      ['Achados para validar', r.achados],
      ['Impedem publicação (gravidade alta)', r.impedem_publicacao],
      ['Pedidos do RQ aplicados', r.aplicados],
      ['Aplicados em parte', r.em_parte],
      ['Não aplicados', r.nao_aplicados],
      ['Dependem de terceiros', r.depende_de_fora],
      ['Divergências com o RQ', r.divergencias],
      ['Para conferir à mão', r.conferir_a_mao],
    ] : [];
    el('qa-resumo').innerHTML = itens.map(([rotulo, valor]) => `
      <div class="rv-doc" style="grid-template-columns: minmax(0,1fr) auto">
        <dt class="rv-fraco">${esc(rotulo)}</dt><dd class="font-semibold">${Number(valor || 0)}</dd>
      </div>`).join('');
  }

  // Linha do tempo: o mais recente por ultimo, como o kit avisou.
  el('qa-eventos').innerHTML = (q.eventos || []).map((e, i, todos) => {
    const ultimo = i === todos.length - 1;
    const classe = ultimo && q.situacao === 'em_andamento' ? 'rv-passo rv-passo--agora' : 'rv-passo rv-passo--feito';
    const hora = e.em ? new Date(e.em).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }) : '';
    return `<li class="${esc(classe)}"><span class="rv-passo-marca" aria-hidden="true">${Number(i + 1)}</span>
      <div><strong>${esc(e.etapa || 'Revvisa')}</strong><small>${esc(e.texto)}</small></div>
      <span class="rv-mini">${esc(hora)}</span></li>`;
  }).join('');

  const dados = [
    ['Link do curso', q.link_curso],
    ['Ferramenta', q.ferramenta_autoria || 'não informada'],
    ['RQ', q.rq_nome_arquivo || 'sem RQ'],
    ['Material de texto', q.nome_material || 'não enviado'],
    ['Pedido por', q.analista_email || '—'],
  ];
  if (q.fora_de_proposito) dados.push(['Falta de propósito', q.fora_de_proposito]);
  el('qa-dados').innerHTML = dados.map(([rotulo, valor]) => `
    <div class="rv-doc" style="grid-template-columns: minmax(0,1fr) minmax(0,2fr)">
      <dt class="rv-fraco">${esc(rotulo)}</dt><dd class="rv-quebra rv-pre">${esc(valor)}</dd>
    </div>`).join('');

  desenharTriagemQa(q);
}

/* O .bat e montado no servidor e baixado como arquivo. Gerar de novo anula o
   anterior — por isso o botao avisa quando ja havia um valendo. */
el('btn-qa-bat').addEventListener('click', async () => {
  if (!qaAberto) return;
  const id = qaAberto.id;
  if (qaAberto.arquivo_valido_ate) {
    const ok = await confirmar({
      titulo: 'Gerar um arquivo novo?',
      texto: 'Já existe um .bat valendo para este pedido. O novo anula o anterior: se o QA estiver rodando com o antigo, ele para de conseguir enviar.',
      ok: 'Gerar outro', acionador: el('btn-qa-bat'),
    });
    if (!ok) return;
  }
  mostrar('erro-qa', false);
  try {
    await comBotaoOcupado(el('btn-qa-bat'), 'Gerando…', async () => {
      const r = await apiJson(`/api/v1/qa/pedidos/${Number(id)}/execucao`, { method: 'POST' });
      const url = URL.createObjectURL(new Blob([r.bat], { type: 'application/octet-stream' }));
      const link = document.createElement('a');
      link.href = url;
      link.download = r.nome_bat;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      el('qa-cmd-ps').textContent = r.comandos.powershell;
      el('qa-bat-validade').textContent = 'Arquivo baixado. Vale até ' + new Date(r.expira_em).toLocaleString('pt-BR') + '.';
      mostrar('qa-bat-validade', true);
      mostrar('qa-plano-b', true);
    });
    await consultarQa(id, geracaoRota);
  } catch (erro) {
    el('erro-qa').textContent = erro.message;
    mostrar('erro-qa', true);
  }
});

el('btn-qa-copiar').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(el('qa-cmd-ps').textContent);
    el('btn-qa-copiar').textContent = 'Copiado';
    setTimeout(() => { el('btn-qa-copiar').textContent = 'Copiar o comando'; }, 1500);
  } catch (_) {
    el('btn-qa-copiar').textContent = 'Selecione e copie à mão';
  }
});

el('btn-qa-texto').addEventListener('click', () => {
  if (qaAberto && qaAberto.revisao_id) navegar('processando/' + Number(qaAberto.revisao_id));
});

el('btn-qa-cancelar').addEventListener('click', async () => {
  if (!qaAberto) return;
  const ok = await confirmar({
    titulo: 'Cancelar o QA deste curso?',
    texto: 'O .bat deixa de valer e o que o kit ainda enviar será recusado. A revisão de texto, se houver, continua.',
    ok: 'Cancelar QA', perigo: true, acionador: el('btn-qa-cancelar'),
  });
  if (!ok) return;
  try {
    await apiJson(`/api/v1/qa/pedidos/${Number(qaAberto.id)}/cancelar`, { method: 'POST' });
    await consultarQa(qaAberto.id, geracaoRota);
  } catch (erro) {
    el('erro-qa').textContent = erro.message;
    mostrar('erro-qa', true);
  }
});

/* --- Triagem (QA-3) ------------------------------------------------------
   Tres partes, em abas: achados (aceitar/recusar), pedidos do RQ
   (concordo/discordo) e o que o QA nao conseguiu checar (conferir a mao).
   Recusar, discordar e "tem problema" abrem um campo de motivo no proprio
   cartao. Nao ha polling aqui (o QA ja terminou), entao o campo aberto nao e
   apagado por um redesenho automatico. */
let qaAba = 'achados';
let qaEditando = null;   // { tipo, chave, valor } enquanto o campo de motivo esta aberto

const GRAVIDADE_QA = {
  alta: ['rv-pill rv-pill--erro', 'Alta · impede publicação'],
  media: ['rv-pill rv-pill--aviso', 'Média'],
  baixa: ['rv-pill', 'Baixa'],
};
const STATUS_RQ_QA = {
  aplicado: ['rv-pill rv-pill--ok', 'Aplicado'],
  em_parte: ['rv-pill rv-pill--aviso', 'Em parte'],
  nao_aplicado: ['rv-pill rv-pill--erro', 'Não aplicado'],
  depende_de_fora: ['rv-pill rv-pill--contorno', 'Depende de terceiros'],
};
const DECISAO_QA = {
  pendente: ['rv-pill rv-pill--contorno', 'Pendente'],
  aceito: ['rv-pill rv-pill--ok', 'Aceito'],
  recusado: ['rv-pill rv-pill--erro', 'Recusado'],
  concordo: ['rv-pill rv-pill--ok', 'Concordo'],
  discordo: ['rv-pill rv-pill--erro', 'Discordo'],
  ok: ['rv-pill rv-pill--ok', 'Está ok'],
  problema: ['rv-pill rv-pill--erro', 'Tem problema'],
};
/* Por tipo: rota, campo enviado e quais valores pedem texto. */
const TRIAGEM_QA = {
  achado: { rota: 'achados', campo: 'decisao', texto: 'motivo', comTexto: 'recusado',
            rotulo: 'Por que recusar? O QA usa isto para não apontar o mesmo neste cliente.',
            confirmar: 'Recusar' },
  rq: { rota: 'rq', campo: 'decisao', texto: 'motivo', comTexto: 'discordo',
        rotulo: 'O que o QA leu errado neste pedido?', confirmar: 'Discordar' },
  conferir: { rota: 'conferir', campo: 'situacao', texto: 'nota', comTexto: 'problema',
              rotulo: 'O que você viu?', confirmar: 'Registrar problema' },
};
const CLASSE_PARECER_QA = {
  nao_publicar: 'rv-alerta--erro', com_ressalvas: 'rv-alerta--aviso', pode_publicar: 'rv-alerta--ok',
};
const pillDe = (mapa, valor) => {
  const [classe, rotulo] = mapa[valor] || ['rv-pill', valor];
  return `<span class="${esc(classe)} rv-pill--mini">${esc(rotulo)}</span>`;
};
const contagemQa = (n, um, varios) => `${Number(n || 0)} ${Number(n || 0) === 1 ? um : varios}`;
const quemQuando = (email, em) => (email ? `<p class="rv-mini mt-1">${esc(email)} · ${esc(dataCurta(em))}</p>` : '');

function botaoTriagem(tipo, chave, valor, rotulo, classe) {
  return `<button type="button" class="rv-botao rv-botao--pequeno ${esc(classe || '')}" data-qa-tipo="${esc(tipo)}" data-qa-chave="${Number(chave)}" data-qa-valor="${esc(valor)}">${esc(rotulo)}</button>`;
}

/* Acoes do cartao: decidido -> Desfazer; pendente -> as duas opcoes. */
function acoesTriagem(tipo, chave, valorAtual, opcoes, travado) {
  if (travado) return '';
  if (valorAtual !== 'pendente') return botaoTriagem(tipo, chave, 'pendente', 'Desfazer', '');
  return opcoes.map(([valor, rotulo, classe]) => botaoTriagem(tipo, chave, valor, rotulo, classe)).join('');
}

function formMotivo(tipo, chave) {
  if (!qaEditando || qaEditando.tipo !== tipo || qaEditando.chave !== chave) return '';
  const t = TRIAGEM_QA[tipo];
  const id = `qa-motivo-${tipo}-${Number(chave)}`;
  return `
    <div class="rv-achado-form">
      <label class="rv-rotulo" for="${esc(id)}">${esc(t.rotulo)}</label>
      <textarea id="${esc(id)}" rows="2" maxlength="2000" class="rv-input" data-qa-motivo></textarea>
      <div class="rv-acoes">
        <button type="button" class="rv-botao rv-botao--pequeno rv-botao--erro" data-qa-confirmar>${esc(t.confirmar)}</button>
        <button type="button" class="rv-botao rv-botao--pequeno rv-botao--quieto" data-qa-voltar>Voltar</button>
      </div>
    </div>`;
}

function cartaoAchado(a, travado) {
  const classe = 'rv-achado rv-achado--' + (a.gravidade === 'alta' ? 'alta' : a.gravidade === 'media' ? 'media' : 'baixa')
    + (a.decisao !== 'pendente' ? ' rv-achado--decidido' : '');
  const qaEvidencia = a.print
    ? `<button type="button" class="rv-link mt-2" data-qa-print="${esc(a.print)}" data-qa-print-titulo="${esc('Achado ' + a.n + ': ' + a.titulo)}">Ver o print</button>`
    : (a.evidencia ? `<p class="rv-mini mt-1">Evidência: ${esc(a.evidencia)}</p>` : '');
  const qaPill = pillDe(GRAVIDADE_QA, a.gravidade);
  const qaDecisao = pillDe(DECISAO_QA, a.decisao);
  const qaQuem = quemQuando(a.decidido_por_email, a.decidido_em);
  const qaForm = formMotivo('achado', a.n);
  const qaAcoes = acoesTriagem('achado', a.n, a.decisao,
    [['aceito', 'Aceitar', 'rv-botao--ok'], ['recusado', 'Recusar', 'rv-botao--erro']], travado);
  return `
    <li class="${esc(classe)}" data-qa-cartao="achado-${Number(a.n)}">
      <div class="min-w-0">
        <div class="rv-item-topo">
          ${qaPill}
          <span class="rv-onde">${esc(a.local || 'Local não informado')}</span>
          <span class="rv-arquivo-nome">${esc(a.responsavel ? 'Corrige: ' + a.responsavel : '')} · #${Number(a.n)}</span>
        </div>
        <p class="rv-achado-titulo">${esc(a.titulo)}</p>
        ${a.descricao ? `<p class="rv-justificativa">${esc(a.descricao)}</p>` : ''}
        ${qaEvidencia}
        ${a.motivo ? `<p class="rv-destino-motivo mt-1">Motivo da recusa: ${esc(a.motivo)}</p>` : ''}
        ${qaQuem}
        ${qaForm}
      </div>
      <div class="rv-item-acoes">
        ${qaDecisao}
        ${qaAcoes}
      </div>
    </li>`;
}

function cartaoRq(i, travado) {
  const atencao = i.status === 'nao_aplicado' ? 'alta' : (i.status === 'em_parte' || i.diverge) ? 'media' : 'ok';
  const classe = 'rv-achado rv-achado--' + atencao + (i.decisao !== 'pendente' ? ' rv-achado--decidido' : '');
  const qaPill = pillDe(STATUS_RQ_QA, i.status);
  const qaEvidencia = i.print
    ? `<button type="button" class="rv-link mt-2" data-qa-print="${esc(i.print)}" data-qa-print-titulo="${esc('Pedido ' + i.id + ': ' + i.pedido)}">Ver o print</button>`
    : (i.evidencia ? `<p class="rv-justificativa">O QA viu: ${esc(i.evidencia)}</p>` : '');
  const qaDecisao = i.decisao !== 'pendente' ? pillDe(DECISAO_QA, i.decisao) : '';
  const qaQuem = quemQuando(i.decidido_por_email, i.decidido_em);
  const qaForm = formMotivo('rq', i.ordem);
  const qaAcoes = acoesTriagem('rq', i.ordem, i.decisao,
    [['concordo', 'Concordo', ''], ['discordo', 'Discordo', 'rv-botao--erro']], travado);
  return `
    <li class="${esc(classe)}" data-qa-cartao="rq-${Number(i.ordem)}">
      <div class="min-w-0">
        <div class="rv-item-topo">
          ${qaPill}
          ${i.diverge ? '<span class="rv-pill rv-pill--aviso rv-pill--mini">Diverge do RQ</span>' : ''}
          <span class="rv-onde">${esc(i.local || i.grupo || 'Local não informado')}</span>
          <span class="rv-arquivo-nome">${esc('Pedido ' + i.id)}${esc(i.status_rq ? ' · no RQ: ' + i.status_rq : '')}</span>
        </div>
        <p class="rv-achado-titulo">${esc(i.pedido)}</p>
        ${qaEvidencia}
        ${i.motivo ? `<p class="rv-destino-motivo mt-1">Por que discordo: ${esc(i.motivo)}</p>` : ''}
        ${qaQuem}
        ${qaForm}
      </div>
      <div class="rv-item-acoes">
        ${qaDecisao}
        ${qaAcoes}
      </div>
    </li>`;
}

function cartaoConferir(c, travado) {
  const classe = 'rv-achado rv-achado--' + (c.situacao === 'problema' ? 'alta' : c.situacao === 'ok' ? 'ok' : 'media')
    + (c.situacao !== 'pendente' ? ' rv-achado--decidido' : '');
  const qaDecisao = pillDe(DECISAO_QA, c.situacao);
  const qaQuem = quemQuando(c.por_email, c.em);
  const qaForm = formMotivo('conferir', c.indice);
  const qaAcoes = acoesTriagem('conferir', c.indice, c.situacao,
    [['ok', 'Está ok', 'rv-botao--ok'], ['problema', 'Tem problema', 'rv-botao--erro']], travado);
  return `
    <li class="${esc(classe)}" data-qa-cartao="conferir-${Number(c.indice)}">
      <div class="min-w-0">
        <p class="rv-achado-titulo">${esc(c.texto)}</p>
        ${c.nota ? `<p class="rv-destino-motivo mt-1">O que vi: ${esc(c.nota)}</p>` : ''}
        ${qaQuem}
        ${qaForm}
      </div>
      <div class="rv-item-acoes">
        ${qaDecisao}
        ${qaAcoes}
      </div>
    </li>`;
}

function desenharTriagemQa(q) {
  const comTriagem = q.situacao === 'concluido' && Array.isArray(q.achados);
  mostrar('qa-triagem', comTriagem);
  if (!comTriagem) return;
  const t = q.triagem || {};
  const travado = !!q.validado_em;

  const abas = [
    ['achados', 'Achados', t.achados_pendentes, t.achados],
    ['rq', 'Pedidos do RQ', 0, t.rq_itens],
    ['conferir', 'Conferir à mão', t.conferir_pendentes, t.conferir],
  ].filter(([, , , total]) => total > 0 || false);
  if (!abas.some(([valor]) => valor === qaAba)) qaAba = abas.length ? abas[0][0] : 'achados';
  el('qa-abas').innerHTML = abas.map(([valor, rotulo, pendentes, total]) => {
    const qaSelo = pendentes > 0
      ? `<span class="rv-contador" aria-label="${Number(pendentes)} pendentes">${Number(pendentes)}</span>`
      : `<span class="rv-contador rv-contador--ok">${Number(total)}</span>`;
    return `<button type="button" role="tab" aria-selected="${qaAba === valor ? 'true' : 'false'}" data-qa-aba="${esc(valor)}" class="rv-aba">${esc(rotulo)}${qaSelo}</button>`;
  }).join('');

  let qaItens;
  if (qaAba === 'rq') {
    const soAtencao = el('qa-filtro-rq').checked;
    const lista = (q.rq_itens || []).filter((i) => !soAtencao || i.status !== 'aplicado' || i.diverge);
    qaItens = lista.map((i) => cartaoRq(i, travado)).join('')
      || '<li class="rv-vazio">Nada pede atenção: todos os pedidos foram aplicados e batem com o RQ.</li>';
  } else if (qaAba === 'conferir') {
    qaItens = (q.conferir || []).map((c) => cartaoConferir(c, travado)).join('');
  } else {
    qaItens = (q.achados || []).map((a) => cartaoAchado(a, travado)).join('')
      || '<li class="rv-vazio">O QA não apontou nenhum achado além do RQ.</li>';
  }
  mostrar('qa-filtro-rq-caixa', qaAba === 'rq');
  el('qa-painel').innerHTML = `<ul class="rv-achados">${qaItens}</ul>`;

  el('qa-triagem-placar').textContent = [contagemQa(t.aceitos, 'aceito', 'aceitos'),
    contagemQa(t.recusados, 'recusado', 'recusados'), contagemQa(t.achados_pendentes, 'pendente', 'pendentes')].join(' · ');
  const faltas = [];
  if (t.achados_pendentes) faltas.push(contagemQa(t.achados_pendentes, 'achado', 'achados') + ' para decidir');
  if (t.conferir_pendentes) faltas.push(contagemQa(t.conferir_pendentes, 'item', 'itens') + ' para conferir à mão');
  mostrar('qa-concluir-caixa', !travado);
  mostrar('qa-reabrir-caixa', travado);
  mostrar('qa-relatorio-caixa', travado);

  // Parecer de publicacao: calculado no servidor so com as decisoes humanas.
  const parecer = travado ? q.parecer : null;
  mostrar('qa-parecer', !!parecer);
  if (parecer) {
    el('qa-parecer').className = 'rv-alerta mt-4 ' + (CLASSE_PARECER_QA[parecer.codigo] || '');
    const qaMotivos = (parecer.motivos || []).map((m) => `<li>${esc(m)}</li>`).join('');
    el('qa-parecer').innerHTML = `<strong>Parecer de publicação: ${esc(parecer.rotulo)}</strong><ul>${qaMotivos}</ul>`;
  }
  el('btn-qa-concluir').disabled = faltas.length > 0;
  el('qa-concluir-falta').textContent = travado ? '' : (faltas.length ? 'Falta: ' + faltas.join(' e ') + '.' : 'Tudo decidido.');
  mostrar('qa-validado', travado);
  if (travado) {
    const partes = [contagemQa(t.aceitos, 'aceito', 'aceitos'), contagemQa(t.recusados, 'recusado', 'recusados')];
    if (t.aceitos_altos) partes.push(contagemQa(t.aceitos_altos, 'aceito de gravidade alta (impede publicar)', 'aceitos de gravidade alta (impedem publicar)'));
    if (t.conferir_problemas) partes.push(contagemQa(t.conferir_problemas, 'problema na conferência à mão', 'problemas na conferência à mão'));
    el('qa-validado').textContent = `Validação concluída por ${q.validado_por_email || 'quem revisa'} em ${dataCurta(q.validado_em)}: ${partes.join(', ')}. Para mudar alguma decisão, reabra.`;
  }
}

async function enviarTriagemQa(tipo, chave, valor, texto) {
  if (!qaAberto) return;
  const t = TRIAGEM_QA[tipo];
  const corpo = { [t.campo]: valor };
  if (texto != null) corpo[t.texto] = texto;
  mostrar('erro-qa-triagem', false);
  const q = await apiJson(`/api/v1/qa/pedidos/${Number(qaAberto.id)}/${t.rota}/${Number(chave)}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo),
  });
  qaEditando = null;
  qaAberto = q;
  desenharQa(q);
  // O cartao foi redesenhado: o foco volta para ele, e nao para o topo.
  const cartao = document.querySelector(`[data-qa-cartao="${tipo}-${Number(chave)}"]`);
  const alvo = cartao && cartao.querySelector('button');
  if (alvo) alvo.focus();
}

function erroTriagemQa(erro) {
  el('erro-qa-triagem').textContent = erro.message;
  mostrar('erro-qa-triagem', true);
}

el('qa-triagem').addEventListener('click', async (ev) => {
  const aba = ev.target.closest('[data-qa-aba]');
  if (aba) {
    qaAba = aba.dataset.qaAba;
    qaEditando = null;
    if (qaAberto) desenharTriagemQa(qaAberto);
    const nova = document.querySelector(`#qa-abas [data-qa-aba="${qaAba}"]`);
    if (nova) nova.focus();
    return;
  }
  const print = ev.target.closest('[data-qa-print]');
  if (print) { verPrintQa(print.dataset.qaPrint, print.dataset.qaPrintTitulo); return; }

  if (ev.target.closest('[data-qa-voltar]')) {
    const { tipo, chave } = qaEditando || {};
    qaEditando = null;
    if (qaAberto) desenharTriagemQa(qaAberto);
    const botao = document.querySelector(`[data-qa-cartao="${tipo}-${Number(chave)}"] button`);
    if (botao) botao.focus();
    return;
  }
  const confirmarBotao = ev.target.closest('[data-qa-confirmar]');
  if (confirmarBotao && qaEditando) {
    const campo = confirmarBotao.closest('.rv-achado-form').querySelector('[data-qa-motivo]');
    const { tipo, chave, valor } = qaEditando;
    try {
      await comBotaoOcupado(confirmarBotao, 'Salvando…', () => enviarTriagemQa(tipo, chave, valor, campo.value));
    } catch (erro) { erroTriagemQa(erro); }
    return;
  }

  const botao = ev.target.closest('[data-qa-tipo]');
  if (!botao) return;
  const tipo = botao.dataset.qaTipo;
  const chave = Number(botao.dataset.qaChave);
  const valor = botao.dataset.qaValor;
  if (TRIAGEM_QA[tipo] && TRIAGEM_QA[tipo].comTexto === valor) {
    qaEditando = { tipo, chave, valor };
    desenharTriagemQa(qaAberto);
    const campo = document.querySelector('#qa-painel [data-qa-motivo]');
    if (campo) campo.focus();
    return;
  }
  try {
    await comBotaoOcupado(botao, 'Salvando…', () => enviarTriagemQa(tipo, chave, valor, null));
  } catch (erro) { erroTriagemQa(erro); }
});

el('qa-filtro-rq').addEventListener('change', () => { if (qaAberto) desenharTriagemQa(qaAberto); });

el('btn-qa-concluir').addEventListener('click', async () => {
  if (!qaAberto) return;
  const t = qaAberto.triagem || {};
  const ok = await confirmar({
    titulo: 'Concluir a validação?',
    texto: `${contagemQa(t.aceitos, 'aceito', 'aceitos')} e ${contagemQa(t.recusados, 'recusado', 'recusados')}. As decisões ficam travadas; dá para reabrir depois, e fica registrado.`,
    ok: 'Concluir', acionador: el('btn-qa-concluir'),
  });
  if (!ok) return;
  mostrar('erro-qa-triagem', false);
  try {
    const q = await apiJson(`/api/v1/qa/pedidos/${Number(qaAberto.id)}/validacao/concluir`, { method: 'POST' });
    qaAberto = q;
    desenharQa(q);
    el('btn-qa-reabrir').focus();
  } catch (erro) { erroTriagemQa(erro); }
});

el('btn-qa-reabrir').addEventListener('click', async () => {
  if (!qaAberto) return;
  const ok = await confirmar({
    titulo: 'Reabrir a validação?',
    texto: 'As decisões voltam a poder ser mudadas. A reabertura fica no histórico do pedido.',
    ok: 'Reabrir', acionador: el('btn-qa-reabrir'),
  });
  if (!ok) return;
  mostrar('erro-qa-triagem', false);
  try {
    const q = await apiJson(`/api/v1/qa/pedidos/${Number(qaAberto.id)}/validacao/reabrir`, { method: 'POST' });
    qaAberto = q;
    desenharQa(q);
    el('btn-qa-concluir').focus();
  } catch (erro) { erroTriagemQa(erro); }
});

el('btn-qa-relatorio').addEventListener('click', async () => {
  if (!qaAberto) return;
  mostrar('erro-qa-triagem', false);
  try {
    await comBotaoOcupado(el('btn-qa-relatorio'), 'Gerando…', () =>
      baixarArquivo(`/api/v1/qa/pedidos/${Number(qaAberto.id)}/relatorio`, `relatorio-qa-${Number(qaAberto.id)}.html`));
  } catch (erro) { erroTriagemQa(erro); }
});

/* Print de evidencia: fetch autenticado -> blob (a tag <img> nao manda o
   token). 410 = a regra de expiracao ja apagou; o achado continua valendo. */
let urlPrintQa = null;
async function verPrintQa(nome, titulo) {
  if (!qaAberto || !nome) return;
  el('modal-print-qa-titulo').textContent = titulo || 'Print de evidência';
  mostrar('modal-print-qa-erro', false);
  el('modal-print-qa-img').removeAttribute('src');
  mostrar('modal-print-qa-img', false);
  abrirModal('modal-print-qa', {
    acionador: `#qa-painel [data-qa-print="${CSS.escape(nome)}"]`,
    focoInicial: 'modal-print-qa-fechar',
    aoFechar: () => { if (urlPrintQa) { URL.revokeObjectURL(urlPrintQa); urlPrintQa = null; } },
  });
  try {
    const resposta = await api(`/api/v1/qa/pedidos/${Number(qaAberto.id)}/prints/${encodeURIComponent(nome)}`);
    const blob = await resposta.blob();
    if (el('modal-print-qa').hidden) return;
    urlPrintQa = URL.createObjectURL(blob);
    el('modal-print-qa-img').src = urlPrintQa;
    mostrar('modal-print-qa-img', true);
  } catch (erro) {
    el('modal-print-qa-erro').textContent = erro.status === 410
      ? 'Este print já foi apagado pela regra de expiração dos arquivos. O achado e a decisão continuam valendo.'
      : 'Não foi possível abrir o print: ' + erro.message;
    mostrar('modal-print-qa-erro', true);
  }
}
el('modal-print-qa-fechar').setAttribute('data-fecha-modal', '');
el('modal-print-qa-fechar').addEventListener('click', () => fecharModal('modal-print-qa'));

document.querySelectorAll('[data-aparencia]').forEach(montarPainelAparencia);
aplicarTema(lerTema(), false);
atualizarAvisoEscopo();

/* Se ja havia token salvo, entra direto — UMA montagem, compartilhada com o
   login (duas inicializacoes divergem em silencio). */
(async function inicio() {
  if (!pegarToken()) return;
  try {
    await apiJson('/api/v1/meus-projetos');   // chamada leve so para validar o token
  } catch (_) {
    limparToken();
    return;
  }
  await iniciarApp();
})();
