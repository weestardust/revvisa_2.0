/* app/static/tema.js
   ==================

   Aplica a preferencia de aparencia ANTES da primeira pintura da tela.

   E o unico script carregado no <head>, e e sincrono de proposito: se a
   escolha "Escuro" fosse aplicada pelo app.js (no fim do body), a pagina
   pintaria clara por um instante e escureceria em seguida — o "flash" de tema
   errado. Nao pode ser um <script> inline porque a CSP e `script-src 'self'`.

   Le a mesma chave que o app.js grava (`revvisa_tema`, por usuario quando ha
   e-mail salvo, senao a do aparelho). So faz uma coisa: pendura `data-theme`
   no <html> quando a escolha e explicita. "Sistema" nao pendura nada — o CSS
   segue `prefers-color-scheme` sozinho, inclusive quando o sistema muda com a
   pagina aberta.

   A preferencia e LOCAL a este navegador (localStorage). Nao sincroniza entre
   dispositivos: o servidor nao tem campo de preferencia de usuario em
   2026-09-08, e a tela diz isso no painel de aparencia. */
(function () {
  "use strict";
  try {
    var email = localStorage.getItem('scorm_email');
    var tema = (email && localStorage.getItem('revvisa_tema:' + email))
      || localStorage.getItem('revvisa_tema');
    if (tema === 'light' || tema === 'dark') {
      document.documentElement.setAttribute('data-theme', tema);
    }
  } catch (_) {
    /* localStorage indisponivel (modo privado restrito): fica no tema do sistema. */
  }
})();
