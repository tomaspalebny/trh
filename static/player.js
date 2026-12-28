'use strict';
const { $, esc, fmt } = SC;
let S = null;
const game = SC.startPlayer(render);
SC.bindActions(document, {
  order: () => game.send('order', { price: Number($('#price').value) }),
  cancel: () => game.send('cancel'),
  answer: (b) => game.send('answer', { option: Number(b.dataset.o) }),
});
$('#price').addEventListener('input', hint);
function hint() {
  if (!S || !S.me) return;
  const me = S.me, p = Number($('#price').value), tax = S.policy.tax, h = $('#t-hint');
  if (!p) { h.textContent = ''; return; }
  const gain = me.role === 'buyer' ? me.value - p : p - me.value;
  h.textContent = `Když obchod proběhne přesně za tvou cenu, tvůj zisk bude zhruba ${fmt(gain - tax / 2, 1)} Kč` + (tax ? ` (po odečtení poloviny daně ${fmt(tax / 2, 1)} Kč).` : '.') + ' Skutečná cena je střed mezi tvou nabídkou a nabídkou protistrany.';
  h.className = 'hint ' + (gain - tax / 2 > 0 ? '' : 'err');
}
function render(s) {
  S = s; const me = s.me || {}, buyer = me.role === 'buyer', pol = s.policy;
  $('#role').textContent = buyer ? '🛒 Jsi KUPUJÍCÍ' : '🏭 Jsi PRODÁVAJÍCÍ';
  $('#value-l').textContent = buyer ? 'Tvoje ochota platit (WTP)' : 'Tvoje náklady (MC)';
  $('#value').textContent = me.value != null ? me.value + ' Kč' : '–';
  $('#phase').textContent = { lobby: '⏳ Čekárna', trading: '💱 Obchoduje se', results: '📊 Výsledky', final: '🏁 Konec hry' }[s.phase];
  $('#phase').className = 'phase ' + (s.phase === 'trading' ? 'active' : s.phase === 'lobby' ? '' : 'done');
  $('#round').textContent = `${s.round}/${s.max_rounds}`; $('#total').textContent = fmt(me.total, 1); $('#und').textContent = me.understanding || 0;
  const parts = [];
  if (pol.tax > 0) parts.push(`daň ${pol.tax} Kč z obchodu (každá strana nese polovinu)`); if (pol.tax < 0) parts.push(`dotace ${-pol.tax} Kč na obchod`);
  if (pol.floor) parts.push(`cenová podlaha ${pol.floor} Kč`); if (pol.ceiling) parts.push(`cenový strop ${pol.ceiling} Kč`);
  if (pol.demand_shift) parts.push(`poptávka posunuta o ${pol.demand_shift} Kč`); if (pol.supply_shift) parts.push(`náklady posunuty o ${pol.supply_shift} Kč`);
  $('#policy').textContent = parts.length ? 'Platí: ' + parts.join(', ') + '.' : 'Volný trh bez zásahů.';
  $('#trade').hidden = !(s.phase === 'trading' && !me.traded);
  $('#done').hidden = !(s.phase === 'trading' && me.traded);
  $('#done-text').textContent = `Tvůj zisk v tomto kole: ${fmt(me.round_profit, 1)} Kč. Počkej na konec kola.`;
  if (!$('#trade').hidden) {
    $('#bb').textContent = s.book.best_bid != null ? fmt(s.book.best_bid) + ' Kč' : '–'; $('#ba').textContent = s.book.best_ask != null ? fmt(s.book.best_ask) + ' Kč' : '–';
    $('#price-l').textContent = buyer ? `Kolik nabízíš? (nejvýš ${me.value} Kč)` : `Za kolik prodáš? (nejméně ${me.value} Kč)`;
    $('#price').max = buyer ? me.value : 10000; $('#price').min = buyer ? 1 : me.value;
    $('#my-order').textContent = me.order != null ? `Tvoje aktivní nabídka: ${fmt(me.order)} Kč` : 'Nemáš aktivní nabídku.';
    $('#tape').textContent = s.trades.length ? s.trades.map((p) => fmt(p) + ' Kč').join(' · ') : 'zatím žádné';
    hint();
  }
  const L = s.last, R = me.last;
  $('#result').hidden = !(L && ['results', 'final'].includes(s.phase));
  if (L) {
    $('#r-eq').textContent = `${fmt(L.eq.price, 1)} Kč / ${L.eq.q}`; $('#r-avg').textContent = `${fmt(L.avg_price, 1)} Kč (${L.trades}×)`; $('#r-eff').textContent = fmt(L.efficiency) + ' %';
    $('#r-fb').innerHTML = (R ? SC.renderFeedback(R.feedback) : '') + (L.efficiency < 90 && (L.tax || L.floor || L.ceiling) ? '<p class="hint warn">Zásah do trhu snížil počet výhodných obchodů. Ztracená efektivita je ztráta mrtvé váhy.</p>' : '');
    SC.chart('ch-hist', { type: 'line', data: { labels: s.history.map((h) => 'Kolo ' + h.round), datasets: [
      { label: 'Ø cena obchodů', data: s.history.map((h) => h.avg), borderColor: '#f59e0b' },
      { label: 'Rovnovážná cena', data: s.history.map((h) => h.eq), borderColor: '#34d399', borderDash: [5, 5] }] } });
  }
  SC.renderQuiz(s.question);
  $('#final').hidden = s.phase !== 'final';
  if (s.phase === 'final') $('#final-body').innerHTML = '<p class="hint">Shrnutí: trh s mnoha samostatně jednajícími obchodníky se rychle přiblíží rovnováze, kde se protne nabídka a poptávka. Obchodují ti, jejichž WTP ≥ MC. Daň, podlaha i strop snižují počet výhodných obchodů a vzniká ztráta mrtvé váhy. Posuny poptávky a nabídky mění rovnovážnou cenu i množství.</p>';
  SC.leaderboard($('#board'), s.board, game.name());
}
