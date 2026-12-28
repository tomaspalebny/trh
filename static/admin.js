'use strict';
const { $, esc, fmt } = SC;
const PARAMS = [['tax', 'Daň na obchod (− = dotace)'], ['floor', 'Cenová podlaha'], ['ceiling', 'Cenový strop (0 = bez)'], ['demand_shift', 'Posun poptávky (Kč)'], ['supply_shift', 'Posun nákladů (Kč)'], ['rounds', 'Počet kol']];
$('#params').innerHTML = PARAMS.map(([k, l]) => `<div><label for="p-${k}">${esc(l)}</label><input id="p-${k}" type="number" step="1"><button class="btn blue small" data-act="policy" data-k="${k}">Použít</button></div>`).join('');
let api;
SC.startAdmin(render).then((a) => (api = a));
SC.bindActions(document, {
  start_round: () => api.send('start_round'), end_round: () => api.send('end_round'),
  reset: () => confirm('Opravdu resetovat celou hru?') && api.send('reset'),
  policy: (b) => api.send('policy', { key: b.dataset.k, value: Number($('#p-' + b.dataset.k).value) }),
});
function steps(vals) { const pts = []; vals.forEach((v, i) => { pts.push({ x: i, y: v }, { x: i + 1, y: v }); }); return pts; }
function render(s) {
  if (!s || !s.policy) return;
  PARAMS.forEach(([k]) => { const el = $('#p-' + k); if (document.activeElement !== el) el.value = k === 'rounds' ? s.max_rounds : s.policy[k]; });
  $('#s-pl').textContent = `${s.buyers} / ${s.sellers}`; $('#s-round').textContent = `${s.round}/${s.max_rounds}`;
  $('#s-eq').textContent = `${fmt(s.eq.price, 1)} / ${s.eq.q}`; $('#s-tr').textContent = s.trades.length;
  $('#s-eff').textContent = s.last ? fmt(s.last.efficiency) + ' %' : '–';
  $('#s-quiz').textContent = s.quiz.answered ? `${s.quiz.correct}/${s.quiz.answered}` : '–';
  $('#phase-info').textContent = `Fáze: ${s.phase} · nejlepší nabídka kupujících ${s.book.best_bid ?? '–'} · prodávajících ${s.book.best_ask ?? '–'}`;
  SC.chart('ch-sd', { type: 'scatter', data: { datasets: [
    { label: 'Poptávka (WTP kupujících)', data: steps(s.curve_b), showLine: true, borderColor: '#60a5fa', pointRadius: 0 },
    { label: 'Nabídka (MC prodávajících)', data: steps(s.curve_s), showLine: true, borderColor: '#ef4444', pointRadius: 0 },
    { label: 'Rovnováha', data: [{ x: s.eq.q, y: s.eq.price }], backgroundColor: '#34d399', pointRadius: 7 }] },
    options: { scales: { x: { title: { display: true, text: 'Množství', color: '#94a3b8' }, ticks: { color: '#94a3b8' } }, y: { title: { display: true, text: 'Kč', color: '#94a3b8' }, ticks: { color: '#94a3b8' } } } } });
  SC.chart('ch-tape', { type: 'line', data: { labels: s.trades.map((_, i) => i + 1), datasets: [
    { label: 'Cena obchodu', data: s.trades, borderColor: '#f59e0b' }, { label: 'Rovnováha', data: s.trades.map(() => s.eq.price), borderColor: '#34d399', borderDash: [5, 5], pointRadius: 0 }] } });
  $('#hist').innerHTML = '<tr><th>Kolo</th><th>Obchodů / Q*</th><th>Ø cena</th><th>P*</th><th>Efektivita</th><th>Zásah</th></tr>' + s.history.map((h) =>
    `<tr><td>${h.round}</td><td>${h.trades} / ${h.eq_q}</td><td>${fmt(h.avg, 1)}</td><td>${fmt(h.eq, 1)}</td><td>${fmt(h.eff)} %</td><td>${[h.tax ? 'daň ' + h.tax : '', h.floor ? 'podlaha ' + h.floor : '', h.ceiling ? 'strop ' + h.ceiling : ''].filter(Boolean).join(', ') || '–'}</td></tr>`).join('');
  $('#board').innerHTML = '<tr><th>Hráč</th><th>Role</th><th>Zisk</th></tr>' + s.board.map((r) => `<tr><td>${esc(r.name)}</td><td>${r.role === 'buyer' ? 'kupující' : 'prodávající'}</td><td>${fmt(r.total, 1)}</td></tr>`).join('');
}
