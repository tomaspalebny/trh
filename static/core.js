// Sdílený klient seminárních her. Žádná data od uživatelů se nevkládají do HTML bez esc().
'use strict';
(function () {
  const ROOM_RE = /^[A-Z0-9][A-Z0-9_-]{1,15}$/;

  function esc(v) {
    return String(v ?? '').replace(/[&<>"'`=\/]/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;', '`': '&#96;', '=': '&#61;', '/': '&#47;',
    }[c]));
  }
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const fmt = (n, d = 0) => (n == null || isNaN(n)) ? '–' : Number(n).toLocaleString('cs-CZ', { minimumFractionDigits: d, maximumFractionDigits: d });

  function roomFromPath() {
    const r = decodeURIComponent((location.pathname.split('/')[2] || '')).toUpperCase();
    return ROOM_RE.test(r) ? r : null;
  }

  function toast(text, kind = 'info') {
    let box = $('#toasts');
    if (!box) { box = document.createElement('div'); box.id = 'toasts'; box.setAttribute('aria-live', 'polite'); document.body.appendChild(box); }
    const el = document.createElement('div');
    el.className = 'toast toast-' + (['info', 'ok', 'err', 'warn'].includes(kind) ? kind : 'info');
    el.textContent = text;
    box.prepend(el);
    setTimeout(() => el.remove(), 4000);
    while (box.children.length > 2) box.lastChild.remove();
  }

  // Připojení s automatickým obnovením (exponenciální backoff)
  function connect({ role, room, onState, onWelcome, joinPayload }) {
    let ws, delay = 1000, stopped = false;
    const api = { send(action, data = {}) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(Object.assign({ action }, data))); else toast('Spojení není aktivní, zkus to za chvíli.', 'warn'); } };
    function open() {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws';
      ws = new WebSocket(`${proto}://${location.host}/ws/${role}/${encodeURIComponent(room)}`);
      ws.onopen = () => { delay = 1000; setStatus(true); ws.send(JSON.stringify(joinPayload())); };
      ws.onmessage = (e) => {
        let d; try { d = JSON.parse(e.data); } catch (_) { return; }
        if (d.type === 'welcome') onWelcome && onWelcome(d);
        else if (d.type === 'state') { onState(d.state); if (d.notice) toast(d.notice.text, d.notice.kind); }
        else if (d.type === 'error') toast(d.msg, 'err');
        else if (d.type === 'fatal') { stopped = true; toast(d.msg, 'err'); api.onFatal && api.onFatal(d.msg); }
      };
      ws.onclose = (e) => {
        setStatus(false);
        if (stopped || [4401, 4403, 4409, 4400, 4001].includes(e.code)) return;
        setTimeout(open, delay); delay = Math.min(delay * 2, 15000);
      };
    }
    function setStatus(on) { const s = $('#conn'); if (s) { s.textContent = on ? '● připojeno' : '● odpojeno'; s.className = 'conn ' + (on ? 'on' : 'off'); } }
    open();
    return api;
  }

  // Hráč: jméno a session token v sessionStorage (token brání převzetí cizí identity)
  function startPlayer(onState, onWelcome) {
    const room = roomFromPath();
    if (!room) { document.body.textContent = 'Neplatný kód semináře.'; return null; }
    $$('.room-code').forEach((e) => (e.textContent = room));
    let name = sessionStorage.getItem('name:' + room) || new URLSearchParams(location.search).get('name') || '';
    if (!name) { location.href = '/?room=' + encodeURIComponent(room); return null; }
    history.replaceState(null, '', location.pathname);
    const key = () => 'session:' + room + ':' + name;
    const api = connect({
      role: 'player', room, onState,
      joinPayload: () => ({ action: 'join', name, session: sessionStorage.getItem(key()) || '' }),
      onWelcome: (d) => { name = d.name; sessionStorage.setItem('name:' + room, name); sessionStorage.setItem(key(), d.session); $$('.my-name').forEach((e) => (e.textContent = name)); onWelcome && onWelcome(d); },
    });
    api.onFatal = (msg) => { if (/jméno/i.test(msg)) { sessionStorage.removeItem('name:' + room); setTimeout(() => (location.href = '/?room=' + encodeURIComponent(room)), 2500); } };
    api.name = () => name;
    return api;
  }

  // Lektor: token zadaný do formuláře, posílaný v první zprávě (ne v URL)
  function startAdmin(onState) {
    const room = roomFromPath();
    if (!room) { document.body.textContent = 'Neplatný kód semináře.'; return Promise.resolve(null); }
    $$('.room-code').forEach((e) => (e.textContent = room));
    const link = $('#student-link'); if (link) link.textContent = location.origin + '/?room=' + room;
    return new Promise((resolve) => {
      const gate = $('#auth-gate'), app = $('#admin-app');
      const go = (token) => {
        const api = connect({ role: 'admin', room, onState, joinPayload: () => ({ action: 'auth', token }),
          onWelcome: () => { sessionStorage.setItem('admin_token', token); gate.hidden = true; app.hidden = false; } });
        api.onFatal = () => { sessionStorage.removeItem('admin_token'); gate.hidden = false; app.hidden = true; };
        resolve(api);
      };
      const saved = sessionStorage.getItem('admin_token');
      if (saved) go(saved);
      $('#auth-form').addEventListener('submit', (e) => { e.preventDefault(); const t = $('#auth-token').value.trim(); if (t) go(t); });
    });
  }

  function landing() {
    const qs = new URLSearchParams(location.search);
    const pre = (qs.get('room') || '').toUpperCase();
    if (pre && ROOM_RE.test(pre)) { $('#room').value = pre; $('#admin-room').value = pre; $('#name').focus(); }
    $('#join-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const room = $('#room').value.trim().toUpperCase(), name = $('#name').value.trim();
      if (!ROOM_RE.test(room)) return toast('Kód semináře: 2–16 znaků, písmena A–Z, číslice, - a _.', 'err');
      if (name.length < 2) return toast('Zadej jméno (aspoň 2 znaky).', 'err');
      sessionStorage.setItem('name:' + room, name);
      location.href = '/play/' + encodeURIComponent(room);
    });
    $('#admin-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const room = $('#admin-room').value.trim().toUpperCase();
      if (!ROOM_RE.test(room)) return toast('Neplatný kód semináře.', 'err');
      location.href = '/admin/' + encodeURIComponent(room);
    });
  }

  // Jednoduchý wrapper nad Chart.js
  const charts = {};
  function chart(id, config) {
    const el = document.getElementById(id);
    if (!el || !window.Chart) return;
    const base = { responsive: true, maintainAspectRatio: false, animation: false,
      plugins: { legend: { labels: { color: '#e2e8f0' } } },
      scales: { x: { ticks: { color: '#94a3b8' }, grid: { color: '#1e293b' } }, y: { ticks: { color: '#94a3b8' }, grid: { color: '#1e293b' } } } };
    config.options = Object.assign(base, config.options || {});
    if (charts[id]) { charts[id].data = config.data; charts[id].options = config.options; charts[id].update(); }
    else charts[id] = new Chart(el, config);
  }

  function leaderboard(el, rows, me, valueKey = 'total', unit = 'Kč') {
    el.innerHTML = rows.length ? rows.map((r, i) => {
      const medal = ['🥇', '🥈', '🥉'][i] || (i + 1) + '.';
      return `<div class="lb-row${r.name === me ? ' me' : ''}"><span>${medal} ${esc(r.name)}</span><strong>${fmt(r[valueKey], 1)} ${esc(unit)}</strong></div>`;
    }).join('') : '<p class="muted">Zatím nikdo</p>';
  }

  function bindActions(root, handlers) {
    root.addEventListener('click', (e) => {
      const b = e.target.closest('[data-act]');
      if (!b || b.disabled) return;
      const fn = handlers[b.dataset.act];
      if (fn) { e.preventDefault(); fn(b); }
    });
  }

  window.SC = { esc, $, $$, fmt, toast, connect, startPlayer, startAdmin, landing, chart, leaderboard, bindActions, roomFromPath };
})();
'use strict';
// Sdílené vykreslení otázky kola
SC.renderQuiz = function (q) {
  const { $, esc } = SC;
  $('#quiz').hidden = !q;
  if (!q) return;
  $('#q-text').textContent = q.q;
  $('#q-opts').innerHTML = q.o.map((o, i) => {
    let cls = 'opt';
    if (q.answered) cls += i === q.correct ? ' right' : i === q.choice ? ' wrong' : '';
    return `<button type="button" class="${cls}" data-act="answer" data-o="${i}" ${q.answered ? 'disabled' : ''}>${esc(o)}</button>`;
  }).join('');
  $('#q-exp').innerHTML = q.answered ? `<p class="hint ${q.choice === q.correct ? 'ok' : 'warn'}">${q.choice === q.correct ? 'Správně. ' : 'Ne tak úplně. '}${esc(q.explain)}</p>` : '';
};
SC.renderFeedback = (list) => (list || []).map((f) => `<p class="hint ${SC.esc(f.kind)}">${SC.esc(f.text)}</p>`).join('');
