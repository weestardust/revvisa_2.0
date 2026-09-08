/* app/static/app.js
   ==================

   O JavaScript da tela. Vivia num bloco <script> inline dentro do
   index.html e saiu para arquivo proprio em 2026-08-04 (SEG-7), para que a
   CSP possa usar `script-src 'self'` em vez de `'unsafe-inline'`.

   Por que isso importa: `'unsafe-inline'` autoriza `<img onerror=...>`, que
   e exatamente a forma do payload do achado A.1. Enquanto ele estava na
   politica, a CSP continha o que o XSS faria DEPOIS (exfiltrar token,
   carregar script externo) e nao impedia a execucao. Com o JS aqui fora,
   impede.

   Efeito colateral bem-vindo: o gerador de CSS e os dois lints de tela
   passaram a varrer JavaScript de verdade em vez de JavaScript embutido em
   HTML — foi essa ambiguidade que fez o lint de XSS varrer so 68% do codigo
   em 2026-08-02, e uma crase dentro de comentario HTML derrubar o login
   inteiro em 2026-08-01.
*/
"use strict";

/* =========================================================================
   Estado da aplicacao
   ========================================================================= */
const API = '';                       // mesma origem: o FastAPI serve esta pagina
const CHAVE_TOKEN = 'scorm_token';    // nome da entrada no localStorage
const CHAVE_EMAIL = 'scorm_email';    // so para rotular o cabecalho na volta
let arquivoEscolhido = null;
let revisaoAtual = null;
let timerPolling = null;
let apontamentosCache = [];

const el = (id) => document.getElementById(id);
const mostrar = (id, visivel = true) => { el(id).hidden = !visivel; };

/* Guardar o token no localStorage e adequado para desenvolvimento e demo.
   Nota de seguranca: localStorage e acessivel por JavaScript, logo vulneravel
   a XSS. Em producao o padrao mais seguro e cookie httpOnly + SameSite. */
const pegarToken = () => localStorage.getItem(CHAVE_TOKEN);
const salvarToken = (t) => localStorage.setItem(CHAVE_TOKEN, t);
const limparToken = () => {
  localStorage.removeItem(CHAVE_TOKEN);
  localStorage.removeItem(CHAVE_EMAIL);
};

/* O e-mail fica ao lado do token porque a volta por token salvo nao passa
   pelo formulario de login, e `el('email').value` esta vazio ali. Nao e
   segredo novo no localStorage: o token, que ja estava la, autentica; o
   e-mail so rotula o cabecalho. Sai junto com o token no `sair()`. */
const pegarEmail = () => localStorage.getItem(CHAVE_EMAIL) || '';
const salvarEmail = (e) => localStorage.setItem(CHAVE_EMAIL, e);

/* =========================================================================
   Renovacao automatica da sessao

   Motivo concreto: a sessao expirava no meio do trabalho e a acao seguinte
   quebrava com 401 — inclusive o download de um relatorio ja processado e
   pago, que e o pior momento possivel para isso acontecer.

   Estrategia: antes de cada requisicao, se o token estiver na segunda metade
   da validade, pedimos um novo. A troca e invisivel para quem usa a tela.
   O servidor impoe um teto absoluto (SESSAO_MAXIMA_HORAS) contado do login,
   entao isto prorroga a sessao, nao a torna eterna.
   ========================================================================= */
let renovacaoEmCurso = null;   // deduplica chamadas concorrentes

/* Le o `exp` do JWT sem validar assinatura — aqui so decidimos QUANDO renovar;
   a validacao de verdade e sempre do servidor. */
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

  /* Uma renovacao por vez. Sem esta trava, o polling de status (que dispara a
     cada poucos segundos) abriria varias renovacoes em paralelo e as respostas
     fora de ordem poderiam gravar um token mais velho por cima de um novo. */
  if (renovacaoEmCurso) return renovacaoEmCurso;

  renovacaoEmCurso = (async () => {
    try {
      const r = await fetch(API + '/api/v1/auth/renovar', {
        method: 'POST',
        headers: { 'Authorization': 'Bearer ' + token }
      });
      if (r.ok) salvarToken((await r.json()).access_token);
      /* Recusa (teto da sessao atingido) nao derruba a tela aqui: o token atual
         ainda vale por algum tempo. Quando ele expirar, o 401 do fluxo normal
         leva ao login com a mensagem correta. */
    } catch (_) {
      /* Rede oscilou: segue com o token atual e tenta na proxima requisicao. */
    } finally {
      renovacaoEmCurso = null;
    }
  })();
  return renovacaoEmCurso;
}

/* =========================================================================
   Cliente HTTP
   ========================================================================= */
async function api(caminho, opcoes = {}) {
  await renovarSePreciso();

  const cabecalhos = Object.assign({}, opcoes.headers || {});
  const token = pegarToken();
  if (token) cabecalhos['Authorization'] = 'Bearer ' + token;

  const resposta = await fetch(API + caminho, Object.assign({}, opcoes, { headers: cabecalhos }));

  // 401 significa token ausente/expirado: volta ao login em vez de falhar em silencio.
  if (resposta.status === 401) { sair(true); throw new Error('Sessão expirada. Entre novamente.'); }

  if (!resposta.ok) {
    let detalhe = 'Erro ' + resposta.status;
    try {
      const j = await resposta.json();
      /* `detail` nem sempre é texto: num 422 o FastAPI devolve uma LISTA de
         objetos (um por campo inválido), e jogá-la em `new Error()` produzia
         a mensagem inútil "[object Object]" na tela — foi o que apareceu no
         primeiro teste de upload por URL. Aqui a lista vira frase legível. */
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
    throw new Error(detalhe);
  }
  return resposta;
}

const apiJson = (caminho, opcoes) => api(caminho, opcoes).then((r) => r.json());

/* =========================================================================
   TELA 1 · Login
   ========================================================================= */
el('form-login').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  mostrar('erro-login', false);
  el('btn-login').disabled = true;
  el('btn-login').textContent = 'Entrando…';

  try {
    // O endpoint segue o padrao OAuth2: formulario com "username" e "password".
    const corpo = new URLSearchParams({ username: el('email').value.trim(), password: el('senha').value });
    const resposta = await fetch(API + '/api/v1/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: corpo
    });
    if (!resposta.ok) throw new Error('E-mail ou senha incorretos.');

    const dados = await resposta.json();
    salvarToken(dados.access_token);
    salvarEmail(el('email').value.trim());
    el('senha').value = '';
    await iniciarApp();
  } catch (erro) {
    el('erro-login').textContent = erro.message;
    mostrar('erro-login', true);
  } finally {
    el('btn-login').disabled = false;
    el('btn-login').textContent = 'Entrar';
  }
});

function sair(porExpiracao = false) {
  limparToken();
  pararPolling();
  mostrar('app', false);
  mostrar('tela-login', true);
  if (porExpiracao) {
    el('erro-login').textContent = 'Sua sessão expirou. Entre novamente.';
    mostrar('erro-login', true);
  }
}
el('btn-sair').addEventListener('click', () => sair(false));

/* =========================================================================
   TELA 2 · Projetos e upload
   ========================================================================= */
async function iniciarApp() {
  mostrar('tela-login', false);
  mostrar('app', true);
  /* Primeiro nome, nao o e-mail (pedido do responsavel, 2026-09-08). O
     usuario nao tem campo `nome`; o e-mail da casa e `nome.sobrenome@`, entao
     o que vem antes do primeiro ponto e o nome. O e-mail inteiro fica no
     `title`, para quem precisar saber com qual conta esta logado. */
  const email = pegarEmail() || '';
  const primeiro = email.split('@')[0].split('.')[0];
  el('rotulo-usuario').textContent = primeiro
    ? primeiro.charAt(0).toUpperCase() + primeiro.slice(1)
    : email;
  el('rotulo-usuario').title = email;
  irPara('tela-upload');
  montarAbasEntrada();      // antes dos projetos: define o `accept` do campo
  await carregarCapacidades();  // o que o servidor faz — antes de oferecer
  await carregarProjetos();
  carregarPainelCustos();   // sem await: painel do admin nao atrasa o upload
  carregarCadastro();
  carregarHistorico();      // idem: a lista e atalho, o upload e a tela
}

/* =========================================================================
   Cadastro administrativo (P1.6 fatia 1) — clientes e projetos
   ========================================================================= */
let clienteSelecionado = null;

/* Quem decide se a pessoa É admin é UMA chamada, e não as dez (M1, 01/09/2026).

   Até esta data as dez cargas ficavam num `try` só, e qualquer uma que
   rejeitasse — 500 num endpoint, oscilação de rede, erro de DOM numa função
   nova — fazia o `catch` retornar cedo: `temAcessoCadastro` ficava false e o
   menu inteiro sumia para um AdminGlobal legítimo, sem mensagem nenhuma. O
   comentário dizia "para quem não é Admin, o 403 É a resposta certa" — e o
   código não distinguia 403 de falha.

   Agora são duas perguntas separadas: `/admin/clientes` responde "você é
   admin?" (403 ⇒ não é, e a seção some, que é o certo); as demais respondem
   "o que mostrar", e uma que falhe degrada o próprio bloco em vez de a seção. */
async function carregarCadastro() {
  try {
    await desenharClientes();
  } catch (erro) {
    /* 403 é a resposta esperada para quem não é Admin. Qualquer outra coisa é
       falha nossa, e some do mesmo jeito — mas some deixando rastro no
       console, que é o que faltava para diagnosticar. */
    if (!/\b403\b/.test(String(erro && erro.message))) {
      console.error('Cadastro indisponível (não é 403):', erro);
    }
    return;
  }

  /* `allSettled` e não `all`: uma carga que falha não pode levar as outras
     nove. O que ela leva é o próprio bloco, e o erro vai para o console em
     vez de virar uma seção que desaparece. */
  // As abas primeiro: se uma carga abaixo falhar, a navegacao entre secoes
  // continua existindo — e o bloco que falhou fica visivel na aba dele.
  montarAbasCadastro();

  const cargas = [
    ['papéis', carregarPapeis], ['usuários', desenharUsuarios],
    ['alvo do cadastro', carregarSeletorAlvo], ['tipos de regra', carregarTiposRegra],
    ['regras', desenharRegras], ['critérios', desenharCriterios],
    ['guias', desenharGuias], ['paletas', desenharPaletas],
    ['configuração de IA', desenharConfigIA],
  ];
  const resultados = await Promise.allSettled(cargas.map(([, fn]) => fn()));
  resultados.forEach((r, i) => {
    if (r.status === 'rejected') {
      console.error(`Cadastro: o bloco "${cargas[i][0]}" não carregou.`, r.reason);
    }
  });
  // O menu só existe para quem tem acesso ao Cadastro; para os demais, a
  // tela continua sendo só a de revisão, sem item que leva a um 403.
  temAcessoCadastro = true;
  mostrar('menu-principal', true);
  mostrarSecao('revisao');   // entra pela revisão, que é o trabalho diário
}

/* A lista de papéis vem do servidor, não escrita aqui: um papel novo aparece
   no formulário assim que existir no modelo, sem editar a tela. */
async function carregarPapeis() {
  const papeis = await apiAdmin('/api/v1/admin/papeis');
  el('novo-papel').innerHTML = papeis.map(
    (p) => `<option value="${esc(p)}">${esc(p)}</option>`
  ).join('');
}

function erroAdmin(mensagem) {
  el('admin-erro').textContent = mensagem;
  mostrar('admin-erro', !!mensagem);
  /* A faixa fica no topo da seção, e as listas de guia e de regra ficam bem
     abaixo dela: quem clicou lá embaixo não via a mensagem aparecer e concluía
     que o clique não fez nada. Rolar até ela é o que transforma "não aconteceu
     nada" em "aconteceu isto". */
  if (mensagem) el('admin-erro').scrollIntoView({ block: 'nearest' });
}

/* O corpo da resposta de erro do FastAPI vem em `detail`; sem isto, uma recusa
   de negócio ("já existe cliente com esse nome") viraria "HTTP 409" na tela. */
async function apiAdmin(caminho, opcoes) {
  const r = await api(caminho, opcoes);
  if (!r.ok) {
    let detalhe = `Erro ${r.status}`;
    try {
      const corpo = await r.json();
      if (typeof corpo.detail === 'string') detalhe = corpo.detail;
      else if (Array.isArray(corpo.detail)) detalhe = corpo.detail[0]?.msg || detalhe;
    } catch (_) { /* resposta sem JSON: fica o texto genérico */ }
    const erro = new Error(detalhe);
    erro.status = r.status;
    throw erro;
  }
  return r.status === 204 ? null : r.json();
}

function linhaCadastro(item, rotuloExtra, aoRenomear, aoAlternar, aoSelecionar) {
  const li = document.createElement('li');
  li.className = 'flex flex-wrap items-center justify-between gap-2 rounded-lg px-2 py-1 hover:bg-slate-50';

  const nome = document.createElement(aoSelecionar ? 'button' : 'span');
  nome.textContent = item.nome;
  nome.className = item.is_active
    ? 'text-left flex-1 text-slate-900'
    : 'text-left flex-1 text-slate-500 line-through';
  if (aoSelecionar) nome.addEventListener('click', () => aoSelecionar(item));

  const extra = document.createElement('span');
  extra.className = 'text-xs text-slate-500';
  extra.textContent = rotuloExtra;

  const acoes = document.createElement('span');
  acoes.className = 'flex gap-2 shrink-0';
  const btnNome = document.createElement('button');
  btnNome.className = 'text-xs text-marca-700 hover:underline';
  btnNome.textContent = 'renomear';
  btnNome.addEventListener('click', () => aoRenomear(item));
  const btnEstado = document.createElement('button');
  btnEstado.className = 'text-xs text-marca-700 hover:underline';
  btnEstado.textContent = item.is_active ? 'desativar' : 'reativar';
  btnEstado.addEventListener('click', () => aoAlternar(item));
  acoes.append(btnNome, btnEstado);

  li.append(nome, extra, acoes);
  return li;
}

async function desenharClientes() {
  const clientes = await apiAdmin('/api/v1/admin/clientes');
  const lista = el('lista-clientes');
  lista.innerHTML = '';
  if (!clientes.length) {
    lista.innerHTML = '<li class="text-slate-500">Nenhum cliente cadastrado ainda.</li>';
  }
  clientes.forEach((c) => {
    lista.appendChild(linhaCadastro(
      c,
      `${c.projetos_ativos}/${c.projetos} projeto(s)`,
      renomearCliente,
      alternarCliente,
      selecionarCliente,
    ));
  });
  if (clienteSelecionado) {
    const atual = clientes.find((c) => c.id === clienteSelecionado.id);
    if (atual) await selecionarCliente(atual);
  }
}

async function selecionarCliente(cliente) {
  clienteSelecionado = cliente;
  el('admin-cliente-atual').textContent = `· ${cliente.nome}`;
  // A barra de alvo e a lista de Clientes são dois caminhos para a mesma
  // escolha. Clicar na lista tem de mover a barra também, senão a tela passa a
  // mostrar um cliente e cadastrar em outro.
  if (el('alvo-cliente').value !== String(cliente.id)) {
    el('alvo-cliente').value = String(cliente.id);
  }
  const projetos = await apiAdmin('/api/v1/admin/projetos?cliente_id=' + cliente.id);
  const lista = el('lista-projetos');
  lista.innerHTML = '';
  if (!projetos.length) {
    lista.innerHTML = '<li class="text-slate-500">Nenhum projeto neste cliente.</li>';
  }
  projetos.forEach((p) => {
    lista.appendChild(linhaCadastro(
      p, `${p.revisoes} revisão(ões)`, renomearProjeto, alternarProjeto, null,
    ));
  });
  await carregarSeletorRegras();
}

/* `botao` é opcional e existe por um motivo concreto: sem nenhum sinal na tela
   o usuário clica, não vê nada mudar e conclui que o botão está quebrado — foi
   o relato dos dois primeiros testes (envio de guia e extração de regras).
   Desabilitar e trocar o texto dá o retorno que faltava e, de quebra, impede o
   clique duplo que criaria dois registros.

   `emAndamento` permite um rótulo próprio: "Enviando…" é certo para um upload
   e errado para a extração, que pode levar dezenas de segundos lendo o PDF —
   ali o usuário precisa ler "Lendo o guia…" para saber que a espera é normal. */
async function acaoAdmin(fn, botao, emAndamento) {
  erroAdmin('');
  const rotulo = botao ? botao.textContent : null;
  if (botao) { botao.disabled = true; botao.textContent = emAndamento || 'Enviando…'; }
  try {
    await fn();
    await desenharClientes();
  } catch (erro) {
    erroAdmin(erro.message || 'Não foi possível concluir a operação.');
  } finally {
    if (botao) { botao.disabled = false; botao.textContent = rotulo; }
  }
}

el('form-cliente').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const nome = el('novo-cliente').value.trim();
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/clientes', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ nome })
    });
    el('novo-cliente').value = '';
  });
});

el('form-projeto').addEventListener('submit', (ev) => {
  ev.preventDefault();
  if (!clienteSelecionado) {
    erroAdmin('Selecione um cliente na lista ao lado antes de criar o projeto.');
    return;
  }
  const nome = el('novo-projeto').value.trim();
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/projetos', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cliente_id: clienteSelecionado.id, nome })
    });
    el('novo-projeto').value = '';
  });
});

function renomear(caminho, item) {
  const novo = window.prompt('Novo nome:', item.nome);
  if (novo === null || novo.trim() === item.nome) return;
  acaoAdmin(() => apiAdmin(caminho, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ nome: novo.trim() })
  }));
}

/* Desativar cliente tira os projetos dele de circulação — o aviso diz isso
   antes, porque a consequência não é óbvia por quem só vê a lista. */
function alternar(caminho, item, avisoAoDesativar) {
  if (item.is_active && !window.confirm(avisoAoDesativar)) return;
  acaoAdmin(() => apiAdmin(caminho, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ is_active: !item.is_active })
  }));
}

const renomearCliente = (c) => renomear('/api/v1/admin/clientes/' + c.id, c);
const renomearProjeto = (p) => renomear('/api/v1/admin/projetos/' + p.id, p);
const alternarCliente = (c) => alternar(
  '/api/v1/admin/clientes/' + c.id, c,
  `Desativar "${c.nome}"? Os projetos dele deixam de aceitar novos envios. ` +
  'O histórico e os relatórios continuam disponíveis.'
);
const alternarProjeto = (p) => alternar(
  '/api/v1/admin/projetos/' + p.id, p,
  `Desativar "${p.nome}"? Ele deixa de aceitar novos envios. ` +
  'O histórico e os relatórios continuam disponíveis.'
);

/* ---------- Usuários, papéis e vínculos (fatia 2) ---------- */
let usuarioSelecionado = null;

async function desenharUsuarios() {
  const usuarios = await apiAdmin('/api/v1/admin/usuarios');
  const lista = el('lista-usuarios');
  lista.innerHTML = '';
  /* Os papeis vem de `carregarPapeis`, que roda em PARALELO com esta funcao
     (allSettled, M1). Quando esta ganhava a corrida, o <select> de papel de
     cada linha nascia sem opcao nenhuma — so a seta, "que nao funciona", no
     print do responsavel em 2026-09-08. Aqui a dependencia fica explicita. */
  if (!el('novo-papel').options.length) await carregarPapeis();
  const papeis = [...el('novo-papel').options].map((o) => o.value);

  usuarios.forEach((u) => {
    const li = document.createElement('li');
    /* `flex-wrap` aqui e `min-w-0` no nome: o A11Y-1 (o painel de Cadastro
       rolando de lado a 320 px) e pre-existente, e o botao novo do EST-1 o
       piorou de 609 para 697 px. As duas classes sao necessarias JUNTAS —
       item de flex nasce com `min-width:auto` e recusa encolher abaixo do
       conteudo, entao sem `min-w-0` o navegador nem chega a tentar quebrar.
       E a licao de 2026-08-05, onde `break-words` sozinho nao resolveu. Isto
       NAO fecha o A11Y-1: os formularios antigos continuam transbordando. */
    li.className = 'flex flex-wrap items-center justify-between gap-2 rounded-lg px-2 py-1 hover:bg-slate-50';

    const nome = document.createElement('button');
    nome.textContent = u.email;
    /* `w-full`, e nao `flex-1` (2026-09-06): com `flex-1 min-w-0` o e-mail
       disputava a linha com o <select> de papel e tres acoes, e o navegador
       preferia ENCOLHE-LO a quebrar a linha — o resultado era o e-mail
       partido letra a letra numa coluna de 40 px (visto no servidor, primeiro
       uso real do Admin). Ocupando a linha inteira, o e-mail fica legivel e
       as acoes caem para a linha de baixo pelo `flex-wrap` do <li>. Continua
       sem transbordar em 320 px, que e o que o A11Y-1 exige. */
    nome.className = u.is_active
      ? 'text-left w-full min-w-0 break-words text-slate-900'
      : 'text-left w-full min-w-0 break-words text-slate-500 line-through';
    nome.addEventListener('click', () => selecionarUsuario(u));

    /* O papel é um <select> e não um botão: trocar papel não é uma ação
       binária, e um menu deixa as opções visíveis sem exigir memória. */
    const papel = document.createElement('select');
    papel.className = 'rounded-lg border border-traco px-1 py-0.5 text-xs bg-white';
    papel.setAttribute('aria-label', `Papel de ${u.email}`);
    papel.innerHTML = papeis.map(
      (p) => `<option value="${esc(p)}"${p === u.role ? ' selected' : ''}>${esc(p)}</option>`
    ).join('');
    papel.addEventListener('change', () => acaoAdmin(async () => {
      await apiAdmin('/api/v1/admin/usuarios/' + u.id, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role: papel.value })
      });
      await desenharUsuarios();
    }));

    const acoes = document.createElement('span');
    /* `shrink-0` saiu junto com o A11Y-1: com tres botoes (senha,
       derrubar sessoes, desativar) a barra nao cabia em 320 px, e
       `shrink-0` proibia o navegador de tentar. `flex-wrap` sozinho nao
       resolve — ele quebra ENTRE os filhos, e o que faltava era deixar a
       propria barra encolher. */
    acoes.className = 'flex flex-wrap gap-2 min-w-0';
    const btnSenha = document.createElement('button');
    btnSenha.className = 'text-xs text-marca-700 hover:underline';
    btnSenha.textContent = 'senha';
    btnSenha.addEventListener('click', () => {
      const nova = window.prompt(`Nova senha para ${u.email} (mín. 8 caracteres):`);
      if (!nova) return;
      acaoAdmin(async () => {
        await apiAdmin('/api/v1/admin/usuarios/' + u.id, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ senha: nova })
        });
        await desenharUsuarios();
      });
    });
    const btnEstado = document.createElement('button');
    btnEstado.className = 'text-xs text-marca-700 hover:underline';
    btnEstado.textContent = u.is_active ? 'desativar' : 'reativar';
    btnEstado.addEventListener('click', () => acaoAdmin(async () => {
      await apiAdmin('/api/v1/admin/usuarios/' + u.id, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_active: !u.is_active })
      });
      await desenharUsuarios();
    }));
    /* EST-1 (2026-09-01): a alavanca proporcional. Desativar a conta derruba
       o atacante E a pessoa, e ela fica sem trabalhar ate alguem reativar —
       custo alto demais para uma suspeita, e o resultado previsivel e
       ninguem agir. Aqui as sessoes caem, a conta continua ativa, a pessoa
       entra de novo. O botao existe porque endpoint sem chamador nao aparece
       em asercao de API nenhuma: o `GET /revisoes` ficou dois meses assim. */
    const btnSessoes = document.createElement('button');
    btnSessoes.className = 'text-xs text-marca-700 hover:underline';
    btnSessoes.textContent = 'derrubar sessões';
    btnSessoes.addEventListener('click', () => {
      /* Pelo e-mail e nao pelo id: o front nao guarda o proprio id, e
         `pegarEmail()` e o que o cabecalho ja usa para se rotular. */
      const meu = pegarEmail() && pegarEmail() === u.email;
      const aviso = meu
        ? '\n\nESTA É A SUA CONTA: você também será desconectado e '
          + 'precisará entrar de novo.'
        : '';
      if (!window.confirm(
        `Derrubar todas as sessões abertas de ${u.email}?\n\n`
        + 'A conta continua ativa. Quem estiver usando um token dessa conta '
        + 'perde o acesso na próxima requisição e precisa fazer login.'
        + aviso)) return;
      acaoAdmin(async () => {
        await apiAdmin('/api/v1/admin/usuarios/' + u.id + '/revogar-sessoes',
                       { method: 'POST' });
        await desenharUsuarios();
      });
    });
    acoes.append(btnSenha, btnSessoes, btnEstado);

    const contagem = document.createElement('span');
    contagem.className = 'text-xs text-slate-500';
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
  if (!vinculos.length) {
    lista.innerHTML = '<li class="text-slate-500">Nenhum projeto vinculado.</li>';
  }
  vinculos.forEach((v) => {
    const li = document.createElement('li');
    li.className = 'flex flex-wrap items-center justify-between gap-2 rounded-lg px-2 py-1 hover:bg-slate-50';
    const nome = document.createElement('span');
    /* Projeto ou cliente inativo aparece riscado: o vínculo continua existindo,
       mas não dá acesso a nada — mostrar como se estivesse valendo enganaria. */
    const vigente = v.projeto_ativo && v.cliente_ativo;
    nome.className = vigente ? 'flex-1 text-slate-900' : 'flex-1 text-slate-500 line-through';
    nome.textContent = `${v.cliente_nome} · ${v.projeto_nome}`;
    const btn = document.createElement('button');
    btn.className = 'text-xs text-marca-700 hover:underline shrink-0';
    btn.textContent = 'remover';
    btn.addEventListener('click', () => acaoAdmin(async () => {
      await apiAdmin(`/api/v1/admin/usuarios/${usuario.id}/projetos/${v.projeto_id}`,
                     { method: 'DELETE' });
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
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: el('novo-email').value.trim(),
        senha: el('nova-senha').value,
        role: el('novo-papel').value
      })
    });
    el('novo-email').value = '';
    el('nova-senha').value = '';
    await desenharUsuarios();
  });
});

el('form-vinculo').addEventListener('submit', (ev) => {
  ev.preventDefault();
  if (!usuarioSelecionado) {
    erroAdmin('Selecione um usuário na lista ao lado antes de vincular.');
    return;
  }
  const projetoId = el('vinculo-projeto').value;
  if (!projetoId) return;
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/usuarios/' + usuarioSelecionado.id + '/projetos', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ projeto_id: Number(projetoId) })
    });
    await desenharUsuarios();
  });
});

/* ---------- Regras de estilo (fatia 3) ---------- */
const CORES_NIVEL = {
  casa: 'bg-purple-100 text-purple-700',
  cliente: 'bg-marca-100 text-marca-700',
  projeto: 'bg-emerald-100 text-emerald-700',
  revisao: 'bg-slate-100 text-slate-700'
};

/* ---------- Alvo do cadastro (2026-08-02) ----------
   Os dois seletores respondem "para quem vale o que eu cadastrar aqui". Antes
   o cliente vinha de ter clicado na lista de Clientes, o que não estava escrito
   em lugar nenhum: o formulário só reclamava DEPOIS do envio, e a pergunta
   "como escolho o cliente da regra?" não tinha resposta na tela.

   O seletor de projeto acumula dois papéis de propósito — é o alvo do cadastro
   E é o "veja o catálogo como ele chega neste projeto". São a mesma pergunta
   ("em que contexto estou trabalhando?"), e separá-los criaria o caso absurdo
   de cadastrar no projeto A enquanto se lê a precedência do projeto B. */
async function carregarSeletorAlvo() {
  const clientes = await apiAdmin('/api/v1/admin/clientes');
  el('alvo-cliente').innerHTML =
    '<option value="">nenhum cliente (só padrão da casa)</option>' +
    clientes.map((c) => `<option value="${Number(c.id)}"${
      clienteSelecionado && clienteSelecionado.id === c.id ? ' selected' : ''
    }>${esc(c.nome)}${c.is_active ? '' : ' (inativo)'}</option>`).join('');
  await carregarSeletorRegras();
}

/* Os projetos listados são só os do cliente escolhido. Listar todos deixaria
   escolher um projeto de OUTRO cliente com o cliente atual selecionado — um
   alvo contraditório que o servidor aceitaria sem reclamar. */
async function carregarSeletorRegras() {
  const projetos = clienteSelecionado
    ? await apiAdmin('/api/v1/admin/projetos?cliente_id=' + clienteSelecionado.id)
    : [];
  const anterior = el('regras-projeto').value;
  el('regras-projeto').innerHTML =
    '<option value="">todos os projetos do cliente</option>' +
    projetos.map((p) => `<option value="${Number(p.id)}">${esc(p.nome)}</option>`).join('');
  // Manter a escolha quando ela continua existindo: redesenhar a lista a cada
  // cadastro não pode jogar o revisor de volta para "todos os projetos".
  if (anterior && projetos.some((p) => String(p.id) === anterior)) {
    el('regras-projeto').value = anterior;
  }
  el('regras-projeto').disabled = !clienteSelecionado;
  atualizarResumoAlvo();
}

/* A frase existe porque os três níveis do formulário ("padrão da casa", "só o
   cliente acima", "só o projeto acima") são relativos: sem dizer QUAL cliente e
   QUAL projeto estão acima, o rótulo não informa nada. */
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
    el('lista-projetos').innerHTML =
      '<li class="text-slate-500">Escolha um cliente para ver os projetos.</li>';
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

async function carregarTiposRegra() {
  /* Os tipos vêm do enum do servidor pela própria lista de regras? Não: se não
     houver regra nenhuma, a lista viria vazia e o formulário ficaria sem opção.
     Ficam escritos aqui, espelhando `TipoRegra` — e o servidor recusa qualquer
     valor fora do enum, então uma divergência falha alto em vez de gravar lixo. */
  const tipos = ['Termo Proibido', 'Termo Preferencial', 'Termo Obrigatorio',
                 'Padrao de Escrita', 'Padrao de Interface'];
  el('regra-tipo').innerHTML = tipos.map(
    (t) => `<option value="${esc(t)}">${esc(t)}</option>`).join('');
}

async function desenharRegras() {
  const projetoId = el('regras-projeto').value;
  const caminho = projetoId
    ? '/api/v1/admin/regras?projeto_id=' + projetoId
    : '/api/v1/admin/regras';
  const regras = await apiAdmin(caminho);

  const lista = el('lista-regras');
  lista.innerHTML = '';
  if (!regras.length) {
    lista.innerHTML = '<li class="text-slate-500">Nenhuma regra cadastrada ainda.</li>';
    return;
  }

  regras.forEach((r) => {
    const li = document.createElement('li');
    li.className = 'flex flex-wrap items-center gap-2 rounded-lg px-2 py-1 hover:bg-slate-50';

    /* O selo diz o nível E o nome de quem ele alcança. "cliente" sozinho não
       responde a pergunta que quem cadastra faz depois de cadastrar — "ficou
       no cliente certo?" — e numa casa com vários clientes a lista inteira
       fica visualmente idêntica. */
    const nivel = document.createElement('span');
    nivel.className = `text-xs px-2 py-0.5 rounded-full ${CORES_NIVEL[r.nivel] || CORES_NIVEL.revisao}`;
    nivel.textContent = r.alvo_nome ? `${r.nivel}: ${r.alvo_nome}` : r.nivel;
    if (r.alvo_nome) nivel.title = `Esta regra vale só para ${r.alvo_nome}.`;

    const texto = document.createElement('span');
    texto.className = r.is_active ? 'flex-1 text-slate-900' : 'flex-1 text-slate-500 line-through';
    texto.textContent = `${r.termo} → ${r.recomendacao}`;

    const marcas = document.createElement('span');
    marcas.className = 'flex gap-2 items-center text-xs';
    if (r.nao_negociavel) {
      const nn = document.createElement('span');
      nn.className = 'text-purple-700 font-medium';
      nn.textContent = 'não-negociável';
      marcas.appendChild(nn);
    }
    /* `vigente` só existe quando um projeto foi escolhido. Sem projeto, não
       mostramos nada — melhor silêncio que um selo que insinua vigência. */
    if (r.vigente === true) {
      const v = document.createElement('span');
      v.className = 'text-emerald-700 font-medium';
      v.textContent = 'vigente';
      marcas.appendChild(v);
    } else if (r.vigente === false && r.observacao) {
      const v = document.createElement('span');
      v.className = 'text-slate-500';
      v.textContent = r.observacao;
      marcas.appendChild(v);
    }

    const acoes = document.createElement('span');
    acoes.className = 'flex gap-2 shrink-0';
    const btnRec = document.createElement('button');
    btnRec.className = 'text-xs text-marca-700 hover:underline';
    btnRec.textContent = 'editar';
    btnRec.addEventListener('click', () => {
      const nova = window.prompt(`Recomendação para "${r.termo}":`, r.recomendacao);
      if (nova === null || nova.trim() === r.recomendacao) return;
      acaoAdmin(async () => {
        await apiAdmin('/api/v1/admin/regras/' + r.id, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ recomendacao: nova.trim() })
        });
        await desenharRegras();
      });
    });
    const btnEstado = document.createElement('button');
    btnEstado.className = 'text-xs text-marca-700 hover:underline';
    btnEstado.textContent = r.is_active ? 'desativar' : 'reativar';
    btnEstado.addEventListener('click', () => acaoAdmin(async () => {
      await apiAdmin('/api/v1/admin/regras/' + r.id, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_active: !r.is_active })
      });
      await desenharRegras();
    }));
    acoes.append(btnRec, btnEstado);

    li.append(nivel, texto, marcas, acoes);
    lista.appendChild(li);
  });
}

el('regras-projeto').addEventListener('change', () => acaoAdmin(async () => {
  await desenharRegras();
  await desenharCriterios();
  await desenharPaletas();
}));

el('form-regra').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const nivel = el('regra-nivel').value;
  const corpo = {
    tipo: el('regra-tipo').value,
    termo: el('regra-termo').value.trim(),
    recomendacao: el('regra-recomendacao').value.trim(),
    severidade: el('regra-severidade').value,
    nao_negociavel: el('regra-inegociavel').checked
  };

  /* Nível vira alvo, lido da barra "Cadastrando para": casa = sem cliente;
     cliente = o do seletor de cliente; projeto = o do seletor de projeto. */
  if (nivel === 'cliente') {
    if (!clienteSelecionado) {
      erroAdmin('Escolha o cliente em "Cadastrando para" (no alto desta seção) '
                + 'antes de criar uma regra de cliente.');
      return;
    }
    corpo.cliente_id = clienteSelecionado.id;
  } else if (nivel === 'projeto') {
    const projetoId = el('regras-projeto').value;
    if (!projetoId) {
      erroAdmin('Escolha o projeto em "Cadastrando para" (no alto desta seção) '
                + 'antes de criar uma regra de projeto.');
      return;
    }
    corpo.projeto_id = Number(projetoId);
  }

  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/regras', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(corpo)
    });
    el('regra-termo').value = '';
    el('regra-recomendacao').value = '';
    el('regra-inegociavel').checked = false;
    await desenharRegras();
  });
});

/* ---------- Critérios de qualidade (fatia 4) ---------- */

/* O alvo do critério segue o mesmo par já selecionado em cima (cliente na
   lista, projeto no seletor das regras) — evita um terceiro seletor e mantém
   uma só noção de "onde estou trabalhando". */
function alvoCriterio() {
  const nivel = el('criterio-nivel').value;
  if (nivel === 'cliente') {
    if (!clienteSelecionado) {
      return { erro: 'Escolha o cliente em "Cadastrando para", no alto desta seção.' };
    }
    return { cliente_id: clienteSelecionado.id };
  }
  if (nivel === 'projeto') {
    const projetoId = el('regras-projeto').value;
    if (!projetoId) {
      return { erro: 'Escolha o projeto em "Cadastrando para", no alto desta seção.' };
    }
    return { projeto_id: Number(projetoId) };
  }
  return {};   // casa
}

/* Desmarcar todas as categorias é uma escolha legítima e cara: significa que a
   IA não analisa nada neste alvo. A tela precisa dizer isso na hora, e não
   deixar o Admin descobrir no relatório vazio da próxima revisão — que é a
   leitura mais perigosa que este sistema pode induzir. */
function avisarCategoriasVazias() {
  const aviso = el('aviso-categorias-vazias');
  if (!aviso) return;
  const total = document.querySelectorAll('.cat-check').length;
  const marcadas = document.querySelectorAll('.cat-check:checked').length;
  mostrar('aviso-categorias-vazias', total > 0 && marcadas === 0);
}

async function desenharCriterios() {
  const projetoId = el('regras-projeto').value;
  const caminho = projetoId
    ? '/api/v1/admin/criterios?projeto_id=' + projetoId
    : '/api/v1/admin/criterios';
  const dados = await apiAdmin(caminho);

  /* Caixas de categoria montadas a partir da lista do SERVIDOR: uma categoria
     nova no enum aparece aqui sozinha, e nenhuma categoria inventada é
     oferecida (o servidor recusaria com 422). */
  /* Ausente = "não configurado, todas valem" — e por isso as caixas nascem
     TODAS MARCADAS nesse caso (P0.1). Antes elas nasciam todas desmarcadas,
     e a tela ficava idêntica ao caso oposto: "nenhuma categoria". Desmarcar
     todas passa a ser um ato explícito, e é o que faz o formulário enviar
     `[]` — que o servidor grava como "nenhuma categoria de IA". */
  const vigentes = dados.vigente && dados.vigente.categorias_ativas;
  const marcadas = new Set(vigentes || dados.categorias_disponiveis);
  el('criterio-categorias').innerHTML = dados.categorias_disponiveis.map((c) => `
    <label class="flex items-center gap-1">
      <input type="checkbox" class="cat-check rounded border-traco" value="${esc(c)}"
             aria-label="Reportar categoria ${esc(c)}"
             ${marcadas.has(c) ? 'checked' : ''}>
      ${esc(c)}
    </label>`).join('');
  document.querySelectorAll('.cat-check').forEach((c) =>
    c.addEventListener('change', avisarCategoriasVazias));
  avisarCategoriasVazias();

  const vig = dados.vigente;
  el('criterio-vigente').textContent = !projetoId
    ? 'Escolha um projeto acima para ver o critério combinado que vale nele.'
    : (vig && Object.keys(vig).length
        ? `Vale neste projeto — tom: ${vig.tom || '—'} · público: ${vig.publico_alvo || '—'}`
          /* Três estados, não dois: ausente = todas; lista = essas; vazia =
             NENHUMA. O `||` sozinho lia `[]` como ausente e escrevia "todas"
             na tela justamente quando nenhuma valia (P0.1). */
          + ` · categorias: ${
              !vig.categorias_ativas ? 'todas'
                : (vig.categorias_ativas.length ? vig.categorias_ativas.join(', ')
                                                : 'NENHUMA (a IA não analisa este projeto)')}`
        : 'Nenhum critério configurado para este projeto.');

  const lista = el('lista-criterios');
  lista.innerHTML = '';
  dados.registros.forEach((c) => {
    const li = document.createElement('li');
    li.className = 'flex flex-wrap items-center gap-2 rounded-lg px-2 py-1 hover:bg-slate-50';
    const nivel = document.createElement('span');
    nivel.className = `text-xs px-2 py-0.5 rounded-full ${CORES_NIVEL[c.nivel] || CORES_NIVEL.revisao}`;
    nivel.textContent = c.nivel;
    const texto = document.createElement('span');
    texto.className = c.is_active ? 'flex-1 text-slate-700' : 'flex-1 text-slate-500 line-through';
    texto.textContent = [
      c.tom && `tom: ${c.tom}`,
      c.publico_alvo && `público: ${c.publico_alvo}`,
      c.instrucoes && 'instruções',
      c.categorias_ativas && `${c.categorias_ativas.length} categoria(s)`,
    ].filter(Boolean).join(' · ') || '(vazio)';
    const btn = document.createElement('button');
    btn.className = 'text-xs text-marca-700 hover:underline shrink-0';
    btn.textContent = c.is_active ? 'desativar' : 'reativar';
    btn.addEventListener('click', () => acaoAdmin(async () => {
      await apiAdmin(`/api/v1/admin/criterios/${c.id}?ativo=${!c.is_active}`,
                     { method: 'PATCH' });
      await desenharCriterios();
    }));
    li.append(nivel, texto, btn);
    lista.appendChild(li);
  });
}

el('form-criterio').addEventListener('submit', (ev) => {
  ev.preventDefault();
  const alvo = alvoCriterio();
  if (alvo.erro) { erroAdmin(alvo.erro); return; }

  const marcadas = [...document.querySelectorAll('.cat-check')]
    .filter((c) => c.checked).map((c) => c.value);
  const corpo = { ...alvo };
  /* Campo vazio NÃO vai no corpo: `null` significa "não mexi", e mandar string
     vazia apagaria o valor herdado sem o Admin ter pedido. */
  const tom = el('criterio-tom').value.trim();
  const publico = el('criterio-publico').value.trim();
  const instrucoes = el('criterio-instrucoes').value.trim();
  if (tom) corpo.tom = tom;
  if (publico) corpo.publico_alvo = publico;
  if (instrucoes) corpo.instrucoes = instrucoes;
  /* SEMPRE enviado, inclusive vazio (P0.1). O `if (marcadas.length)` que
     estava aqui omitia o campo quando o Admin desmarcava tudo, o servidor
     recebia `null` ("não configurado") e a revisão voltava a reportar TODAS
     as categorias — o oposto exato do que ele acabara de pedir. Enviar sempre
     é seguro porque as caixas agora refletem o estado vigente por inteiro:
     não há mais o caso "desmarcado porque ninguém configurou". */
  corpo.categorias_ativas = marcadas;

  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/criterios', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(corpo)
    });
    el('criterio-tom').value = '';
    el('criterio-publico').value = '';
    el('criterio-instrucoes').value = '';
    await desenharCriterios();
  });
});

/* ---------- Guias de estilo e candidatas (fatia 5) ---------- */
const CORES_STATUS_GUIA = {
  Pendente: 'text-slate-500',
  Processando: 'text-amber-700',
  Processado: 'text-emerald-700',
  Falha: 'text-red-700'
};

async function desenharGuias() {
  const guias = await apiAdmin('/api/v1/admin/guias');
  const lista = el('lista-guias');
  lista.innerHTML = '';
  if (!guias.length) {
    lista.innerHTML = '<li class="text-slate-500">Nenhum guia enviado ainda.</li>';
    return;
  }

  guias.forEach((g) => {
    const li = document.createElement('li');
    li.className = 'flex flex-wrap items-center gap-2 rounded-lg px-2 py-1 hover:bg-slate-50';

    const nivel = document.createElement('span');
    nivel.className = `text-xs px-2 py-0.5 rounded-full ${CORES_NIVEL[g.nivel] || CORES_NIVEL.revisao}`;
    nivel.textContent = g.alvo_nome ? `${g.nivel}: ${g.alvo_nome}` : g.nivel;
    if (g.alvo_nome) {
      // As regras extraídas herdam o alvo do guia — quem aprova precisa saber
      // disso ANTES de aprovar, não depois de a regra já estar valendo.
      nivel.title = `As regras aprovadas deste guia valem só para ${g.alvo_nome}.`;
    }

    const nome = document.createElement('span');
    nome.className = 'flex-1 text-slate-900';
    nome.textContent = `${g.nome_arquivo} (${g.formato})`;

    const estado = document.createElement('span');
    estado.className = `text-xs ${CORES_STATUS_GUIA[g.status] || 'text-slate-500'}`;
    estado.textContent = g.status === 'Processado'
      ? `${g.pendentes} pendente(s) · ${g.aprovadas} aprovada(s) · ${g.rejeitadas} rejeitada(s)`
      : (g.erro ? `${g.status}: ${g.erro}` : g.status);

    const acoes = document.createElement('span');
    acoes.className = 'flex gap-2 shrink-0';

    if (g.status !== 'Processado') {
      const btn = document.createElement('button');
      btn.className = 'text-xs text-marca-700 hover:underline';
      btn.textContent = 'extrair regras';
      /* A confirmação continua (impede clique acidental e diz a coisa que
         importa: nada passa a valer sozinho), mas sem linguagem de crédito —
         quem cadastra guia é a equipe de conteúdo, para quem "gasta crédito"
         assusta sem informar. O custo é decisão de quem administra a conta, e
         está no painel de custos. Decisão do responsável em 2026-08-01,
         revendo o aviso literal que o RF-011 pedia. */
      btn.addEventListener('click', () => {
        if (!window.confirm(
          `Ler "${g.nome_arquivo}" com a IA para propor regras?\n\n` +
          'A leitura pode levar alguns minutos, dependendo do tamanho do guia. ' +
          'As regras propostas ficam como candidatas e só passam a valer ' +
          'depois que você aprovar uma a uma.')) return;

        /* A linha inteira muda de estado, não só o botão: a leitura de um PDF
           grande leva minutos, e nesse tempo o usuário precisa ver que ALGO
           está acontecendo sem depender de reparar num botão pequeno. */
        estado.textContent = 'lendo com a IA… (pode levar alguns minutos)';
        estado.className = 'text-xs text-marca-700 animate-pulse';

        acaoAdmin(async () => {
          try {
            await apiAdmin(`/api/v1/admin/guias/${g.id}/extrair`, { method: 'POST' });
          } finally {
            /* Repinta TAMBÉM quando falha. Sem o finally, a exceção pulava o
               desenho e a linha ficava em "lendo com a IA…" para sempre —
               indistinguível de uma leitura ainda em curso, justamente no caso
               em que o servidor já sabe que acabou. O status real (Falha, com
               a causa) está no banco desde o instante do erro. */
            await desenharGuias();
          }
          await verCandidatas(g);
        }, btn, 'lendo o guia…');
      });
      acoes.appendChild(btn);
    }

    if (g.total_candidatas) {
      const btn = document.createElement('button');
      btn.className = 'text-xs text-marca-700 hover:underline';
      btn.textContent = 'ver propostas';
      btn.addEventListener('click', () => acaoAdmin(() => verCandidatas(g)));
      acoes.appendChild(btn);
    }

    li.append(nivel, nome, estado, acoes);

    /* O que a IA entendeu do documento. Vem ANTES da lista de propostas de
       propósito: quem aprova precisa saber se ela leu o guia certo antes de
       percorrer 40 regras. Ausente = guia processado antes deste campo
       existir — some, em vez de mostrar um resumo vazio que pareceria "a IA
       não entendeu nada". */
    if (g.leitura) {
      const box = document.createElement('div');
      box.className = 'w-full mt-1 mb-1 text-xs rounded-lg border px-3 py-2 '
        + (g.leitura.e_guia_de_estilo
          ? 'bg-slate-50 border-slate-200 text-slate-700'
          : 'bg-amber-50 border-amber-200 text-amber-800');

      const partes = [];
      if (!g.leitura.e_guia_de_estilo) {
        partes.push('<p class="font-semibold mb-1">A IA não reconheceu este arquivo '
          + 'como um guia de estilo. Confira o documento antes de aprovar as regras — '
          + 'regra tirada de outro tipo de material tende a ser invenção.</p>');
      }
      if (g.leitura.resumo) {
        partes.push(`<p><strong>Entendimento:</strong> ${esc(g.leitura.resumo)}</p>`);
      }
      if ((g.leitura.temas || []).length) {
        partes.push('<p class="mt-1"><strong>Temas:</strong> '
          + g.leitura.temas.map((t) => esc(t)).join(' · ') + '</p>');
      }
      /* O campo mais honesto do bloco: mostra o tamanho do que ficou de fora,
         para "40 regras extraídas" não ser lido como "guia todo coberto". */
      if (g.leitura.nao_extraido) {
        partes.push(`<p class="mt-1"><strong>Não virou regra:</strong> ${esc(g.leitura.nao_extraido)}</p>`);
      }
      box.innerHTML = partes.join('');
      if (partes.length) li.appendChild(box);
    }

    lista.appendChild(li);
  });
}

async function verCandidatas(guia) {
  const candidatas = await apiAdmin(`/api/v1/admin/guias/${guia.id}/candidatas`);
  // O alvo aparece no cabeçalho porque é o que a aprovação decide de fato:
  // aprovar aqui cria uma regra no escopo do guia, e o revisor não tem outro
  // lugar na tela para conferir para quem ela vai valer.
  el('candidatas-guia').textContent = guia.alvo_nome
    ? `· ${guia.nome_arquivo} · aprovar cria regra para ${guia.alvo_nome}`
    : `· ${guia.nome_arquivo} · aprovar cria regra no padrão da casa (todos os clientes)`;
  const lista = el('lista-candidatas');
  lista.innerHTML = '';

  if (!candidatas.length) {
    lista.innerHTML = '<li class="text-slate-500">Nenhuma regra proposta neste guia.</li>';
  }

  candidatas.forEach((c) => {
    const li = document.createElement('li');
    li.className = 'flex flex-wrap items-center gap-2 rounded-lg px-2 py-1 hover:bg-slate-50';

    const texto = document.createElement('span');
    texto.className = c.status === 'Pendente' ? 'flex-1 text-slate-900' : 'flex-1 text-slate-500';
    texto.textContent = `${c.termo} → ${c.recomendacao}`;
    /* O trecho de origem é o que permite conferir a proposta contra o guia
       antes de aprovar — sem ele a decisão vira aposta. */
    if (c.trecho_origem) texto.title = c.trecho_origem;

    const estado = document.createElement('span');
    estado.className = 'text-xs ' + (
      c.status === 'Aprovada' ? 'text-emerald-700'
        : c.status === 'Rejeitada' ? 'text-slate-500' : 'text-amber-700');
    estado.textContent = c.status;

    li.append(texto, estado);

    if (c.status === 'Pendente') {
      const acoes = document.createElement('span');
      acoes.className = 'flex gap-2 shrink-0';
      [['aprovar', 'aprovar'], ['rejeitar', 'rejeitar']].forEach(([rotulo, acao]) => {
        const btn = document.createElement('button');
        btn.className = 'text-xs text-marca-700 hover:underline';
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
  /* Barra o arquivo grande demais ANTES de enviar: sem isto o navegador sobe
     20 MB para receber um 413 no fim, e quem está do outro lado só vê a tela
     parada. O limite espelha GUIA_MAX_BYTES no servidor. */
  const LIMITE_GUIA = 23 * 1024 * 1024;
  if (arquivo.size > LIMITE_GUIA) {
    erroAdmin(`O guia tem ${formatarTamanho(arquivo.size)} e o limite é 23 MB. `
            + 'Envie um arquivo menor ou divida o guia em partes.');
    return;
  }

  const nivel = el('guia-nivel').value;
  const dados = new FormData();
  dados.append('arquivo', arquivo);
  if (nivel === 'cliente') {
    if (!clienteSelecionado) {
      erroAdmin('Escolha o cliente em "Cadastrando para", no alto desta seção, '
              + 'antes de enviar um guia de cliente.');
      return;
    }
    dados.append('cliente_id', clienteSelecionado.id);
  } else if (nivel === 'projeto') {
    const projetoId = el('regras-projeto').value;
    if (!projetoId) {
      erroAdmin('Escolha o projeto em "Cadastrando para", no alto desta seção, '
              + 'antes de enviar um guia de projeto.');
      return;
    }
    dados.append('projeto_id', projetoId);
  }

  /* FormData não leva Content-Type manual: o navegador precisa gerar o
     boundary do multipart sozinho. */
  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/guias', { method: 'POST', body: dados });
    el('guia-arquivo').value = '';
    await desenharGuias();
  }, ev.submitter);
});

/* ---------- Paleta de marca (P6.5 / RF-050) ---------- */
async function desenharPaletas() {
  const projetoId = el('regras-projeto').value;
  const dados = await apiAdmin(
    projetoId ? '/api/v1/admin/paletas?projeto_id=' + projetoId : '/api/v1/admin/paletas');

  const lista = el('lista-paletas');
  lista.innerHTML = '';
  if (!dados.registros.length) {
    lista.innerHTML = '<li class="text-slate-500">Nenhuma paleta cadastrada — a verificação de cor não roda.</li>';
  }

  dados.registros.forEach((p) => {
    const li = document.createElement('li');
    li.className = 'flex flex-wrap items-center gap-2 rounded-lg px-2 py-1';
    const nivel = document.createElement('span');
    nivel.className = `text-xs px-2 py-0.5 rounded-full ${CORES_NIVEL[p.nivel] || CORES_NIVEL.revisao}`;
    nivel.textContent = p.nivel;
    li.appendChild(nivel);

    [['proibidas', p.cores_proibidas], ['permitidas', p.cores_permitidas]]
      .forEach(([rotulo, cores]) => {
        if (!cores || !cores.length) return;
        const bloco = document.createElement('span');
        bloco.className = 'flex items-center gap-1 text-xs text-slate-600';
        bloco.textContent = `${rotulo}:`;
        cores.forEach((c) => {
          /* A amostra é decorativa: o código da cor vem escrito ao lado, para
             não depender de percepção de cor (WCAG 1.4.1). */
          const amostra = document.createElement('span');
          amostra.className = 'inline-block h-3 w-3 rounded border border-traco';
          amostra.style.backgroundColor = c;
          amostra.setAttribute('aria-hidden', 'true');
          const codigo = document.createElement('span');
          codigo.textContent = c;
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
    if (!clienteSelecionado) { erroAdmin('Selecione um cliente na lista acima.'); return; }
    corpo.cliente_id = clienteSelecionado.id;
  } else if (nivel === 'projeto') {
    const projetoId = el('regras-projeto').value;
    if (!projetoId) { erroAdmin('Escolha um projeto em "ver como no projeto".'); return; }
    corpo.projeto_id = Number(projetoId);
  }
  /* Lista vazia É um valor: apaga a paleta daquele nível. Por isso o campo vai
     no corpo mesmo quando o texto está em branco. */
  corpo[el('paleta-lista').value] = el('paleta-cores').value
    .split(',').map((c) => c.trim()).filter(Boolean);

  acaoAdmin(async () => {
    await apiAdmin('/api/v1/admin/paletas', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(corpo)
    });
    el('paleta-cores').value = '';
    await desenharPaletas();
  });
});

/* ---------- Qual IA revisa o quê (CFG-1, 2026-08-06) ----------

   Um par provedor+modelo por tipo de tarefa. Antes disto a escolha morava em
   seis variáveis do `.env`, editáveis só no servidor e válidas apenas depois de
   reiniciar o worker — e como são duas linhas que precisam andar juntas, trocar
   só o provedor mandou nome de modelo do Google para a API da Anthropic e
   custou a revisão #47 inteira.

   A ORIGEM é o campo que faz esta tela valer: sem ela, o admin lê
   "anthropic / claude-sonnet-5" e não sabe se alguém escolheu isso ou se é
   herança do arquivo — e é justamente essa dúvida que manda gente mexer no
   `.env` sem precisar. */

const ROTULO_TIPO_IA = {
  texto: 'Texto do material',
  visual: 'Telas (imagens)',
  guia: 'Leitura de guia de estilo',
};

/* Vem do servidor, não escrito aqui: `provedores` sai da própria fábrica que
   constrói o provedor, então a tela não pode oferecer o que o código recusa —
   a armadilha das abas de entrada, que `testar_visual` passou a comparar com
   `_EXTENSOES_ACEITAS` justamente por isso. */
let provedoresIA = [];
let modelosComPreco = [];

async function desenharConfigIA() {
  const dados = await apiAdmin('/api/v1/admin/config-ia');
  provedoresIA = dados.provedores || [];
  modelosComPreco = dados.modelos_com_preco || [];

  el('lista-config-ia').innerHTML = (dados.linhas || []).map((linha) => {
    const daPlataforma = linha.origem === 'plataforma';
    /* Classes por extenso, nunca montadas com template: o gerador de CSS varre
       o fonte procurando nomes literais, e uma classe montada em tempo de
       execução sairia sem estilo em produção, sem nada acusar. */
    /* `seloOrigem`, e não `selo`: a lista de exceções do lint de XSS autoriza
       por NOME de variável, então reusar um nome já declarado (o `selo` das
       abas, autorizado como "span com contagem numérica") faria este HTML
       passar herdando uma permissão dada a outro código. Nome próprio força a
       exceção a ser declarada e revisada por si. */
    const seloOrigem = daPlataforma
      ? '<span class="text-xs rounded-full bg-marca-100 text-marca-700 px-2 py-0.5">definido aqui</span>'
      : '<span class="text-xs rounded-full bg-slate-100 text-slate-600 border border-slate-200 px-2 py-0.5">herdado do servidor</span>';

    const opcoesProvedor = provedoresIA.map(
      (p) => `<option value="${esc(p)}"${p === linha.provedor ? ' selected' : ''}>${esc(p)}</option>`
    ).join('');

    const itensAviso = (linha.avisos || []).map(
      (a) => `<li>${esc(a)}</li>`
    ).join('');
    const blocoAvisos = itensAviso
      ? `<ul class="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-2 py-1 mt-2 space-y-1">${itensAviso}</ul>`
      : '';

    return `
      <div class="rounded-lg border border-slate-200 p-2" data-tipo="${esc(linha.tipo)}">
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-sm text-slate-900 min-w-0 flex-1 break-words">${esc(ROTULO_TIPO_IA[linha.tipo] || linha.tipo)}</span>
          ${seloOrigem}
        </div>
        <div class="flex flex-wrap items-center gap-2 mt-2">
          <label for="config-prov-${esc(linha.tipo)}" class="apenas-leitor">Provedor de ${esc(ROTULO_TIPO_IA[linha.tipo] || linha.tipo)}</label>
          <select id="config-prov-${esc(linha.tipo)}"
                  class="rounded-lg border border-traco px-2 py-1.5 text-sm bg-white focus:border-marca-500 focus:ring-2 focus:ring-marca-100 outline-none">
            ${opcoesProvedor}
          </select>
          <label for="config-modelo-${esc(linha.tipo)}" class="apenas-leitor">Modelo de ${esc(ROTULO_TIPO_IA[linha.tipo] || linha.tipo)}</label>
          <input id="config-modelo-${esc(linha.tipo)}" type="text" list="modelos-com-preco"
                 value="${esc(linha.modelo || '')}" placeholder="modelo"
                 class="flex-1 min-w-0 rounded-lg border border-traco px-3 py-1.5 text-sm bg-white focus:border-marca-500 focus:ring-2 focus:ring-marca-100 outline-none">
          <button type="button" data-salvar="${esc(linha.tipo)}"
                  class="rounded-lg bg-marca-900 text-white text-sm px-3 py-1.5 hover:bg-marca-700 transition">Salvar</button>
          <button type="button" data-herdar="${esc(linha.tipo)}"${daPlataforma ? '' : ' disabled'}
                  class="rounded-lg border border-traco text-slate-700 text-sm px-3 py-1.5 hover:bg-slate-50 transition disabled:opacity-40 disabled:cursor-not-allowed">Voltar ao servidor</button>
        </div>
        ${blocoAvisos}
      </div>`;
  }).join('');

  /* Lista de sugestão com os modelos que têm preço cadastrado. É sugestão e
     não `<select>` fechado de propósito: modelo novo do fornecedor aparece
     antes de alguém cadastrar preço, e um campo fechado impediria de usá-lo. */
  el('modelos-com-preco').innerHTML = modelosComPreco.map(
    (m) => `<option value="${esc(m)}"></option>`
  ).join('');
}

function erroConfigIA(mensagem) {
  const p = el('config-ia-erro');
  p.textContent = mensagem || '';
  p.hidden = !mensagem;
}

/* Delegação no contêiner: os botões nascem do template acima, então registrar
   listener em cada um exigiria refazer isso a cada redesenho. */
el('lista-config-ia').addEventListener('click', async (ev) => {
  const salvar = ev.target.closest('[data-salvar]');
  const herdar = ev.target.closest('[data-herdar]');
  if (!salvar && !herdar) return;

  const tipo = (salvar || herdar).dataset.salvar || (salvar || herdar).dataset.herdar;
  erroConfigIA('');
  const corpo = herdar
    ? { provedor: null }
    : {
        provedor: el(`config-prov-${tipo}`).value,
        modelo: el(`config-modelo-${tipo}`).value,
      };
  try {
    await apiAdmin(`/api/v1/admin/config-ia/${encodeURIComponent(tipo)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(corpo),
    });
    await desenharConfigIA();
  } catch (erro) {
    /* A recusa do servidor é a mensagem útil: ela nomeia o modelo, o provedor
       dono dele e o padrão a usar. Reescrevê-la aqui perderia isso. */
    erroConfigIA(erro.message);
  }
});

el('admin-recolher').addEventListener('click', () => {
  const corpo = el('admin-corpo');
  corpo.hidden = !corpo.hidden;
  el('admin-recolher').textContent = corpo.hidden ? 'mostrar' : 'ocultar';
});

/* Painel de custo de IA (P0.12) — só para AdminGlobal.
   Falha em silêncio de propósito: para quem não é admin, o endpoint devolve
   403 e a ausência do painel É a resposta certa. Erro de rede também não vira
   alarme aqui — este bloco é informativo, e um aviso vermelho sobre um painel
   auxiliar assustaria sem motivo na tela de quem só quer enviar um pacote. */
async function carregarPainelCustos() {
  let d;
  try {
    d = await apiJson('/api/v1/admin/custos');
  } catch (erro) {
    return;
  }

  const usd = (v) => (v == null ? '—' : 'US$ ' + Number(v).toFixed(2));

  /* Tabela de cor por estado, no mesmo padrão de CORES_SEVERIDADE: o gerador
     de CSS colhe estes literais para emitir as regras. Expressão JS dentro de
     class="..." não funciona aqui — o coletor leria `p.estado` como se fosse
     nome de classe e o build quebraria. */
  const CORES_BARRA = {
    bloqueado: 'bg-red-500',
    alerta: 'bg-amber-500',
    ok: 'bg-marca-500',
    desligado: 'bg-slate-300'
  };

  el('custos-mes').textContent =
    `${d.mes} · provedor ativo: ${d.provedor_ativo}` +
    (d.precos_configurados ? '' : ' · sem tabela de preços configurada');

  el('custos-provedores').innerHTML = d.provedores.map((p) => {
    const cor = CORES_BARRA[p.estado] || CORES_BARRA.ok;
    const barra = p.percentual == null ? '' : `
      <div class="mt-2 h-2 w-full rounded-full bg-slate-100 overflow-hidden">
        <div class="h-2 rounded-full ${cor}"
             style="width: ${Math.min(100, p.percentual)}%"></div>
      </div>`;
    const teto = p.teto_usd == null
      ? '<span class="text-slate-500">sem teto configurado</span>'
      : `${usd(p.consumido_usd)} de ${usd(p.teto_usd)} (${p.percentual}%)`;
    return `
      <div class="rounded-lg border border-slate-200 p-3">
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <p class="text-sm font-medium text-slate-900">
            ${esc(p.provedor)}${p.ativo ? ' <span class="text-xs text-marca-700">(em uso)</span>' : ''}
          </p>
          <p class="text-sm text-slate-700">${teto}</p>
        </div>
        <p class="text-xs text-slate-500 mt-1">
          ${Number(p.revisoes)} revisão(ões) com custo medido${
            p.revisoes_sem_preco
              ? ` · <strong>${Number(p.revisoes_sem_preco)} sem preço configurado</strong> (fora desta soma)`
              : ''}
        </p>
        ${barra}
      </div>`;
  }).join('');

  /* O alerta na tela repete o estado do provedor ATIVO: é o único que pode
     bloquear o próximo upload. */
  const ativo = d.provedores.find((p) => p.ativo);
  if (ativo && (ativo.estado === 'alerta' || ativo.estado === 'bloqueado')) {
    el('custos-alerta').textContent = ativo.estado === 'bloqueado'
      ? `Teto do mês atingido em ${ativo.provedor} (${usd(ativo.consumido_usd)} de ${usd(ativo.teto_usd)}). Novos envios estão sendo recusados.`
      : `Consumo em ${ativo.percentual}% do teto do mês em ${ativo.provedor} (${usd(ativo.consumido_usd)} de ${usd(ativo.teto_usd)}).`;
    mostrar('custos-alerta', true);
  } else {
    mostrar('custos-alerta', false);
  }

  el('custos-ultimas').innerHTML = d.ultimas_revisoes.length ? `
    <p class="text-xs font-medium text-slate-700 mb-2">Últimas revisões com consumo medido</p>
    <div class="overflow-x-auto">
      <table class="w-full text-xs">
        <thead class="text-slate-500">
          <tr>
            <th scope="col" class="text-left font-medium py-1">Arquivo</th>
            <th scope="col" class="text-left font-medium py-1">Modelo</th>
            <th scope="col" class="text-right font-medium py-1">Tokens</th>
            <th scope="col" class="text-right font-medium py-1">Custo</th>
          </tr>
        </thead>
        <tbody class="text-slate-700">
          ${d.ultimas_revisoes.slice(0, 5).map((r) => `
            <tr class="border-t border-slate-100">
              <td class="py-1 pr-2">${esc(r.arquivo)}</td>
              <td class="py-1 pr-2">${esc(r.modelo)}</td>
              <td class="py-1 text-right">${r.tokens == null ? '—' : r.tokens.toLocaleString('pt-BR')}</td>
              <td class="py-1 text-right">${r.custo_usd == null ? 'sem preço' : usd(r.custo_usd)}</td>
            </tr>`).join('')}
        </tbody>
      </table>
    </div>` : '';

  el('custos-aviso').textContent = d.aviso;
  mostrar('painel-custos', true);
}

async function carregarProjetos() {
  const seletor = el('projeto');
  try {
    const projetos = await apiJson('/api/v1/meus-projetos');
    if (!projetos.length) {
      seletor.innerHTML = '<option value="">Nenhum projeto atribuído a você</option>';
      return;
    }
    seletor.innerHTML = '<option value="">Selecione…</option>' + projetos.map(
      (p) => `<option value="${Number(p.projeto_id)}">${esc(p.cliente_nome)} — ${esc(p.projeto_nome)}</option>`
    ).join('');
  } catch (erro) {
    seletor.innerHTML = `<option value="">Erro ao carregar: ${esc(erro.message)}</option>`;
  }
  seletor.addEventListener('change', avaliarBotaoEnviar);
}

/* =========================================================================
   Novo projeto pela tela de envio (2026-09-07)
   =========================================================================
   Decisao do responsavel: quem revisa cria o projeto onde vai trabalhar, em
   cliente existente ou novo, sem depender do Admin. O servidor vincula quem
   criou ao projeto; aqui, depois de criar, recarregamos o seletor e deixamos o
   projeto novo ja escolhido — criar e ter de procurar na lista seria o mesmo
   atrito que se quis tirar. */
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
  npMensagem('');
  if (!form.hidden) {
    await carregarClientesParaNovoProjeto();
    el('np-cliente').focus();
  }
});
el('np-cancelar').addEventListener('click', () => {
  el('form-novo-projeto').hidden = true;
  npMensagem('');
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
    const r = await api('/api/v1/projetos', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(corpo),
    });
    const novo = await r.json();
    await carregarProjetos();
    el('projeto').value = String(novo.projeto_id);
    el('form-novo-projeto').hidden = true;
    el('np-nome').value = '';
    el('np-cliente-nome').value = '';
    avaliarBotaoEnviar();
  } catch (erro) {
    npMensagem(erro.message);
  }
});

/* =========================================================================
   Revisões recentes · o caminho de volta (2026-08-05)
   =========================================================================
   Relato de uso: "saí e voltei e perdi uma revisão". Nada tinha se perdido —
   a revisão #44 estava inteira no banco, `Concluido`, 176 apontamentos, US$
   1,60 já gastos. O que faltava era como chegar até ela: `revisaoAtual` mora
   em memória (linha 28) e sair da página a zera. `GET /api/v1/revisoes`
   (RF-022) existia no backend desde o início e NENHUMA linha desta tela o
   chamava — endpoint sem chamador, a mesma família do FEAT-13.

   Reabrir uma revisão é `iniciarProcessamento`, sem caminho novo: ele já
   consulta o status na hora e, sendo terminal, para o polling e chama
   `carregarResultados`. Duplicar a montagem da tela de resultados aqui daria
   duas telas de resultado que divergem em silêncio — o mesmo motivo que levou
   a precedência de regras para `services/regras.py` e que faz os botões do
   rodapé acionarem os do topo. */
const CORES_STATUS_REVISAO = {
  'Concluido':          'bg-emerald-100 text-emerald-700',
  'Concluido Parcial':  'bg-amber-100 text-amber-700',
  'Falha':              'bg-red-100 text-red-700',
};

/* Data curta e legível. `pt-BR` explícito: o padrão vem da configuração do
   navegador, e um relatório que mostra 08/05 para uns e 05/08 para outros é
   pior que um formato feio. */
function dataCurta(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d)) return '—';
  return d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric' })
       + ' ' + d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
}

/* Quantos dias ainda restam para reabrir. Devolve texto pronto, e diz
   "expirado" em vez de um número negativo — a linha continua na lista porque o
   arquivo pode já ter sido removido sem que o registro tenha sumido, e sumir
   sem explicação é o problema que este bloco inteiro existe para resolver. */
function prazoDeRecuperacao(iso) {
  if (!iso) return { texto: 'sem prazo registrado', vencido: false };
  const fim = new Date(iso);
  if (isNaN(fim)) return { texto: 'sem prazo registrado', vencido: false };
  const dias = Math.ceil((fim - new Date()) / 86400000);
  if (dias < 0) return { texto: 'expirada', vencido: true };
  if (dias === 0) return { texto: 'expira hoje', vencido: false };
  if (dias === 1) return { texto: 'expira amanhã', vencido: false };
  return { texto: 'até ' + fim.toLocaleDateString('pt-BR'), vencido: false };
}

async function carregarHistorico() {
  const lista = el('lista-historico');
  mostrar('historico-erro', false);
  try {
    const revisoes = await apiJson('/api/v1/revisoes?limite=20');
    mostrar('bloco-historico', true);
    mostrar('historico-vazio', !revisoes.length);

    lista.innerHTML = revisoes.map((r) => {
      const prazo = prazoDeRecuperacao(r.data_expiracao);
      return `
        <li class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3">
          <div class="min-w-0">
            <p class="text-sm font-medium text-slate-800 break-words">
              <span class="text-slate-400">#${Number(r.id)}</span>
              ${esc(r.nome_arquivo_original)}
            </p>
            <p class="text-xs text-slate-500 mt-0.5">
              <span class="inline-block rounded px-1.5 py-0.5 ${CORES_STATUS_REVISAO[r.status] || 'bg-slate-100 text-slate-600'}">${esc(r.status)}</span>
              · ${esc(r.projeto_nome)}
              · ${esc(dataCurta(r.data_criacao))}
              · ${Number(r.total_apontamentos)} apontamento(s)
            </p>
            <p class="text-xs text-slate-500 mt-0.5">
              ${Number(r.total_pendentes) > 0
                ? `<span class="text-amber-700 font-medium">${Number(r.total_pendentes)} por triar</span> · `
                : ''}reabrir ${esc(prazo.texto)}
            </p>
          </div>
          <button type="button" data-abrir="${Number(r.id)}" data-nome="${esc(r.nome_arquivo_original)}"
                  class="shrink-0 rounded-lg border border-traco px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-marca-100 transition">
            Abrir
          </button>
        </li>`;
    }).join('');
  } catch (erro) {
    /* Falhar aqui não pode atrapalhar quem veio enviar um arquivo: a lista é
       um atalho, o upload é a tela. */
    el('historico-erro').textContent = 'Não foi possível carregar as revisões: ' + erro.message;
    mostrar('historico-erro', true);
    mostrar('bloco-historico', true);
  }
}

/* Delegação em vez de um ouvinte por linha: a lista é remontada a cada
   atualização, e ouvintes presos aos <li> antigos vazariam a cada remontagem. */
el('lista-historico').addEventListener('click', (ev) => {
  const botao = ev.target.closest('[data-abrir]');
  if (!botao) return;
  const id = Number(botao.dataset.abrir);
  revisaoAtual = id;
  apontamentosCache = [];
  iniciarProcessamento(id, botao.dataset.nome || '');
});

el('btn-atualizar-historico').addEventListener('click', carregarHistorico);

/* --- Drag and drop ------------------------------------------------------ */
const area = el('area-solta');

/* Clicar em qualquer ponto da area abre o seletor — comodidade de mouse.
   O <label> e o proprio <input> ja fazem isso por conta propria, entao sao
   excluidos: sem esta guarda o clique no rotulo abriria a janela DUAS vezes
   (uma pelo comportamento nativo do label, outra por este tratador). */
area.addEventListener('click', (ev) => {
  if (ev.target.closest('label, input')) return;
  el('arquivo').click();
});
el('arquivo').addEventListener('change', (ev) => escolherArquivo(ev.target.files[0]));

['dragenter', 'dragover'].forEach((evento) => area.addEventListener(evento, (ev) => {
  ev.preventDefault();
  area.classList.add('border-marca-500', 'bg-marca-100/60');
}));
['dragleave', 'drop'].forEach((evento) => area.addEventListener(evento, (ev) => {
  ev.preventDefault();
  area.classList.remove('border-marca-500', 'bg-marca-100/60');
}));
area.addEventListener('drop', (ev) => escolherArquivo(ev.dataTransfer.files[0]));

const LIMITE_BYTES = 1024 * 1024 * 1024; // 1 GB (RF-005)

function formatarTamanho(bytes) {
  const unidades = ['B', 'KB', 'MB', 'GB'];
  let i = 0, valor = bytes;
  while (valor >= 1024 && i < unidades.length - 1) { valor /= 1024; i++; }
  return valor.toFixed(i === 0 ? 0 : 1) + ' ' + unidades[i];
}

// --- Abas por tipo de entrega (2026-08-01) ---------------------------------
// Agrupadas pelo que a pessoa RECEBE DE VOLTA, nao pela extensao do arquivo.
// Essa e a unica diferenca que importa na hora de decidir o que subir: o mesmo
// botao levava a resultados muito diferentes sem avisar, e quem subia um curso
// publicado ficava esperando um download que nunca vem.
//
// `formatos` espelha `_EXTENSOES_ACEITAS` no upload.py. A checagem daqui e
// so para retorno imediato — o servidor valida de novo, e e ele quem manda.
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

/* O que ESTA instalação faz, dito pelo servidor (P0.3/P0.4). Nasce fechado de
   propósito: enquanto a resposta não chega, a tela não oferece a entrada por
   endereço. Falhar para o lado de oferecer seria mostrar um campo que o
   servidor vai recusar com 403 depois de a pessoa colar a URL. */
let capacidades = {
  entrada_por_url: false,
  analise_visual: { extensoes_sem_suporte: [], condicionais: {}, avisos: {} },
};

async function carregarCapacidades() {
  try {
    const r = await api('/api/v1/capacidades');
    if (r.ok) capacidades = await r.json();
  } catch (e) {
    /* Sem resposta, o padrão fechado acima vale. A entrada por endereço some
       da tela — que é o comportamento certo quando não se sabe. */
  }
  /* Redesenha a aba já escolhida com as capacidades em mãos: é o que faz o
     campo de endereço aparecer (ou não) e o aviso de formato dizer a verdade.
     A função chama-se `selecionarTipoEntrada`; até 2026-09-01 esta linha
     chamava um nome que não existe, e o ReferenceError interrompia
     `iniciarApp()` inteiro — projetos, custo, cadastro e histórico nunca
     carregavam, sem erro visível em lugar nenhum. */
  selecionarTipoEntrada(tipoEntrada.id);
  atualizarAvisoDeFormato();
}

/* A extensão que a análise visual vai enxergar: a do arquivo escolhido; sem
   arquivo, a da aba quando ela aceita um formato só. Devolve null quando não
   há como saber — e nesse caso a tela não afirma nada, que é o certo. */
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

/* P0.3 — a caixa "Telas" não pode ficar marcável num formato em que a análise
   visual não roda. Marcar e não receber nada é a leitura mais cara que este
   sistema induz: quem marcou "Telas" num PPTX e recebeu relatório sem achado
   visual lê aquilo como "olharam e está tudo bem".

   Quem decide é o SERVIDOR (`/api/v1/capacidades`), e por isso a lista não é
   repetida aqui. E desabilitar a caixa é cortesia, não proteção: a proteção é
   o worker, que devolve lista vazia para esses formatos mesmo se alguém
   contornar esta tela. */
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
    // Desmarca ANTES de desabilitar: caixa desabilitada mantém o valor, e um
    // `telas: true` chegaria ao servidor sem a pessoa poder mudar de ideia.
    caixa.checked = false;
    caixa.disabled = true;
    nota.textContent = avisos[ext] || '';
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

/* ---------- Abas do Cadastro (2026-09-06) ----------
   Copia deliberada do padrao de `montarAbasEntrada`/`selecionarTipoEntrada`:
   mesma marcacao (role=tab, aria-selected, tabIndex -1 nos inativos, setas) e
   as MESMAS classes — o gerador de CSS trabalha com tabela fixa, e classe nova
   o faz falhar. Os paineis sao escondidos por `hidden` no conteiner. */
const ABAS_CADASTRO = [
  { id: 'clientes', rotulo: 'Clientes e projetos' },
  { id: 'usuarios', rotulo: 'Usuários e acesso' },
  { id: 'regras',   rotulo: 'Regras, critérios e guias' },
  { id: 'ia',       rotulo: 'Qual IA revisa' },
];
let abaCadastro = ABAS_CADASTRO[0].id;

function montarAbasCadastro() {
  const caixa = el('abas-cadastro');
  if (!caixa) return;
  caixa.innerHTML = '';

  ABAS_CADASTRO.forEach((aba, indice) => {
    const botao = document.createElement('button');
    botao.type = 'button';
    botao.id = `aba-cad-${aba.id}`;
    botao.setAttribute('role', 'tab');
    botao.setAttribute('aria-controls', `painel-cad-${aba.id}`);
    botao.textContent = aba.rotulo;
    botao.className = 'px-3 py-1.5 rounded-lg text-sm border transition';
    botao.addEventListener('click', () => selecionarAbaCadastro(aba.id));
    botao.addEventListener('keydown', (evento) => {
      const passo = evento.key === 'ArrowRight' ? 1 : evento.key === 'ArrowLeft' ? -1 : 0;
      if (!passo) return;
      evento.preventDefault();
      const alvo = ABAS_CADASTRO[(indice + passo + ABAS_CADASTRO.length) % ABAS_CADASTRO.length];
      selecionarAbaCadastro(alvo.id);
      el(`aba-cad-${alvo.id}`).focus();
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
    if (botao) {
      botao.setAttribute('aria-selected', ativo ? 'true' : 'false');
      botao.tabIndex = ativo ? 0 : -1;
      botao.className = 'px-3 py-1.5 rounded-lg text-sm border transition '
        + (ativo
          ? 'bg-marca-900 text-white border-marca-900'
          : 'bg-white text-slate-700 border-traco hover:border-marca-500');
    }
    const painel = el(`painel-cad-${aba.id}`);
    if (painel) painel.hidden = !ativo;
  });
}

function montarAbasEntrada() {
  const caixa = el('abas-entrada');
  if (!caixa) return;
  caixa.innerHTML = '';

  TIPOS_ENTRADA.forEach((tipo, indice) => {
    const botao = document.createElement('button');
    botao.type = 'button';
    botao.id = `aba-${tipo.id}`;
    botao.setAttribute('role', 'tab');
    botao.textContent = tipo.rotulo;
    botao.className = 'px-3 py-1.5 rounded-lg text-sm border transition';
    botao.addEventListener('click', () => selecionarTipoEntrada(tipo.id));
    // Setas navegam entre abas: comportamento esperado de um tablist, e o
    // que um leitor de tela anuncia como disponivel (WCAG 2.1.1).
    botao.addEventListener('keydown', (evento) => {
      const passo = evento.key === 'ArrowRight' ? 1 : evento.key === 'ArrowLeft' ? -1 : 0;
      if (!passo) return;
      evento.preventDefault();
      const alvo = TIPOS_ENTRADA[(indice + passo + TIPOS_ENTRADA.length) % TIPOS_ENTRADA.length];
      selecionarTipoEntrada(alvo.id);
      el(`aba-${alvo.id}`).focus();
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
    // `tabindex` -1 nos inativos: Tab entra e sai do grupo de abas uma vez
    // so, e as setas percorrem as opcoes dentro dele.
    botao.tabIndex = ativo ? 0 : -1;
    botao.className = 'px-3 py-1.5 rounded-lg text-sm border transition '
      + (ativo
        ? 'bg-marca-900 text-white border-marca-900'
        : 'bg-white text-slate-700 border-traco hover:border-marca-500');
  });

  el('contrato-entrada').textContent = escolhido.contrato;
  el('formatos-aceitos').textContent =
    `${escolhido.dica} · ou clique para escolher · máximo 1 GB`;
  el('arquivo').setAttribute('accept', escolhido.formatos.join(','));

  // O campo de endereço só existe onde faz sentido: um roteiro não está
  // publicado em lugar nenhum, e um SCORM é arquivo por definição. E só
  // aparece se o SERVIDOR disser que a entrada por endereço está ligada
  // (P0.4) — esconder o botão não é a proteção, é a cortesia: a proteção é o
  // 403 do endpoint, que vale mesmo para quem contornar esta tela.
  const ofereceUrl = !!escolhido.aceitaUrl && !!capacidades.entrada_por_url;
  mostrar('area-url', ofereceUrl);
  mostrar('ou-arquivo', ofereceUrl);

  // Um arquivo ja escolhido pode nao servir para a aba nova. Revalidar em vez
  // de manter mostra o problema agora, e nao depois de clicar em enviar.
  if (arquivoEscolhido) {
    const atual = arquivoEscolhido;
    removerArquivo();
    escolherArquivo(atual);
  }
  atualizarAvisoDeFormato();
}

function escolherArquivo(arquivo) {
  mostrar('erro-upload', false);
  if (!arquivo) return;

  // Validacoes no navegador para dar retorno imediato. O servidor valida de
  // novo — checagem de cliente nunca substitui checagem de servidor.
  const nomeBaixo = arquivo.name.toLowerCase();
  if (!tipoEntrada.formatos.some((ext) => nomeBaixo.endsWith(ext))) {
    return falharUpload(
      `Para "${tipoEntrada.rotulo}", envie ${tipoEntrada.dica}. `
      + 'Se o material for de outro tipo, troque a aba acima.'
    );
  }
  if (arquivo.size > LIMITE_BYTES) {
    return falharUpload(`O arquivo tem ${formatarTamanho(arquivo.size)} e excede o limite de 1 GB.`);
  }

  arquivoEscolhido = arquivo;
  el('nome-arquivo').textContent = arquivo.name;
  el('tamanho-arquivo').textContent = formatarTamanho(arquivo.size);
  mostrar('info-arquivo', true);
  avaliarBotaoEnviar();
}

// Limpa a escolha atual. Uma funcao so, usada pelo botao Remover e pela troca
// de aba: as duas copias anteriores ja divergiam — a do botao zerava
// `input.value` e a de `falharUpload` nao, e sem isso escolher o MESMO arquivo
// de novo nao dispara `change` e a tela nao reage.
function removerArquivo() {
  arquivoEscolhido = null;
  el('arquivo').value = '';
  mostrar('info-arquivo', false);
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

/* --- Envio por endereço web (Fase 2) ------------------------------------ */
/* Não usa XHR nem barra de progresso, ao contrário do upload: quem baixa é o
   servidor, e o navegador não tem o que medir. O que ele mostra é que está
   trabalhando, porque o download acontece dentro da requisição. */
el('btn-enviar-url').addEventListener('click', async () => {
  const url = el('url-curso').value.trim();
  if (!url || !el('projeto').value) return;

  await renovarSePreciso();
  mostrar('erro-upload', false);
  el('btn-enviar-url').disabled = true;
  el('btn-enviar-url').textContent = 'Baixando…';

  try {
    /* Content-Type explícito: sem ele o fetch envia como text/plain e o
       FastAPI recusa com 422 antes de olhar o corpo. E `api()` devolve o
       Response, não o JSON — quem quer o corpo chama `.json()`. */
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
    revisaoAtual = resposta.revisao_id;
    iniciarProcessamento(resposta.revisao_id, url);
  } catch (erro) {
    /* A mensagem do servidor é escrita para o usuário ler — endereço interno
       recusado, página fora do ar, nada utilizável encontrado. Repassar é
       melhor que traduzir para um genérico. */
    falharUpload(erro.message || 'Não foi possível baixar o curso desse endereço.');
  } finally {
    el('btn-enviar-url').disabled = false;
    el('btn-enviar-url').textContent = 'Revisar';
    avaliarBotaoEnviar();
  }
});

el('url-curso').addEventListener('input', avaliarBotaoEnviar);

/* O escopo pedido, lido das caixas de "O que revisar". */
function escopoEscolhido() {
  return {
    texto: el('esc-texto').checked,
    telas: el('esc-telas').checked,
    parecer: el('esc-parecer').checked,
  };
}

/* Diz, em uma linha, o que vai acontecer com a escolha atual. Existe porque
   três caixas independentes produzem oito combinações, e algumas surpreendem:
   sem "Texto" não há ajuste para aplicar no arquivo, e "Telas" não faz nada
   num material que não traz capturas. Melhor dizer antes do que explicar o
   relatório vazio depois. */
function atualizarAvisoEscopo() {
  const e = escopoEscolhido();
  const aviso = el('esc-aviso');

  if (!e.texto && !e.telas && !e.parecer) {
    aviso.textContent = 'Escolha ao menos um. Sem nenhum deles não há o que revisar.';
    aviso.className = 'text-xs text-red-700 mt-3';
    return;
  }

  const partes = [];
  if (!e.texto) {
    partes.push('Sem a revisão de texto não haverá ajuste para aplicar no '
              + 'arquivo — o resultado será só um relatório.');
  }
  if (e.telas) {
    partes.push('A análise de telas não se aplica a PowerPoint, Word comum e '
              + 'legenda — não há tela para capturar, e nesses formatos ela é '
              + 'ignorada sem custo. Em curso publicado, telas que só aparecem '
              + 'depois de o aluno interagir não são capturadas.');
  }
  aviso.textContent = partes.join(' ');
  aviso.className = 'text-xs text-slate-600 mt-3';
}

['esc-texto', 'esc-telas', 'esc-parecer'].forEach((id) => {
  el(id).addEventListener('change', () => {
    atualizarAvisoEscopo();
    avaliarBotaoEnviar();
  });
});
atualizarAvisoEscopo();

function avaliarBotaoEnviar() {
  const temProjeto = !!el('projeto').value;
  const e = escopoEscolhido();
  // O servidor recusa com 400; barrar aqui evita a viagem e, principalmente,
  // evita subir 1 GB para receber a recusa no fim.
  const temEscopo = e.texto || e.telas || e.parecer;
  el('btn-enviar').disabled = !(arquivoEscolhido && temProjeto && temEscopo);
  el('btn-enviar-url').disabled =
    !(el('url-curso').value.trim() && temProjeto && temEscopo);
}

/* --- Envio com progresso ------------------------------------------------ */
el('btn-enviar').addEventListener('click', async () => {
  if (!arquivoEscolhido || !el('projeto').value) return;

  /* Renova ANTES de comecar. O upload nao passa por `api()` (usa XHR, veja
     abaixo) e e a operacao mais longa da tela: com 1 GB pode levar minutos,
     e um token perto do fim da validade morreria no meio da transferencia. */
  await renovarSePreciso();

  mostrar('erro-upload', false);
  mostrar('bloco-envio', true);
  el('btn-enviar').disabled = true;

  const escolha = escopoEscolhido();
  const dados = new FormData();
  dados.append('projeto_id', el('projeto').value);
  dados.append('arquivo', arquivoEscolhido);
  dados.append('revisar_texto', escolha.texto);
  dados.append('revisar_telas', escolha.telas);
  dados.append('revisar_parecer', escolha.parecer);

  /* XMLHttpRequest em vez de fetch: e a unica forma de obter o progresso do
     UPLOAD no navegador (fetch nao expõe upload.onprogress). O RF-005 exige
     exibir progresso, e com 1 GB isso pode levar minutos. */
  const xhr = new XMLHttpRequest();
  xhr.open('POST', API + '/api/v1/upload/scorm');
  xhr.setRequestHeader('Authorization', 'Bearer ' + pegarToken());

  xhr.upload.addEventListener('progress', (ev) => {
    if (!ev.lengthComputable) return;
    const pct = Math.round((ev.loaded / ev.total) * 100);
    el('pct-upload').textContent = pct + '%';
    el('barra-upload').style.width = pct + '%';
    // A largura do <div> nao chega ao leitor de tela; aria-valuenow, sim.
    el('barra-upload-trilho').setAttribute('aria-valuenow', String(pct));
  });

  xhr.addEventListener('load', () => {
    mostrar('bloco-envio', false);
    el('barra-upload').style.width = '0%';
    el('pct-upload').textContent = '0%';
    el('barra-upload-trilho').setAttribute('aria-valuenow', '0');
    el('btn-enviar').disabled = false;

    if (xhr.status === 401) return sair(true);

    if (xhr.status >= 200 && xhr.status < 300) {
      const resposta = JSON.parse(xhr.responseText);
      revisaoAtual = resposta.revisao_id;
      iniciarProcessamento(resposta.revisao_id, arquivoEscolhido.name);
      return;
    }

    let detalhe = 'Falha no envio (HTTP ' + xhr.status + ').';
    try { const j = JSON.parse(xhr.responseText); if (j.detail) detalhe = j.detail; } catch (_) {}
    falharUpload(detalhe);
  });

  xhr.addEventListener('error', () => {
    mostrar('bloco-envio', false);
    el('btn-enviar').disabled = false;
    falharUpload('Erro de rede durante o envio.');
  });

  xhr.send(dados);
});

/* =========================================================================
   Processamento · polling da barra de progresso
   ========================================================================= */
const ETAPAS = ['Na fila', 'Extraindo textos', 'Revisando com IA', 'Finalizando', 'Concluído'];

function irPara(idSecao) {
  ['tela-upload', 'tela-processando', 'tela-resultados'].forEach((s) => mostrar(s, s === idSecao));
}

/* --- Navegação entre Revisão e Cadastro (2026-08-01) --------------------
   `secaoAtualRevisao` lembra em que ponto do fluxo o usuário estava, para
   que ir ao Cadastro e voltar não jogue uma revisão em andamento de volta
   para a tela de upload. */
let secaoAtualRevisao = 'tela-upload';
let temAcessoCadastro = false;

function mostrarSecao(qual) {
  const cadastro = qual === 'cadastro' && temAcessoCadastro;

  if (!cadastro) {
    // Guarda onde o fluxo de revisão estava antes de sair dele.
    const visivel = ['tela-upload', 'tela-processando', 'tela-resultados']
      .find((s) => el(s) && !el(s).hidden);
    if (visivel) secaoAtualRevisao = visivel;
  }

  mostrar('painel-admin', cadastro);
  ['tela-upload', 'tela-processando', 'tela-resultados'].forEach((s) =>
    mostrar(s, !cadastro && s === secaoAtualRevisao));

  const ativo = 'bg-white/15 text-white font-medium';
  const inativo = 'text-white/70 hover:bg-white/10';
  el('nav-revisao').className = `text-sm rounded-lg px-3 py-1.5 transition ${cadastro ? inativo : ativo}`;
  el('nav-cadastro').className = `text-sm rounded-lg px-3 py-1.5 transition ${cadastro ? ativo : inativo}`;
  el('nav-revisao').setAttribute('aria-current', cadastro ? 'false' : 'page');
  el('nav-cadastro').setAttribute('aria-current', cadastro ? 'page' : 'false');
}

el('nav-revisao').addEventListener('click', () => mostrarSecao('revisao'));
el('nav-cadastro').addEventListener('click', () => mostrarSecao('cadastro'));

function desenharTrilha(etapaAtual, falhou) {
  el('trilha').innerHTML = ETAPAS.map((rotulo, i) => {
    let bola, texto;
    if (falhou && i === etapaAtual) {
      bola = '<span class="h-6 w-6 rounded-full bg-red-100 text-red-700 grid place-items-center text-xs font-bold">!</span>';
      texto = 'text-red-600 font-medium';
    } else if (i < etapaAtual) {
      bola = '<span class="h-6 w-6 rounded-full bg-emerald-100 text-emerald-700 grid place-items-center"><svg aria-hidden="true" class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="3"><path stroke-linecap="round" stroke-linejoin="round" d="m4.5 12.75 6 6 9-13.5"/></svg></span>';
      texto = 'text-slate-500';
    } else if (i === etapaAtual) {
      bola = '<span class="h-6 w-6 rounded-full bg-marca-900 text-white grid place-items-center text-xs font-semibold animate-pulse">' + (i + 1) + '</span>';
      texto = 'text-marca-900 font-semibold';
    } else {
      bola = '<span class="h-6 w-6 rounded-full bg-slate-200 text-slate-700 grid place-items-center text-xs">' + (i + 1) + '</span>';
      texto = 'text-slate-400';
    }
    return `<li class="flex items-center gap-3">${bola}<span class="text-sm ${texto}">${rotulo}</span></li>`;
  }).join('');
}

function pararPolling() {
  if (timerPolling) { clearInterval(timerPolling); timerPolling = null; }
}

function iniciarProcessamento(revisaoId, nomeArquivo) {
  el('proc-id').textContent = '#' + revisaoId;
  el('proc-arquivo').textContent = nomeArquivo;
  mostrar('erro-proc', false);
  mostrar('barra-proc', true);
  mostrar('btn-cancelar', true);
  mostrar('btn-voltar', false);
  desenharTrilha(0, false);
  irPara('tela-processando');

  consultarStatus(revisaoId);
  pararPolling();
  timerPolling = setInterval(() => consultarStatus(revisaoId), 3000);
}

async function consultarStatus(revisaoId) {
  try {
    const s = await apiJson('/api/v1/revisoes/' + revisaoId + '/status');
    const falhou = s.status === 'Falha';
    desenharTrilha(falhou ? 2 : s.etapa, falhou);

    // Detalhe fino: evita que a tela pareça travada durante os minutos em
    // que a IA analisa lote por lote num pacote grande.
    if (s.etapa_detalhe) {
      el('proc-detalhe').textContent = s.etapa_detalhe;
      mostrar('proc-detalhe', true);
    } else {
      mostrar('proc-detalhe', false);
    }

    /* ROB-4: aviso de "possivelmente travada". `textContent` e não innerHTML —
       é texto do servidor e não precisa virar marcação. Aparece e desaparece
       conforme o worker volta a dar sinal: um aviso que fica depois de a
       revisão voltar a andar ensina a ignorar avisos. */
    if (s.aviso_parada) {
      el('proc-parada').textContent = s.aviso_parada;
      mostrar('proc-parada', true);
    } else {
      mostrar('proc-parada', false);
    }

    if (!s.terminal) return;   // continua o polling

    pararPolling();
    mostrar('barra-proc', false);
    mostrar('proc-detalhe', false);
    mostrar('proc-parada', false);

    if (falhou) {
      /* `s.erro` é o motivo real, gravado pelo worker e já em português (ver
         `_marcar_falha` em tasks.py). O texto genérico ficou só para revisões
         anteriores a 2026-08-01, que falharam quando não havia onde gravar o
         motivo — antes disso a tela mandava o usuário "verificar o terminal do
         worker", um lugar a que quem usa o sistema não tem acesso. */
      el('erro-proc').textContent = s.erro
        || 'O processamento não foi concluído e o motivo não ficou registrado '
         + '(revisão anterior ao registro de motivo). O terminal do worker tem o detalhe.';
      mostrar('erro-proc', true);
      mostrar('btn-cancelar', false);
      mostrar('btn-voltar', true);
      return;
    }
    await carregarResultados(revisaoId, s);
  } catch (erro) {
    pararPolling();
    mostrar('barra-proc', false);
    el('erro-proc').textContent = erro.message;
    mostrar('erro-proc', true);
    mostrar('btn-cancelar', false);
    mostrar('btn-voltar', true);
  }
}

/* --- Cancelar revisão --------------------------------------------------- */
el('btn-cancelar').addEventListener('click', async () => {
  if (!revisaoAtual) return;
  if (!confirm('Cancelar esta revisão? O processamento em andamento será descartado.')) return;

  const botao = el('btn-cancelar');
  botao.disabled = true;
  botao.textContent = 'Cancelando…';
  try {
    await apiJson('/api/v1/revisoes/' + revisaoAtual + '/cancelar', { method: 'POST' });
    pararPolling();
    mostrar('barra-proc', false);
    mostrar('proc-detalhe', false);
    desenharTrilha(2, true);
    el('erro-proc').textContent = 'Revisão cancelada.';
    mostrar('erro-proc', true);
    mostrar('btn-voltar', true);
  } catch (erro) {
    alert('Não foi possível cancelar: ' + erro.message);
  } finally {
    botao.disabled = false;
    botao.textContent = 'Cancelar revisão';
    mostrar('btn-cancelar', false);
  }
});

el('btn-voltar').addEventListener('click', () => el('btn-nova').click());

/* =========================================================================
   TELA 3 · Resultados
   ========================================================================= */
const CORES_SEVERIDADE = {
  Alta:  'bg-red-100 text-red-700',
  Media: 'bg-amber-100 text-amber-700',
  Baixa: 'bg-slate-100 text-slate-600'
};
const CORES_STATUS = {
  Pendente:  'bg-slate-100 text-slate-600',
  Aceito:    'bg-emerald-100 text-emerald-700',
  Rejeitado: 'bg-red-100 text-red-700',
  Ignorado:  'bg-slate-200 text-slate-700'
};

async function carregarResultados(revisaoId, statusInfo) {
  revisaoAtual = revisaoId;
  const dados = await apiJson('/api/v1/revisoes/' + revisaoId + '/apontamentos');
  apontamentosCache = dados.apontamentos;
  const resumo = dados.resumo;

  const parcial = statusInfo && statusInfo.status === 'Concluido Parcial';
  /* "Parcial" tem DUAS causas, e dizer só uma delas engana. A mensagem antiga
     afirmava sempre "o pacote excedeu o limite", quando o caso mais comum na
     prática é o oposto: lotes que a IA não conseguiu revisar (provedor fora,
     modelo recusando, chave sem crédito). Num teste real isso apareceu como
     "excedeu o limite" num arquivo que gerava 6 lotes de um teto de 40 — e
     mandou o revisor procurar o problema no lugar errado.
     Com ZERO apontamentos, "excedeu o limite" é praticamente impossível:
     se parte foi analisada, teria vindo alguma coisa. */
  const nada = !resumo.total_apontamentos;
  const aviso = nada
    ? 'relatório parcial e SEM apontamentos: a revisão por IA não completou nenhum lote. '
      + 'Verifique o provedor configurado e o log do worker — não conclua que o material está correto.'
    : 'relatório parcial: parte do material não foi revisada (teto de análise atingido '
      + 'ou lote que a IA não completou). Veja o log do worker para saber qual dos dois.';
  el('res-subtitulo').innerHTML =
    esc(resumo.nome_arquivo_original) + ' · ' + resumo.total_apontamentos + ' apontamento(s)' +
    /* Custo da PROPRIA revisao (2026-09-06): quem enviou ve quanto custou. E
       o mesmo numero que o painel do Admin soma; o painel agregado segue
       restrito porque expoe nomes de arquivo de todos os clientes. "estimado"
       porque e a nossa conta pela tabela de precos, nao a fatura do fornecedor. */
    (statusInfo && statusInfo.custo_usd != null
      ? ' · custo estimado US$ ' + Number(statusInfo.custo_usd).toFixed(2)
      : '') +
    (parcial ? ' · <span class="text-amber-700 font-medium">' + esc(aviso) + '</span>' : '');

  desenharCobertura(statusInfo && statusInfo.cobertura);
  desenharParecer(statusInfo && statusInfo.parecer);

  // Cartoes de contagem
  const sev = resumo.por_severidade || {};
  el('cartoes').innerHTML = [
    ['Total',      resumo.total_apontamentos, 'text-marca-900'],
    ['Alta',       sev['Alta']  || 0,         'text-red-600'],
    ['Média',      sev['Media'] || 0,         'text-amber-600'],
    ['Baixa',      sev['Baixa'] || 0,         'text-slate-500']
  ].map(([rotulo, valor, cor]) => `
    <div class="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3">
      <p class="text-xs uppercase tracking-wide text-slate-500">${rotulo}</p>
      <p class="text-2xl font-semibold ${cor}">${valor}</p>
    </div>`).join('');

  // Filtro de categoria montado a partir do que realmente apareceu
  const categorias = Object.keys(resumo.por_categoria || {}).sort();
  el('f-categoria').innerHTML = '<option value="">Todas as categorias</option>' +
    categorias.map((c) => `<option value="${esc(c)}">${esc(c)} (${Number(resumo.por_categoria[c])})</option>`).join('');

  abaAtual = '';
  selecionados.clear();
  desenharAbas(resumo.por_aba);
  desenharTabela();
  // Se esta revisão já tiver um pacote gerado antes, o bloco reaparece com o
  // resumo e o botão de download — sem precisar gerar de novo.
  atualizarBlocoPacote(statusInfo);
  irPara('tela-resultados');
}

/* Escapa texto antes de inserir no HTML: o conteudo vem do SCORM do cliente,
   portanto e entrada nao confiavel. Sem isso, um trecho com "<script>" seria
   executado pelo navegador (XSS). */
function esc(texto) {
  return String(texto == null ? '' : texto)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/* Limite de linhas desenhadas de uma vez. Um pacote real pode gerar milhares
   de apontamentos, e montar tudo no DOM travaria o navegador. */
const MAX_LINHAS = 300;

function desenharTabela() {
  const fSev = el('f-severidade').value;
  const fCat = el('f-categoria').value;
  const fSta = el('f-status').value;
  const agrupar = el('f-agrupar').checked;

  let linhas = apontamentosCache.filter((a) =>
    (!abaAtual || a.aba === abaAtual) &&
    (!fSev || a.severidade === fSev) &&
    (!fCat || a.categoria === fCat) &&
    (!fSta || a.status === fSta)
  );

  /* Agrupamento: o mesmo erro em varias telas vira uma linha, com a contagem
     de ocorrencias. Feito no navegador sobre os dados ja carregados — o
     endpoint tambem sabe agrupar (agrupar=true), mas aqui o usuario alterna
     sem nova requisicao. */
  let ocorrenciasPorGrupo = null;
  if (agrupar) {
    ocorrenciasPorGrupo = {};
    const representantes = [];
    for (const a of linhas) {
      if (ocorrenciasPorGrupo[a.grupo_ocorrencia] === undefined) {
        ocorrenciasPorGrupo[a.grupo_ocorrencia] = 0;
        representantes.push(a);
      }
      ocorrenciasPorGrupo[a.grupo_ocorrencia]++;
    }
    linhas = representantes;
  }

  const total = apontamentosCache.length;
  const cortou = linhas.length > MAX_LINHAS;
  const visiveis = cortou ? linhas.slice(0, MAX_LINHAS) : linhas;

  el('contagem-tabela').textContent =
    (agrupar ? `${linhas.length} grupo(s) de ${total} apontamento(s)`
             : `${linhas.length} de ${total} apontamento(s)`) +
    (cortou ? ` · exibindo ${MAX_LINHAS}` : '');
  mostrar('tabela-vazia', linhas.length === 0);

  el('corpo-tabela').innerHTML = visiveis.map((a) => {
    const qtd = ocorrenciasPorGrupo ? ocorrenciasPorGrupo[a.grupo_ocorrencia] : 1;
    const marcaOcorrencias = qtd > 1
      ? `<span class="ml-1 text-[10px] rounded bg-slate-800 text-white px-1.5 py-0.5">${Number(qtd)}×</span>`
      : '';
    const marcaAuto = a.auto_aplicavel
      ? '<span class="ml-1 text-[10px] uppercase tracking-wide rounded bg-marca-100 text-marca-700 px-1.5 py-0.5">auto</span>'
      : '';
    /* P0.6 — achado que só UMA das passadas da revisão dupla encontrou.
       Sem esta marca, ele chega à triagem idêntico ao que as duas
       confirmaram. O servidor já o impede de ser aceito em lote; a marca é
       para o revisor SABER, e não descobrir pelo bloqueio.

       `null` não vira marca: significa "revisão de uma passada só, ou
       anterior à revisão dupla", e ali a pergunta não se aplica. */
    const marcaDivergente = a.passadas_que_acharam === 1
      ? '<span class="ml-1 text-[10px] uppercase tracking-wide rounded bg-amber-50 text-amber-800 px-1.5 py-0.5"'
        + ' title="Apenas uma das duas passadas da revisão encontrou este ajuste.">1 de 2</span>'
      : '';
    const marcaEscopo = a.escopo !== 'Texto'
      ? `<span class="ml-1 text-[10px] uppercase tracking-wide rounded bg-purple-100 text-purple-700 px-1.5 py-0.5">${esc(a.escopo)}</span>`
      : '';
    /* Botão, não <img>: 800 apontamentos × um print de 887 KB derrubariam o
       navegador antes de a tabela desenhar. A imagem é buscada só quando o
       revisor pede, e some da memória ao fechar. Sem print, nada aparece —
       PPTX, SRT e SCORM não trazem captura, e um ícone quebrado sugeriria
       que a imagem falhou em vez de nunca ter existido. */
    const botaoCaptura = a.captura_ref
      ? `<button class="ver-tela mt-1 text-xs text-marca-700 hover:underline"
                 data-ref="${esc(a.captura_ref)}"
                 data-apontamento="${Number(a.id)}"
                 data-tela="${esc(a.tela_rotulo || a.tela_estimada || '')}">ver a tela</button>`
      : '';
    /* Agrupado, um clique decide TODAS as ocorrências daquele texto — então a
       caixa carrega os ids do grupo inteiro, não só o do representante. Sem
       isso o revisor aceitaria uma linha e o pacote corrigiria uma tela de 30. */
    const ids = agrupar
      ? apontamentosCache.filter((x) => x.grupo_ocorrencia === a.grupo_ocorrencia).map((x) => x.id)
      : [a.id];
    const marcado = ids.every((id) => selecionados.has(id)) ? ' checked' : '';
    return `
      <tr class="hover:bg-slate-50/70 align-top">
        <td class="px-4 py-3">
          <input type="checkbox" class="sel rounded border-traco text-marca-700 focus:ring-marca-100"
                 data-ids="${ids.map(Number).join(',')}"${marcado}
                 aria-label="Selecionar apontamento em ${esc(a.arquivo)}">
        </td>
        <td class="px-4 py-3">
          <p class="font-medium text-slate-800">${esc(a.tela_rotulo || a.tela_estimada || '—')}${marcaOcorrencias}</p>
          <p class="text-xs text-slate-500">${esc(a.arquivo)}</p>
          <p class="text-xs text-slate-400">${esc(a.tipo_elemento || '')}</p>
          ${botaoCaptura}
        </td>
        <td class="px-4 py-3 whitespace-nowrap">
          <span class="text-xs font-medium rounded-full px-2 py-0.5 ${CORES_SEVERIDADE[a.severidade] || ''}">${esc(a.severidade)}</span>
          <p class="text-xs text-slate-600 mt-1">${esc(a.categoria)}${marcaEscopo}${marcaAuto}${marcaDivergente}</p>
        </td>
        <td class="px-4 py-3 max-w-md">
          <p class="text-slate-500 line-through decoration-red-400">${esc(a.trecho_original)}</p>
          <p class="text-emerald-700 font-medium">${esc(a.sugestao)}</p>
          ${a.data_edicao ? `<p class="text-xs text-marca-700 mt-1">texto reescrito por você · a IA sugeria: <span class="text-slate-500">${esc(a.sugestao_original)}</span></p>` : ''}
          <p class="text-xs text-slate-500 mt-1">${esc(a.justificativa)}</p>
          ${a.regra_origem ? `<p class="text-xs text-marca-700 mt-1">regra: ${esc(a.regra_origem)}</p>` : ''}
        </td>
        <td class="px-4 py-3 whitespace-nowrap">
          <span class="text-xs font-medium rounded-full px-2 py-0.5 ${CORES_STATUS[a.status] || ''}">${esc(a.status)}</span>
        </td>
        <td class="px-4 py-3 text-right whitespace-nowrap">
          <button data-id="${Number(a.id)}" data-acao="Aceito"
                  class="acao text-xs rounded-md border border-emerald-300 text-emerald-700 px-2 py-1 hover:bg-emerald-50">Aceitar</button>
          <button data-id="${Number(a.id)}" data-acao="Rejeitado"
                  class="acao text-xs rounded-md border border-red-300 text-red-700 px-2 py-1 hover:bg-red-50 ml-1">Rejeitar</button>
          <button data-id="${Number(a.id)}"
                  class="editar text-xs rounded-md border border-traco text-slate-700 px-2 py-1 hover:bg-slate-50 ml-1">Editar</button>
        </td>
      </tr>`;
  }).join('');

  document.querySelectorAll('#corpo-tabela .acao').forEach((botao) => {
    botao.addEventListener('click', () => triar(Number(botao.dataset.id), botao.dataset.acao));
  });
  document.querySelectorAll('#corpo-tabela .editar').forEach((botao) => {
    botao.addEventListener('click', () => editarSugestao(Number(botao.dataset.id)));
  });
  document.querySelectorAll('#corpo-tabela .ver-tela').forEach((botao) => {
    botao.addEventListener('click', () => verTela(
      botao.dataset.ref, botao.dataset.tela, botao.dataset.apontamento
    ));
  });
  document.querySelectorAll('#corpo-tabela .sel').forEach((caixa) => {
    caixa.addEventListener('change', () => {
      const ids = caixa.dataset.ids.split(',').map(Number);
      ids.forEach((id) => caixa.checked ? selecionados.add(id) : selecionados.delete(id));
      atualizarSelecao();
    });
  });
  atualizarSelecao();
}

/* =========================================================================
   Abas de aprovação e ação em massa (v1.3 §2)
   ========================================================================= */
const ABAS = [
  ['Objetiva',  'Ortografia e gramática'],
  ['Qualidade', 'Qualidade do texto'],
  ['Interface', 'Interface (DG)'],
  ['Visual',    'Visual']
];

let abaAtual = '';                    // '' = todas
const selecionados = new Set();

function desenharAbas(porAba) {
  const totalPendentes = Object.values(porAba || {})
    .reduce((s, v) => s + (v.pendentes || 0), 0);

  const botao = (valor, rotulo, pendentes, total) => {
    const ativa = abaAtual === valor;
    const classes = ativa
      ? 'bg-white border-slate-200 text-marca-900 font-semibold'
      : 'bg-transparent border-transparent text-slate-600 hover:bg-white/70';
    /* O número no rótulo é o de PENDENTES, não o total: é o trabalho que
       resta. O total não muda conforme o revisor decide, e por isso não
       informa nada sobre progresso. */
    const selo = pendentes > 0
      ? `<span class="ml-1 text-[10px] rounded-full bg-marca-900 text-white px-1.5 py-0.5">${Number(pendentes)}</span>`
      : (total > 0
          ? '<span class="ml-1 text-[10px] rounded-full bg-emerald-100 text-emerald-700 px-1.5 py-0.5">ok</span>'
          : '');
    return `<button role="tab" aria-selected="${ativa}" data-aba="${valor}"
              class="aba rounded-t-lg border px-3 py-2 text-sm transition ${classes}">
              ${esc(rotulo)}${selo}</button>`;
  };

  // "Todas" primeiro; depois só as abas que têm conteúdo — uma aba vazia
  // ocuparia espaço e sugeriria trabalho que não existe.
  const html = [botao('', 'Todas', totalPendentes, apontamentosCache.length)]
    .concat(ABAS
      .filter(([valor]) => (porAba || {})[valor])
      .map(([valor, rotulo]) => {
        const c = porAba[valor];
        return botao(valor, rotulo, c.pendentes || 0, c.total || 0);
      }));

  el('abas').innerHTML = html.join('');
  document.querySelectorAll('#abas .aba').forEach((b) => {
    b.addEventListener('click', () => {
      abaAtual = b.dataset.aba;
      // Troca de aba limpa a seleção: manter itens marcados fora da vista
      // faria o revisor aplicar em massa sobre o que não está enxergando.
      selecionados.clear();
      desenharAbas(porAba);
      desenharTabela();
    });
  });
}

function atualizarSelecao() {
  const n = selecionados.size;
  el('sel-contagem').textContent = n ? `${n} selecionado(s)` : '';
  el('btn-massa-aceitar').disabled = n === 0;
  el('btn-massa-rejeitar').disabled = n === 0;

  // A caixa "selecionar visíveis" reflete o estado real das linhas na tela.
  const caixas = Array.from(document.querySelectorAll('#corpo-tabela .sel'));
  el('sel-todos').checked = caixas.length > 0 && caixas.every((c) => c.checked);
}

el('sel-todos').addEventListener('change', () => {
  const marcar = el('sel-todos').checked;
  document.querySelectorAll('#corpo-tabela .sel').forEach((caixa) => {
    caixa.checked = marcar;
    caixa.dataset.ids.split(',').map(Number).forEach(
      (id) => marcar ? selecionados.add(id) : selecionados.delete(id)
    );
  });
  atualizarSelecao();
});

async function triarEmMassa(novoStatus) {
  const ids = Array.from(selecionados);
  if (!ids.length) return;

  const aceitar = novoStatus === 'Aceito';
  const botao = el(aceitar ? 'btn-massa-aceitar' : 'btn-massa-rejeitar');
  const rotulo = botao.textContent;
  botao.disabled = true;
  botao.textContent = 'Salvando…';

  try {
    const r = await apiJson('/api/v1/revisoes/' + revisaoAtual + '/triagem', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids: ids, status: novoStatus })
    });
    // O servidor pode ter recusado parte do lote (P0.1). O cache local só
    // pode marcar o que ele DE FATO mudou — antes desta correção a tela
    // mostrava "Aceito" em itens que o servidor deixou pendentes, e o revisor
    // só descobriria ao gerar o pacote e não achar o ajuste lá.
    /* `itens_bloqueados` e uma AMOSTRA (o servidor a corta em 50 para a tela
       nao virar despejo). Deduzir "aceito = selecionado e nao listado" a partir
       de uma amostra marcou 144 itens como Aceito que o servidor deixou
       Pendente — a tela mostrou "98 de 178 aprovados" com 85 aceitos de
       verdade (2026-09-07, primeira revisao real no servidor). A fonte da
       verdade e `ids_alterados`: os ids que o servidor DE FATO mudou. */
    const alvo = Array.isArray(r.ids_alterados)
      ? new Set(r.ids_alterados)
      : new Set();  // servidor antigo sem o campo: nao marca nada; recarrega abaixo
    apontamentosCache.forEach((a) => { if (alvo.has(a.id)) a.status = novoStatus; });
    if (!Array.isArray(r.ids_alterados)) await carregarApontamentos(revisaoAtual);
    selecionados.clear();
    desenharTabela();
    await recarregarResumoAbas();
    atualizarBlocoPacote();
    mostrarAvisoDeMassa(r);
    if (r.ignorados) {
      console.warn(r.ignorados + ' id(s) ignorados por não pertencerem à revisão.');
    }
  } catch (erro) {
    alert('Não foi possível salvar as decisões: ' + erro.message);
  } finally {
    botao.disabled = false;
    botao.textContent = rotulo;
  }
}

/* P0.1 — por que alguns não foram aceitos.

   A resposta do servidor traz o NÚMERO exato de bloqueados e uma amostra dos
   motivos (a lista é truncada em 50; a contagem não). O texto é do servidor:
   é a mesma política que decide o que vai para o arquivo do cliente, e ter uma
   segunda redação aqui faria a tela explicar uma regra diferente da aplicada.

   Isso não é erro — é a diferença entre "aceito em lote" e "julgado". A
   distinção nasceu do MED-2: a revisão #33 tem 210 aceitos e 4 registros de
   triagem, ou seja, 210 decisões saídas de ~4 cliques. */
function mostrarAvisoDeMassa(resposta) {
  const caixa = el('aviso-massa');
  if (!caixa) return;
  const n = resposta.bloqueados || 0;
  if (!n) {
    caixa.textContent = '';
    mostrar('aviso-massa', false);
    return;
  }

  const motivos = [];
  (resposta.itens_bloqueados || []).forEach((item) => {
    if (item.motivo && motivos.indexOf(item.motivo) === -1) {
      motivos.push(item.motivo);
    }
  });

  caixa.textContent = '';
  const titulo = document.createElement('p');
  titulo.className = 'font-medium';
  titulo.textContent = n === 1
    ? '1 apontamento não foi aceito em lote e continua aguardando sua decisão.'
    : n + ' apontamentos não foram aceitos em lote e continuam aguardando sua '
      + 'decisão.';
  caixa.appendChild(titulo);

  const lista = document.createElement('ul');
  lista.className = 'list-disc ml-5 mt-1';
  motivos.slice(0, 4).forEach((motivo) => {
    const li = document.createElement('li');
    // textContent, não innerHTML: o motivo vem do servidor, mas pode conter o
    // TRECHO do material do cliente. É a regra do A.1.
    li.textContent = motivo;
    lista.appendChild(li);
  });
  caixa.appendChild(lista);

  const rodape = document.createElement('p');
  rodape.className = 'mt-1';
  rodape.textContent = 'Abra cada um, confira o trecho e decida individualmente '
    + '— aceitar em lote alcança apenas correções com substituição definida '
    + 'por regra, não por julgamento.';
  caixa.appendChild(rodape);

  mostrar('aviso-massa', true);
}

el('btn-massa-aceitar').addEventListener('click', () => triarEmMassa('Aceito'));
el('btn-massa-rejeitar').addEventListener('click', () => triarEmMassa('Rejeitado'));

/* As contagens das abas vêm do servidor, para tela e planilha agruparem igual.
   Recalculá-las no navegador duplicaria a regra e as duas divergiriam. */
async function recarregarResumoAbas() {
  try {
    const dados = await apiJson(
      '/api/v1/revisoes/' + revisaoAtual + '/apontamentos?limite=1'
    );
    desenharAbas(dados.resumo.por_aba);
  } catch (_) {
    /* Falha aqui só deixa os números das abas velhos; não vale interromper. */
  }
}

['f-severidade', 'f-categoria', 'f-status', 'f-agrupar'].forEach((id) =>
  el(id).addEventListener('change', desenharTabela)
);

/* --- Triagem (RF-016) --------------------------------------------------- */
async function triar(apontamentoId, novoStatus) {
  try {
    const atualizado = await apiJson('/api/v1/apontamentos/' + apontamentoId, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: novoStatus, observacao_revisor: null })
    });
    // Atualiza apenas o item alterado, sem recarregar a lista inteira.
    const i = apontamentosCache.findIndex((a) => a.id === apontamentoId);
    if (i >= 0) apontamentosCache[i] = atualizado;
    desenharTabela();
    // A quantidade de aprovados mudou: as contagens das abas e o bloco do
    // pacote precisam refletir isso.
    recarregarResumoAbas();
    atualizarBlocoPacote();
  } catch (erro) {
    alert('Não foi possível salvar a decisão: ' + erro.message);
  }
}

/* Edição manual do ajuste (RF-035b).

   Por que isto muda o resultado, e não só o texto: um apontamento SUBJETIVO
   não é aplicado automaticamente porque não se confia no julgamento de redação
   da IA. Quando o revisor escreve o texto com as próprias mãos, esse motivo
   deixa de existir — e o ajuste passa a entrar no pacote. As outras barreiras
   (visual, JavaScript, sem âncora) continuam de pé: elas não são sobre a
   redação, são sobre haver um lugar seguro para escrever. */
async function editarSugestao(apontamentoId) {
  const atual = apontamentosCache.find((a) => a.id === apontamentoId);
  if (!atual) return;

  const novo = window.prompt(
    `Texto que vai substituir "${atual.trecho_original}" no pacote:`,
    atual.sugestao
  );
  if (novo === null) return;
  if (!novo.trim()) {
    alert('O texto não pode ficar vazio. Para não aplicar nada, rejeite o apontamento.');
    return;
  }
  if (novo.trim() === atual.sugestao) return;

  try {
    /* Editar já aceita: quem reescreveu o texto está dizendo que quer ESTE
       ajuste no pacote. Pedir dois cliques para a mesma decisão só criaria a
       chance de esquecer o segundo. */
    const atualizado = await apiJson('/api/v1/apontamentos/' + apontamentoId, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        status: 'Aceito',
        observacao_revisor: atual.observacao_revisor || null,
        sugestao: novo.trim()
      })
    });
    const i = apontamentosCache.findIndex((a) => a.id === apontamentoId);
    if (i >= 0) apontamentosCache[i] = atualizado;
    desenharTabela();
    recarregarResumoAbas();
    atualizarBlocoPacote();
  } catch (erro) {
    alert('Não foi possível salvar o texto: ' + erro.message);
  }
}

/* =========================================================================
   Pacote SCORM revisado (RF-035)

   Fluxo invertido da v1.3: o sistema nunca corrige sozinho. O revisor aceita
   os ajustes que quer, e SO ENTAO pede a geração.
   ========================================================================= */
let pollPacote = null;

/* Conta os aceitos, separando o que o sistema sabe escrever do que exige mão
   humana. É a mesma regra do servidor (`auto_aplicavel`), e por isso o botão
   nunca oferece uma ação que o backend recusaria com 422. */
function contarAprovados() {
  const aceitos = apontamentosCache.filter((a) => a.status === 'Aceito');
  return {
    aceitos: aceitos.length,
    aplicaveis: aceitos.filter((a) => a.auto_aplicavel).length,
    manuais: aceitos.filter((a) => !a.auto_aplicavel)
  };
}

function atualizarBlocoPacote(statusInfo) {
  const { aceitos, aplicaveis, manuais } = contarAprovados();
  const prontoAntes = statusInfo && statusInfo.pacote_pronto;

  // Sem nada aceito, o bloco inteiro fica fora da tela: oferecer "gerar" antes
  // de haver o que aplicar só produziria um erro.
  if (aceitos === 0 && !prontoAntes) {
    mostrar('bloco-pacote', false);
    return;
  }
  mostrar('bloco-pacote', true);

  el('btn-gerar-pacote').disabled = aplicaveis === 0;

  let texto;
  if (aplicaveis === 0) {
    texto = `${aceitos} ajuste(s) aprovado(s), mas nenhum pode ser aplicado automaticamente.`;
  } else {
    texto = `${aplicaveis} de ${aceitos} ajuste(s) aprovado(s) podem ser escritos no pacote.`;
  }
  el('pacote-texto').textContent = texto;

  // Lista os que exigem correção manual, AGRUPADOS por motivo (2026-09-07):
  // na primeira revisão real no servidor a lista tinha um item por ocorrência,
  // o mesmo motivo repetido dezenas de vezes, e o responsável pediu para poder
  // minimizá-la. Um grupo por motivo, com a contagem e os trechos; começa
  // recolhida e abre por clique.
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
        .map((t) => `<li class="text-xs text-slate-500">· ${esc(t.slice(0, 80))}</li>`)
        .join('');
      return `<li><span class="font-medium">${Number(trechos.length)} ajuste(s)</span> — ${esc(motivo)}`
        + (itensRecusa ? `<ul class="mt-1 space-y-1">${itensRecusa}</ul>` : '')
        + `</li>`;
    }).join('');
    el('pacote-recusas-toggle').textContent = recolhida
      ? `mostrar os ${Number(manuais.length)} itens`
      : 'recolher';
    mostrar('pacote-recusas', true);
  } else {
    mostrar('pacote-recusas', false);
  }

  mostrar('btn-baixar-pacote', Boolean(prontoAntes));
  if (statusInfo && statusInfo.resumo_aplicacao) {
    mostrarResumoAplicacao(statusInfo.resumo_aplicacao);
  }
  sincronizarRodapePacote();
}

/* O rodapé é um espelho do bloco do topo, nunca uma segunda fonte de verdade.
   Copiar o ESTADO (e não recalculá-lo) é o que garante que os dois não possam
   divergir: um botão habilitado embaixo e desabilitado em cima seria pior que
   não ter o botão embaixo. */
function sincronizarRodapePacote() {
  const visivel = !el('bloco-pacote').hidden;
  mostrar('rodape-pacote', visivel);
  if (!visivel) return;

  el('btn-gerar-pacote-rodape').disabled = el('btn-gerar-pacote').disabled;
  el('btn-gerar-pacote-rodape').textContent = el('btn-gerar-pacote').textContent;
  el('rodape-pacote-texto').textContent = el('pacote-texto').textContent;
  mostrar('btn-baixar-pacote-rodape', !el('btn-baixar-pacote').hidden);
}

el('btn-topo').addEventListener('click', () => {
  el('tela-resultados').scrollIntoView({ behavior: 'smooth', block: 'start' });
});

/* Traduz o motivo TÉCNICO da recusa para algo que o revisor possa usar.
   O texto cru ("Conteudo divergente em 10170:10315: esperado 'Cada um…',
   encontrado '>Cada um…'") é a informação certa para o log e a errada para a
   tela: ele descreve o sintoma em coordenadas de arquivo, sem dizer o que
   fazer. Agrupa por CAUSA, e não repete o mesmo motivo por apontamento. */
function resumirMotivo(motivo) {
  const m = String(motivo);
  if (m.includes('Conteudo divergente') || m.includes('Conteúdo divergente')) {
    return 'O texto no arquivo não é mais o mesmo que foi analisado. '
         + 'Costuma acontecer quando o material foi editado depois da revisão — '
         + 'gere uma revisão nova a partir do arquivo atual.';
  }
  if (m.includes('ancora') || m.includes('âncora')) {
    return 'O sistema não conseguiu localizar com segurança onde escrever este '
         + 'trecho. O ajuste está no relatório e pode ser aplicado à mão.';
  }
  if (m.includes('subjetivo')) {
    return 'Ajuste subjetivo: precisa de decisão sua sobre a redação. '
         + 'Edite a sugestão na lista acima para aplicá-lo.';
  }
  if (m.includes('visual')) {
    return 'Apontamento visual: corrigir exige mexer no layout, não no texto.';
  }
  if (m.includes('JavaScript') || m.includes('chave de objeto')) {
    return 'O texto está em código do curso; reescrevê-lo poderia quebrar o '
         + 'funcionamento. Ajuste à mão se for necessário.';
  }
  if (m.includes('validacao') || m.includes('validação')) {
    return 'O arquivo ficaria inválido com este ajuste, então nada foi gravado '
         + 'nele — o material original está intacto.';
  }
  return m;
}

/* --- Parecer andragógico ------------------------------------------------ */
/* Cores por situação. "Não avaliado" tem visual próprio (cinza, não verde):
   um critério que a IA não respondeu não pode parecer aprovado. */
const CORES_SITUACAO = {
  'Atende':               'bg-emerald-50 text-emerald-800 border-emerald-200',
  'Atende parcialmente':  'bg-amber-50 text-amber-800 border-amber-200',
  'Nao atende':           'bg-red-50 text-red-800 border-red-200',
  'Nao se aplica':        'bg-slate-50 text-slate-600 border-slate-200',
  'Nao avaliado':         'bg-slate-50 text-slate-500 border-slate-200',
};

/* O backend grava sem acento (o schema da IA usa valores ASCII para não
   depender de acentuação do modelo); a tela mostra em português correto. */
const ROTULO_SITUACAO = {
  'Nao atende': 'Não atende',
  'Nao se aplica': 'Não se aplica',
  'Nao avaliado': 'Não avaliado',
};

/* --- Print da tela do apontamento --------------------------------------
   Uma imagem por vez, buscada sob demanda e liberada ao fechar. O endereço
   `blob:` só existe enquanto o modal está aberto — deixá-lo vivo manteria
   887 KB por tela na memória do navegador até a página recarregar. */
let urlTelaAberta = null;

/* Quem abriu o modal. Guardado para devolver o foco no fechamento (WCAG 2.4.3):
   sem isso o foco cai no <body> e quem navega por teclado recomeça do topo da
   página, tabulando de novo até a linha em que estava — numa tabela de 800
   apontamentos, a cada print aberto. */
let focoAntesDoModal = null;

/* Controles focáveis DENTRO do modal, na ordem do documento.
   Recalculado a cada uso porque a lista muda: os botões de decisão de cada
   apontamento são montados por `desenharItensDaTela`. */
function focaveisDoModal() {
  const modal = el('modal-tela');
  return [].slice.call(modal.querySelectorAll(
    'a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])'
  )).filter((e) => !e.disabled && e.getClientRects().length > 0);
}

function fecharTela() {
  if (urlTelaAberta) { URL.revokeObjectURL(urlTelaAberta); urlTelaAberta = null; }
  telaAberta = null;
  mostrar('modal-tela', false);
  // A tabela por trás pode ter ficado desatualizada: decisões tomadas dentro
  // do print mudaram o status daqueles apontamentos.
  desenharTabela();
  atualizarBlocoPacote();

  /* O foco volta para o botão que abriu — DEPOIS de `desenharTabela`, que
     reconstrói as linhas e destruiria o elemento guardado. Por isso a volta é
     por `id` do apontamento, e não pela referência ao nó antigo. */
  if (focoAntesDoModal) {
    const alvo = document.querySelector(
      '#corpo-tabela .ver-tela[data-apontamento="' + focoAntesDoModal + '"]'
    );
    if (alvo) alvo.focus();
    focoAntesDoModal = null;
  }
}

/* Guarda qual tela está aberta, para redesenhar a lista sem refazer a busca
   da imagem quando o revisor decide um apontamento ali dentro. */
let telaAberta = null;

/* Os apontamentos daquela tela, com os mesmos botões da tabela.
   O print diz ONDE; sem isto não diria O QUÊ, e o revisor teria de fechar,
   procurar a linha na tabela e voltar — a cada apontamento. */
function desenharItensDaTela() {
  const lista = el('modal-tela-itens');
  lista.innerHTML = '';
  if (!telaAberta) return;

  const daTela = apontamentosCache.filter((a) => a.captura_ref === telaAberta.ref);
  el('modal-tela-contagem').textContent = `· ${daTela.length}`;

  if (!daTela.length) {
    lista.innerHTML =
      '<li class="text-sm text-slate-500">Nenhum apontamento nesta tela.</li>';
    return;
  }

  daTela.forEach((a) => {
    const li = document.createElement('li');
    li.className = 'rounded-lg border border-slate-200 px-3 py-2';

    const corpo = document.createElement('div');
    corpo.className = 'text-sm';
    const orig = document.createElement('p');
    orig.className = 'text-slate-500 line-through decoration-red-400';
    orig.textContent = a.trecho_original;
    const sug = document.createElement('p');
    sug.className = 'text-emerald-700 font-medium';
    sug.textContent = a.sugestao;
    const just = document.createElement('p');
    just.className = 'text-xs text-slate-500 mt-1';
    just.textContent = a.justificativa;
    corpo.append(orig, sug, just);

    const rodape = document.createElement('div');
    rodape.className = 'flex flex-wrap items-center gap-2 mt-2';
    const estado = document.createElement('span');
    estado.className =
      `text-xs font-medium rounded-full px-2 py-0.5 ${CORES_STATUS[a.status] || ''}`;
    estado.textContent = a.status;
    rodape.appendChild(estado);

    /* Classes escritas por extenso, não montadas com `border-${cor}-300`: o
       gerador de CSS varre o HTML procurando nomes de classe literais, e uma
       classe montada em tempo de execução não seria gerada — o botão sairia
       sem estilo, em produção, sem nada acusar. */
    [
      ['Aceitar', 'Aceito',
       'text-xs rounded-md border border-emerald-300 text-emerald-700 px-2 py-1 hover:bg-emerald-50'],
      ['Rejeitar', 'Rejeitado',
       'text-xs rounded-md border border-red-300 text-red-700 px-2 py-1 hover:bg-red-50'],
    ].forEach(([rotulo, novo, classes]) => {
      const b = document.createElement('button');
      b.className = classes;
      b.textContent = rotulo;
      b.addEventListener('click', async () => {
        await triar(a.id, novo);
        desenharItensDaTela();   // reflete a decisão sem fechar o print
      });
      rodape.appendChild(b);
    });

    li.append(corpo, rodape);
    lista.appendChild(li);
  });
}

async function verTela(ref, rotulo, apontamentoId) {
  if (!ref) return;
  telaAberta = { ref, rotulo };
  focoAntesDoModal = apontamentoId || null;
  el('modal-tela-titulo').textContent = rotulo || 'Tela do apontamento';
  el('modal-tela-erro').hidden = true;
  el('modal-tela-img').removeAttribute('src');
  desenharItensDaTela();
  mostrar('modal-tela', true);

  /* O foco entra no modal (WCAG 2.4.3). Sem isto ele fica no botão da tabela,
     ATRÁS do fundo escuro: quem navega por teclado continua tabulando pelas
     linhas invisíveis embaixo do modal, sem nenhum sinal de que a tela mudou.
     Achado da medição com navegador em 2026-08-04.

     O "Fechar" é o alvo, e não a imagem: é a única ação sempre presente (a
     lista de apontamentos varia) e é a que a pessoa mais provavelmente quer. */
  el('modal-tela-fechar').focus();

  try {
    /* Mesmo motivo do XLSX e do pacote: `<img src>` é uma navegação do
       navegador e NÃO envia o cabeçalho Authorization — o endpoint
       responderia 401. Busca-se com o token e vira blob. */
    const resposta = await api(
      '/api/v1/revisoes/' + revisaoAtual + '/captura?ref=' + encodeURIComponent(ref)
    );
    if (!resposta.ok) {
      /* 404 aqui quase sempre significa "o material original já foi apagado
         pela retenção", não defeito. O apontamento continua válido. */
      el('modal-tela-erro').textContent = resposta.status === 404
        ? 'A imagem desta tela não está mais disponível — o material original '
          + 'já passou do prazo de retenção. O apontamento continua válido.'
        : 'Não foi possível carregar a tela (erro ' + resposta.status + ').';
      el('modal-tela-erro').hidden = false;
      return;
    }
    const blob = await resposta.blob();
    urlTelaAberta = URL.createObjectURL(blob);
    el('modal-tela-img').src = urlTelaAberta;
  } catch (erro) {
    el('modal-tela-erro').textContent = 'Não foi possível carregar a tela: ' + erro.message;
    el('modal-tela-erro').hidden = false;
  }
}

el('modal-tela-fechar').addEventListener('click', fecharTela);
el('modal-tela').addEventListener('click', (ev) => {
  // Clique no fundo escuro fecha; clique na imagem, não.
  if (ev.target === el('modal-tela')) fecharTela();
});
document.addEventListener('keydown', (ev) => {
  if (el('modal-tela').hidden) return;

  if (ev.key === 'Escape') { fecharTela(); return; }

  /* Foco preso enquanto o modal está aberto (WCAG 2.4.3). O que acontecia
     antes, medido em 2026-08-04: a partir do último controle do modal o Tab
     seguia para os botões "Aceitar"/"Rejeitar"/"Editar" da tabela — que estão
     atrás do fundo escuro. A pessoa decidia um apontamento que não estava
     vendo, ou ficava perdida sem entender por que nada responde.

     `aria-modal="true"` já está na marcação e resolve isso para o leitor de
     tela em modo virtual; ele NÃO prende o Tab do navegador, que é outra coisa.
     Daí as duas medidas juntas.

     A ordem é lida do DOM a cada Tab, e não guardada: os botões de decisão de
     cada apontamento são recriados por `desenharItensDaTela` quando o revisor
     decide dentro do print, e uma lista guardada apontaria para nós mortos. */
  if (ev.key !== 'Tab') return;
  const focaveis = focaveisDoModal();
  if (!focaveis.length) return;
  const primeiro = focaveis[0];
  const ultimo = focaveis[focaveis.length - 1];
  const atual = document.activeElement;

  if (!el('modal-tela').contains(atual)) {
    /* O foco escapou (clique no fundo, ou estado que o modal não conhece):
       traz de volta em vez de deixar circular pela página de baixo. */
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

/* --- O que foi e o que não foi revisado --------------------------------- */
function desenharCobertura(cobertura) {
  /* Ausente = revisão antiga ou ainda em andamento. Some a seção: um quadro de
     cobertura vazio afirmaria "nada foi revisado", que é pior que não dizer. */
  if (!cobertura || !Array.isArray(cobertura.revisado)) {
    mostrar('bloco-cobertura', false);
    return;
  }

  el('cobertura-formato').textContent = cobertura.formato ? `· ${cobertura.formato}` : '';

  const item = (texto) => {
    const li = document.createElement('li');
    li.className = 'flex gap-1.5';
    const marca = document.createElement('span');
    marca.setAttribute('aria-hidden', 'true');
    marca.className = 'shrink-0';
    marca.textContent = '·';
    const corpo = document.createElement('span');
    corpo.textContent = texto;
    li.append(marca, corpo);
    return li;
  };

  const preencher = (id, itens) => {
    const ul = el(id);
    ul.innerHTML = '';
    (itens || []).forEach((t) => ul.appendChild(item(t)));
    if (!itens || !itens.length) ul.appendChild(item('—'));
  };
  preencher('cobertura-sim', cobertura.revisado);
  preencher('cobertura-nao', cobertura.nao_revisado);

  if (cobertura.onde_o_ajuste_entra) {
    el('cobertura-onde').textContent =
      'Onde o ajuste entra: ' + cobertura.onde_o_ajuste_entra;
    mostrar('cobertura-onde', true);
  } else {
    mostrar('cobertura-onde', false);
  }

  if (cobertura.aviso_visual) {
    el('cobertura-aviso-visual').textContent = cobertura.aviso_visual;
    mostrar('cobertura-aviso-visual', true);
  } else {
    mostrar('cobertura-aviso-visual', false);
  }

  mostrar('bloco-cobertura', true);
}

el('btn-cobertura').addEventListener('click', () => {
  const corpo = el('cobertura-corpo');
  const oculto = corpo.hasAttribute('hidden');
  mostrar('cobertura-corpo', oculto);
  el('btn-cobertura').textContent = oculto ? 'ocultar' : 'mostrar';
});

function desenharParecer(parecer) {
  /* Ausente = não gerado (revisão antiga ou parecer desligado). Some a seção
     em vez de mostrar "nada a apontar", que seria uma afirmação falsa. */
  if (!parecer || !Array.isArray(parecer.avaliacoes) || !parecer.avaliacoes.length) {
    mostrar('bloco-parecer', false);
    return;
  }

  el('parecer-sintese').textContent = parecer.sintese || '';

  mostrar('parecer-truncado', !!parecer.material_truncado);
  if (parecer.material_truncado) {
    el('parecer-truncado').textContent =
      'O material excedeu o limite de análise e o parecer avaliou apenas o início dele. '
      + 'Não leia este parecer como avaliação do curso completo.';
  }

  /* Agrupado por bloco (andragogia / engajamento) para o revisor ler por tema
     em vez de percorrer 13 itens soltos. */
  const porBloco = new Map();
  parecer.avaliacoes.forEach((a) => {
    if (!porBloco.has(a.bloco)) porBloco.set(a.bloco, []);
    porBloco.get(a.bloco).push(a);
  });

  const partes = [];
  porBloco.forEach((itens, bloco) => {
    partes.push(`<p class="text-xs font-semibold uppercase tracking-wide text-slate-500 mt-4 mb-1">${esc(bloco)}</p>`);
    itens.forEach((a) => {
      const cor = CORES_SITUACAO[a.situacao] || CORES_SITUACAO['Nao avaliado'];
      const rotulo = ROTULO_SITUACAO[a.situacao] || a.situacao;
      // A evidencia nao leva cor de borda: border-color nasce em currentColor,
      // entao a barra sai na cor da propria situacao (verde/ambar/vermelho) sem
      // precisar de utilitario de opacidade no gerador de CSS.
      // (Este comentario ja morou dentro do template abaixo, com crases em
      //  volta dos nomes de propriedade — a crase FECHAVA o template literal e
      //  derrubava o script inteiro, inclusive o listener do login.)
      partes.push(`
        <div class="rounded-lg border ${cor} px-3 py-2">
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <span class="font-medium text-sm">${esc(a.titulo)}</span>
            <span class="text-xs font-semibold">${esc(rotulo)}</span>
          </div>
          <p class="text-xs opacity-80 mt-0.5">${esc(a.pergunta)}</p>
          ${a.evidencia ? `<p class="text-sm mt-2 border-l-2 pl-2 italic">${esc(a.evidencia)}</p>` : ''}
          ${a.observacao ? `<p class="text-sm mt-1">${esc(a.observacao)}</p>` : ''}
          ${a.recomendacao ? `<p class="text-sm mt-1"><strong>Recomendação:</strong> ${esc(a.recomendacao)}</p>` : ''}
        </div>`);
    });
  });

  el('parecer-itens').innerHTML = partes.join('');
  mostrar('bloco-parecer', true);
}

el('btn-parecer').addEventListener('click', () => {
  const itens = el('parecer-itens');
  const oculto = itens.hasAttribute('hidden');
  mostrar('parecer-itens', oculto);
  mostrar('parecer-sintese', oculto);
  el('btn-parecer').textContent = oculto ? 'ocultar' : 'mostrar';
});

function mostrarResumoAplicacao(resumo) {
  if (resumo.erro) {
    /* O erro traz os motivos concatenados; mostra a causa em linguagem de
       revisor e guarda o texto técnico no title, para quem for investigar. */
    const caixa = el('pacote-texto');
    caixa.textContent = 'Nenhum ajuste pôde ser aplicado. ' + resumirMotivo(resumo.erro);
    caixa.title = resumo.erro;
    return;
  }
  if (typeof resumo.aplicados !== 'number') return;

  const mb = (resumo.tamanho_bytes / 1048576).toFixed(1);
  el('pacote-texto').textContent =
    `Pacote gerado: ${resumo.aplicados} de ${resumo.aprovados} ajuste(s) aplicado(s)`
    + ` em ${resumo.arquivos_alterados} arquivo(s) · ${mb} MB`;

  if (resumo.recusados > 0 && Array.isArray(resumo.motivos) && resumo.motivos.length) {
    /* Set: o mesmo motivo repetido 40 vezes vira uma linha. */
    const unicos = [...new Set(resumo.motivos.map(resumirMotivo))];
    el('pacote-motivos').innerHTML = unicos
      .map((m) => `<li>· ${esc(m)}</li>`).join('');
    mostrar('pacote-recusas', true);
  }
  sincronizarRodapePacote();
}

/* Recolher/mostrar a lista de "não aplicados" (2026-09-07). O estado vive num
   data-attribute do bloco, e o redesenho (atualizarBlocoPacote) o respeita. */
el('pacote-recusas-toggle').addEventListener('click', () => {
  const bloco = el('pacote-recusas');
  bloco.dataset.aberta = bloco.dataset.aberta === '1' ? '0' : '1';
  atualizarBlocoPacote();
});

/* Os botões do rodapé não repetem a lógica: eles acionam os do topo. Duplicar
   a chamada da API daria dois caminhos para gerar o mesmo pacote, e o dia em
   que um deles mudasse o outro continuaria com o comportamento antigo. */
el('btn-gerar-pacote-rodape').addEventListener('click', () => el('btn-gerar-pacote').click());
el('btn-baixar-pacote-rodape').addEventListener('click', () => el('btn-baixar-pacote').click());

el('btn-gerar-pacote').addEventListener('click', async () => {
  const botao = el('btn-gerar-pacote');
  botao.disabled = true;
  botao.textContent = 'Gerando…';
  mostrar('btn-baixar-pacote', false);
  mostrar('pacote-recusas', false);
  el('pacote-texto').textContent = 'Aplicando os ajustes aprovados…';
  sincronizarRodapePacote();

  try {
    const r = await apiJson('/api/v1/revisoes/' + revisaoAtual + '/aplicar', { method: 'POST' });
    el('pacote-texto').textContent = r.mensagem;
    acompanharPacote();
  } catch (erro) {
    el('pacote-texto').textContent = 'Não foi possível gerar: ' + erro.message;
    botao.disabled = false;
    botao.textContent = 'Gerar pacote revisado';
  }
  sincronizarRodapePacote();
});

/* A geração roda no worker, então a tela consulta o status até o pacote
   aparecer — mesmo mecanismo do processamento da revisão. */
function acompanharPacote() {
  clearInterval(pollPacote);
  let tentativas = 0;
  pollPacote = setInterval(async () => {
    tentativas += 1;
    try {
      const st = await apiJson('/api/v1/revisoes/' + revisaoAtual + '/status');
      const emAndamento = st.status === 'Aplicando Ajustes' || st.status === 'Gerando Pacote';

      if (!emAndamento) {
        clearInterval(pollPacote);
        el('btn-gerar-pacote').disabled = false;
        el('btn-gerar-pacote').textContent = 'Gerar pacote revisado';
        mostrar('btn-baixar-pacote', Boolean(st.pacote_pronto));
        if (st.resumo_aplicacao) mostrarResumoAplicacao(st.resumo_aplicacao);
        else if (!st.pacote_pronto) el('pacote-texto').textContent = 'Pacote não foi gerado.';
      }
    } catch (erro) {
      clearInterval(pollPacote);
      el('pacote-texto').textContent = 'Erro ao acompanhar: ' + erro.message;
      el('btn-gerar-pacote').disabled = false;
      el('btn-gerar-pacote').textContent = 'Gerar pacote revisado';
    }

    // Guarda contra polling eterno se o worker morrer sem atualizar o status.
    if (tentativas > 150) {
      clearInterval(pollPacote);
      el('btn-gerar-pacote').disabled = false;
      el('btn-gerar-pacote').textContent = 'Gerar pacote revisado';
    }
    sincronizarRodapePacote();
  }, 2000);
}

el('btn-baixar-pacote').addEventListener('click', async () => {
  const botao = el('btn-baixar-pacote');
  const original = botao.innerHTML;
  botao.disabled = true;
  botao.textContent = 'Baixando…';
  try {
    // Mesmo motivo do XLSX: navegação do browser não envia o Authorization.
    const resposta = await api('/api/v1/revisoes/' + revisaoAtual + '/pacote');
    const blob = await resposta.blob();

    // Nome vindo do servidor: ele o deriva do arquivo original e higieniza.
    let nome = 'pacote-revisado.zip';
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
  } catch (erro) {
    alert('Não foi possível baixar o pacote: ' + erro.message);
  } finally {
    botao.disabled = false;
    botao.innerHTML = original;
  }
});

/* --- Download do XLSX --------------------------------------------------- */
el('btn-xlsx').addEventListener('click', async () => {
  const botao = el('btn-xlsx');
  const original = botao.innerHTML;
  botao.disabled = true;
  botao.textContent = 'Gerando…';

  try {
    /* Nao da para usar window.location aqui: uma navegacao do navegador nao
       envia o header Authorization, e o endpoint responderia 401. Buscamos o
       arquivo com o token, viramos blob e disparamos um link de download. */
    const resposta = await api('/api/v1/revisoes/' + revisaoAtual + '/exportar');
    const blob = await resposta.blob();

    // Aproveita o nome sugerido pelo servidor (Content-Disposition).
    let nome = 'relatorio-revisao-' + revisaoAtual + '.xlsx';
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
    URL.revokeObjectURL(url);   // libera a memoria do blob
  } catch (erro) {
    alert('Falha ao gerar o Excel: ' + erro.message);
  } finally {
    botao.disabled = false;
    botao.innerHTML = original;
  }
});

/* --- Nova revisão ------------------------------------------------------- */
el('btn-nova').addEventListener('click', () => {
  arquivoEscolhido = null;
  revisaoAtual = null;
  apontamentosCache = [];
  el('arquivo').value = '';
  mostrar('info-arquivo', false);
  mostrar('erro-upload', false);
  // Sem isto, o polling da revisão anterior continuaria rodando em segundo
  // plano e escreveria na tela da revisão nova.
  clearInterval(pollPacote);
  mostrar('bloco-pacote', false);
  mostrar('btn-baixar-pacote', false);
  mostrar('pacote-recusas', false);
  el('btn-gerar-pacote').disabled = false;
  el('btn-gerar-pacote').textContent = 'Gerar pacote revisado';
  avaliarBotaoEnviar();
  irPara('tela-upload');
  // A revisão que acabou de ser triada precisa aparecer na lista já com a
  // contagem de pendentes atualizada — senão o atalho de volta mostra o
  // estado de antes do trabalho que a pessoa acabou de fazer.
  carregarHistorico();
});

/* =========================================================================
   Inicializacao: se ja havia token salvo, entra direto
   ========================================================================= */
(async function inicio() {
  if (!pegarToken()) return;
  try {
    // Chamada leve so para validar o token antes de trocar de tela.
    await apiJson('/api/v1/meus-projetos');
  } catch (_) {
    limparToken();   // token invalido ou expirado: segue no login
    return;
  }
  /* Uma unica montagem da tela, compartilhada com o login (2026-08-05).
     Antes esta volta montava a tela PELA METADE — sem `montarAbasEntrada`
     (as abas Roteiro/Curso publicado/SCORM saiam vazias e o `accept` do campo
     de arquivo nao era definido), sem o menu Cadastro, sem o painel de custo e
     sem o e-mail no cabecalho. E este e justamente o caminho de quem fecha a
     pagina e volta: o mesmo caminho do relato que originou as "Revisões
     recentes". Duas inicializacoes divergem em silencio — quem testa entrando
     pelo login nunca ve o que falta na outra. */
  await iniciarApp();
})();

// ---------- Trocar a propria senha (2026-08-27) ----------
//
// Passa pelo helper `api()` e nao por fetch cru: e ele que renova o token
// antes da requisicao e centraliza o tratamento de sessao expirada. Vale
// notar por que isso e seguro aqui: o `api()` DESLOGA em qualquer 401, e por
// isso o endpoint devolve 422 (nao 401) quando a senha atual esta errada —
// senao errar a senha expulsaria a pessoa do sistema.
//
// Endpoint sem esta ligacao seria capacidade sem consumidor, o defeito
// predileto deste projeto (o `progresso.tocar()` sem chamador, o
// `REVISAO_REPROCESSAR` orfao, o `GET /revisoes` que a tela nunca chamou).
function mostrarMsgSenha(texto, ok) {
  const p = el('msg-minha-senha');
  p.textContent = texto;
  p.className = 'text-sm ' + (ok ? 'text-emerald-700' : 'text-red-700');
  p.classList.remove('hidden');
}

el('btn-minha-senha').addEventListener('click', () => {
  const painel = el('painel-minha-senha');
  painel.classList.toggle('hidden');
  el('msg-minha-senha').classList.add('hidden');
  if (!painel.classList.contains('hidden')) el('senha-atual').focus();
});

el('fechar-minha-senha').addEventListener('click', () => {
  el('painel-minha-senha').classList.add('hidden');
});

el('form-minha-senha').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  try {
    const r = await api('/auth/senha', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        senha_atual: el('senha-atual').value,
        senha_nova: el('senha-nova').value
      })
    });
    if (r.status === 204) {
      // Limpa SEMPRE que da certo: senha digitada que fica na tela e senha
      // que alguem le por cima do ombro.
      el('senha-atual').value = '';
      el('senha-nova').value = '';
      mostrarMsgSenha('Senha trocada. Use a nova no proximo login.', true);
      return;
    }
    let detalhe = 'Nao foi possivel trocar a senha.';
    try {
      const corpo = await r.json();
      if (corpo && typeof corpo.detail === 'string') detalhe = corpo.detail;
    } catch (e) { /* resposta sem JSON: fica a mensagem generica */ }
    mostrarMsgSenha(detalhe, false);
  } catch (e) {
    mostrarMsgSenha(e.message || 'Falha ao trocar a senha.', false);
  }
});
