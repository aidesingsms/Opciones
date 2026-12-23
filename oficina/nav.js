/* nav v1 — barra de herramientas compartida para opciones.aidesing.com
   Se edita en UN solo lugar: /opt/opciones/oficina/nav.js (se sirve fresco, sin reiniciar nada).
   Para agregar una herramienta: añade una línea a HERRAMIENTAS. */
(function () {
  'use strict';
  var HERRAMIENTAS = [
    { id: 'gatillos',     t: 'Gatillos',     i: '🎯', u: '/' },
    { id: 'oficina',      t: 'Oficina',      i: '🏢', u: '/oficina/' },
    { id: 'noticias',     t: 'Noticias',     i: '📰', u: '/oficina/noticias/' },
    { id: 'contexto',     t: 'Contexto',     i: '🌡️', u: '/oficina/contexto/' },
    { id: 'kronos',       t: 'Kronos',       i: '🔮', u: '/oficina/kronos/' },
    { id: 'radar',        t: 'Radar',        i: '📡', u: '/oficina/radar/' },
    { id: 'rueda',        t: 'Rueda',        i: '🎡', u: '/oficina/rueda/' },
    { id: 'longshort',    t: 'Long Short BTC', i: '⚖️', u: '/oficina/longshort/' },
    { id: 'investigador', t: 'Investigador', i: '🔎', u: '/oficina/investigador/' }
  ];
  try {
    if (window.__NAV_V1) return; window.__NAV_V1 = true;
    var q = new URLSearchParams(location.search);
    if (q.get('motor') === '1' || window.__MOTOR || navigator.webdriver) return; // el motor 24/7 no la necesita
    if (window.top !== window.self) return; // no dentro de iframes
  } catch (e) { return; }

  function actual() {
    var p = location.pathname, mejor = null;
    HERRAMIENTAS.forEach(function (h) {
      if (h.u === '/') { if (p.indexOf('/oficina') !== 0) mejor = mejor || h; return; }
      var base = h.u.replace(/\/$/, '');
      if ((p === base || p.indexOf(h.u) === 0) && (!mejor || mejor.u === '/' || h.u.length > mejor.u.length)) mejor = h;
    });
    return mejor && mejor.id;
  }
  function leer(k, d) { try { var v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } }
  function guardar(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

  function montar() {
    if (!document.body || document.getElementById('nav-v1')) return;
    var cur = actual();
    var host = document.createElement('div');
    host.id = 'nav-v1';
    host.style.cssText = 'position:fixed;left:10px;bottom:10px;z-index:2147483000;';
    var raiz = host.attachShadow ? host.attachShadow({ mode: 'open' }) : host;
    var abierto = leer('nav_v1_abierto', window.innerWidth < 640 ? '0' : '1') === '1';
    var css = ':host{all:initial}' +
      '.b{display:flex;gap:4px;align-items:center;flex-wrap:wrap;max-width:calc(100vw - 20px);padding:4px;border-radius:10px;' +
      'background:rgba(13,17,23,.94);border:1px solid #30363d;box-shadow:0 4px 18px rgba(0,0,0,.45);font:12px/1 system-ui,Segoe UI,sans-serif}' +
      'a,button{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:5px;padding:6px 9px;border-radius:7px;color:#c9d1d9;white-space:nowrap}' +
      'a:hover,button:hover{background:#21262d;color:#fff}' +
      'a.on{background:#1f6feb;color:#fff;cursor:default}' +
      'button{color:#8b949e;font-size:14px;padding:5px 8px}' +
      '.k{color:#6e7681;font-size:10px;margin-left:2px}' +
      '@media (max-width:640px){.t{display:none}a{padding:7px}}';
    var html = '<style>' + css + '</style><nav class="b" role="navigation" aria-label="Herramientas">' +
      '<button type="button" title="Mostrar/ocultar herramientas (Alt+0)">' + (abierto ? '◂' : '☰') + '</button>';
    if (abierto) {
      HERRAMIENTAS.forEach(function (h, n) {
        html += '<a href="' + h.u + '"' + (h.id === cur ? ' class="on" aria-current="page"' : '') +
          ' title="' + h.t + ' (Alt+' + (n + 1) + ')"><span>' + h.i + '</span><span class="t">' + h.t + '</span></a>';
      });
    }
    html += '</nav>';
    raiz.innerHTML = html;
    raiz.querySelector('button').addEventListener('click', function () {
      guardar('nav_v1_abierto', abierto ? '0' : '1'); host.remove(); montar();
    });
    raiz.querySelectorAll('a.on').forEach(function (a) { a.addEventListener('click', function (e) { e.preventDefault(); }); });
    document.body.appendChild(host);
  }

  document.addEventListener('keydown', function (e) {
    if (!e.altKey || e.ctrlKey || e.metaKey) return;
    var t = e.target && e.target.tagName; if (t === 'INPUT' || t === 'TEXTAREA' || t === 'SELECT') return;
    if (e.key === '0') { e.preventDefault(); guardar('nav_v1_abierto', leer('nav_v1_abierto', '1') === '1' ? '0' : '1'); var x = document.getElementById('nav-v1'); if (x) x.remove(); montar(); return; }
    var n = parseInt(e.key, 10);
    if (n >= 1 && n <= HERRAMIENTAS.length && HERRAMIENTAS[n - 1].id !== actual()) { e.preventDefault(); location.href = HERRAMIENTAS[n - 1].u; }
  });
  function iniciar() {
    montar();
    // si la página reemplaza su <body> (p. ej. al cerrar sesión), la barra vuelve a aparecer
    try { new MutationObserver(function () { if (!document.getElementById('nav-v1')) montar(); }).observe(document.body, { childList: true }); } catch (e) {}
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar); else iniciar();
})();
