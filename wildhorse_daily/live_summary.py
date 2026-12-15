"""The ledger worked out in the browser, on a device that has the ledger key.

Added on 14 December 2026 at the user's word ("Yes. Build it."), so that a save, an edit, a delete or a screenshot shows on
the pages at once without starting the GitHub job, which would need Actions access on the ledger key. The browser reads
trades.csv and settings.json from the private ledger and works out the same summary as ledger_page.summarize. The balance
chart and the comparison with the rule's calls need the price files, so they still come from the job's last run and are
marked with its time when the ledger has changed since.
"""

LIVE_JS = r"""
(function () {
  var LEDGER = 'https://api.github.com/repos/second-formation/wildhorse-ledger/contents/';
  var TARGET = 0.10, OVERALL = 0.10, DAILY = 0.05;
  var LABELS = {US500: 'S&P 500', NAS100: 'Nasdaq 100', US30: 'Dow 30'};
  var PLAYS = {P1: 'Buy the open', P2: 'Sell the open', P3: 'Follow the first half hour', P4: 'Fade the first half hour', P5: 'Follow the gap',
               P6: 'Fade the gap', P7: 'Fade the first stretch', AS: 'Sell at noon', NB: 'Noon buy'};
  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  var DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  function f(x) { var v = parseFloat(x); return isFinite(v) ? v : 0; }
  function r2(v) { return Math.round(v * 100) / 100; }
  function r4(v) { return Math.round(v * 10000) / 10000; }
  function share(v, base) { return base ? Math.round(v / base * 1e6) / 1e6 : 0; }
  function parse(text) {
    var out = [], row = [], cell = '', q = false;
    for (var i = 0; i < text.length; i++) {
      var ch = text[i];
      if (q) { if (ch === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else q = false; } else cell += ch; }
      else if (ch === '"') q = true; else if (ch === ',') { row.push(cell); cell = ''; }
      else if (ch === '\n' || ch === '\r') { if (ch === '\r' && text[i + 1] === '\n') i++; row.push(cell); out.push(row); row = []; cell = ''; }
      else cell += ch;
    }
    if (cell !== '' || row.length) { row.push(cell); out.push(row); }
    out = out.filter(function (r) { return r.length > 1 || r[0] !== ''; });
    if (!out.length) return [];
    var head = out[0];
    return out.slice(1).map(function (r) { var o = {}; head.forEach(function (h, j) { o[h] = r[j] || ''; }); return o; });
  }
  function dec(b) { var bin = atob(b.replace(/\s/g, '')), u = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return new TextDecoder().decode(u); }
  // the same sums as ledger_page.summarize
  function summarize(rows, start, adj) {
    var scored = rows.filter(function (r) { return r.status === 'scored' && r.index !== 'CLOSE'; });
    var pending = rows.filter(function (r) { return r.index !== 'CLOSE' && r.play && !r.status; });
    var noFill = rows.filter(function (r) { return r.index !== 'CLOSE' && r.status === 'no fill'; });
    var trades = scored.map(function (r) {
      return {date: r.date, index: r.index, label: r.label || LABELS[r.index] || r.index, play: r.play || '', play_name: PLAYS[r.play] || r.play || '',
              side: r.side || '', lots: f(r.lots), entry: f(r.entry), exit: f(r.exit), exit_reason: r.exit_reason || '', fill_source: r.fill_source || '',
              points: f(r.points), dollars: r2(f(r.dollars)), pct: share(f(r.dollars), start), R: r4(f(r.R)), edited: r.edited === 'yes', note: r.note || ''};
    }).sort(function (a, b) { return (a.date + a.index) < (b.date + b.index) ? -1 : (a.date + a.index) > (b.date + b.index) ? 1 : 0; });
    var first = r2(start + adj), days = [], bal = first, peak = Math.max(start, first), maxDd = Math.max(0, -adj), worst = 0;
    var dates = trades.map(function (t) { return t.date; }).filter(function (d, i, a) { return a.indexOf(d) === i; }).sort();
    dates.forEach(function (d) {
      var ts = trades.filter(function (t) { return t.date === d; }), dv = r2(ts.reduce(function (s, t) { return s + t.dollars; }, 0)), dayStart = bal;
      bal = r2(bal + dv); peak = Math.max(peak, bal); maxDd = Math.max(maxDd, peak - bal);
      if (dv < 0 && dayStart > 0) worst = Math.max(worst, -dv / dayStart);
      days.push({date: d, trades: ts.length, wins: ts.filter(function (t) { return t.dollars > 0; }).length, dollars: dv, pct: share(dv, start),
                 R: r4(ts.reduce(function (s, t) { return s + t.R; }, 0)), balance: bal, since_start_pct: share(bal - start, start)});
    });
    var streak = 0, kind = '';
    for (var i = days.length - 1; i >= 0; i--) {
      var k = days[i].dollars > 0 ? 'green' : days[i].dollars < 0 ? 'red' : 'flat';
      if (!kind) kind = k; if (k !== kind) break; streak++;
    }
    function group(key, init) {
      var m = {}, order = [];
      trades.forEach(function (t) {
        var g = key(t); if (!m[g]) { m[g] = init(t); order.push(g); }
        m[g].trades++; if (t.dollars > 0) m[g].wins++; m[g].dollars = r2(m[g].dollars + t.dollars); m[g].R = r4(m[g].R + t.R);
      });
      return order.sort().map(function (g) { m[g].pct = share(m[g].dollars, start); return m[g]; });
    }
    var months = group(function (t) { return t.date.slice(0, 7); }, function (t) { return {month: t.date.slice(0, 7), trades: 0, wins: 0, dollars: 0, R: 0}; });
    var byIndex = group(function (t) { return t.index; }, function (t) { return {index: t.index, label: t.label, trades: 0, wins: 0, dollars: 0, R: 0}; });
    var total = r2(bal - start), n = trades.length, sumR = trades.reduce(function (s, t) { return s + t.R; }, 0), room = r2(bal - start * (1 - OVERALL));
    var brief = function (r) { return {date: r.date, label: r.label || r.index, play_name: PLAYS[r.play] || ''}; };
    return {start_balance: start, adjustment: r2(adj), balance: bal, total_dollars: total, total_pct: share(total, start), adjustment_pct: share(adj, start),
            trades_dollars: r2(trades.reduce(function (s, t) { return s + t.dollars; }, 0)), total_R: r4(sumR), trades: n,
            wins: trades.filter(function (t) { return t.dollars > 0; }).length, average_R: n ? r4(sumR / n) : null,
            target: {pct: TARGET, dollars: r2(start * TARGET), reached_pct: start ? r4(total / (start * TARGET)) : 0},
            overall: {pct: OVERALL, floor: r2(start * (1 - OVERALL)), room: room, room_pct: share(room, start), lost_frac: start ? r4(Math.max(0, -total) / (start * OVERALL)) : 0},
            daily: {pct: DAILY, worst_day_pct: r4(worst)}, max_drawdown: r2(maxDd), max_drawdown_pct: share(maxDd, start), peak: r2(peak),
            streak: {days: streak, kind: kind || 'none'}, days: days, months: months, by_index: byIndex, trades_list: trades,
            pending: pending.map(brief), no_fill: noFill.map(brief)};
  }
  // reads the private ledger; base: the job's summary, for the starting balance when settings.json has none
  function load(key, base) {
    function get(name) {
      return fetch(LEDGER + name, {cache: 'no-store', headers: {'Authorization': 'Bearer ' + key, 'Accept': 'application/vnd.github+json'}})
        .then(function (r) { if (r.status === 404) return null; if (!r.ok) throw new Error(String(r.status)); return r.json(); })
        .then(function (j) { return j ? dec(j.content || '') : null; });
    }
    return Promise.all([get('trades.csv'), get('settings.json')]).then(function (res) {
      var st = {}; try { st = res[1] ? JSON.parse(res[1]) : {}; } catch (err) {}
      var start = f(st.start_balance) || (base && f(base.start_balance)) || 0;
      var adj = st.adjustment != null ? f(st.adjustment) : (base ? f(base.adjustment) : 0);
      if (!start) throw new Error('no starting balance');
      var s = summarize(res[0] ? parse(res[0]) : [], start, adj);
      s.live = true;
      s.stale = !!(base && (Math.abs(f(base.balance) - s.balance) > 0.005 || base.trades !== s.trades));
      s.updated_new_york = base ? base.updated_new_york : '';
      return s;
    });
  }
  // ---- the dollar view, as ledger_page.sections writes it for a device with the key ----
  function e(x) { return String(x == null ? '' : x).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#x27;'); }
  function comma(v, dp) { return Math.abs(v).toLocaleString('en-US', {minimumFractionDigits: dp, maximumFractionDigits: dp}); }
  function money(v, signed) { var s = '$' + comma(v, 2); return v < 0 ? '−' + s : (signed && v > 0 ? '+' + s : s); }
  function rr(v) { return (v < 0 ? '−' : '') + Math.abs(v).toFixed(2) + 'R'; }
  function iso(d) { var p = d.split('-'); return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])); }
  function longDate(d) { var t = iso(d); return DAYS[t.getUTCDay()] + ' ' + t.getUTCDate() + ' ' + MONTHS[t.getUTCMonth()]; }
  function short(d) { var t = iso(d); return DAYS[t.getUTCDay()].slice(0, 3) + ' ' + t.getUTCDate() + ' ' + MONTHS[t.getUTCMonth()].slice(0, 3); }
  function how(r) { return r === 'stop' ? 'Stopped out' : r === 'by hand' ? 'Closed by hand' : 'Closed at 16:00'; }
  function cls(v) { return v >= 0 ? 'pos' : 'neg'; }
  function bar(frac, c) { var w = Math.max(0, Math.min(1, frac)) * 100; return "<div class='bar " + (c || '') + "' role='presentation'><span style='width:" + w.toFixed(1) + "%'></span></div>"; }
  function render(s, chartHtml, versusHtml) {
    var tiles = "<div class='tiles'><div><span>Balance</span><b>" + money(s.balance) + '</b><small>started at ' + money(s.start_balance)
      + (s.adjustment ? ', ' + money(s.adjustment, true) + ' before the ledger' : '') + '</small></div>'
      + "<div><span>Profit</span><b class='" + cls(s.total_dollars) + "'>" + money(s.total_dollars, true) + '</b><small>' + rr(s.total_R) + " from the ledger's trades</small></div>"
      + '<div><span>Trades</span><b>' + s.trades + '</b><small>' + s.wins + ' won' + (s.trades ? ', ' + Math.round(s.wins / s.trades * 100) + '%' : '') + '</small></div>'
      + '<div><span>Average trade</span><b>' + (s.average_R !== null ? rr(s.average_R) : 'none yet') + '</b><small>in R</small></div></div>';
    var t = s.target, o = s.overall, dl = s.daily;
    var prog = "<section class='card'><h3>Progress against the prop firm rules</h3>"
      + '<p><b>Profit target, ' + Math.round(t.pct * 100) + '%:</b> ' + money(Math.max(0, s.total_dollars)) + ' of ' + money(t.dollars) + ', ' + Math.round(Math.max(0, t.reached_pct) * 100) + '% of the way.</p>' + bar(t.reached_pct, 'good')
      + '<p><b>Overall loss limit, ' + Math.round(o.pct * 100) + '%:</b> the balance must stay above ' + money(o.floor) + '. Room left: ' + money(o.room) + '.</p>' + bar(o.lost_frac, 'warn')
      + '<p><b>Daily loss limit, ' + Math.round(dl.pct * 100) + '%:</b> worst day so far lost ' + (dl.worst_day_pct * 100).toFixed(2) + '% of the balance it started with.</p>' + bar(dl.worst_day_pct / dl.pct, 'warn')
      + "<p class='note'>Largest drop from a high: " + money(s.max_drawdown) + '. '
      + (s.streak.days ? 'Current run: ' + s.streak.days + ' ' + s.streak.kind + ' ' + (s.streak.days === 1 ? 'day' : 'days') + ' in a row.' : '') + '</p></section>';
    var last = '';
    if (s.days.length) {
      var d = s.days[s.days.length - 1];
      var lines = s.trades_list.filter(function (x) { return x.date === d.date; }).map(function (x) {
        return '<li><b>' + e(x.label) + ': ' + e(x.play_name) + '</b><span>' + (x.side === 'buy' ? 'Bought' : 'Sold') + ' ' + x.lots.toFixed(2) + ' lots at ' + comma(x.entry, 1)
          + (x.fill_source === 'model' ? ', the page price' : '') + '. ' + how(x.exit_reason) + ' at ' + comma(x.exit, 1) + '.' + (x.edited ? ' Edited by hand.' : '') + '</span>'
          + "<span class='" + cls(x.dollars) + "'>" + money(x.dollars, true) + ', ' + rr(x.R) + '</span></li>';
      }).join('');
      last = "<section class='card'><h3>Last session: " + e(longDate(d.date)) + "</h3><ul class='tl'>" + lines + '</ul>'
        + "<p class='tot'>Day total: " + money(d.dollars, true) + ', ' + rr(d.R) + '. Balance after: ' + money(d.balance) + '.</p></section>';
    }
    var pend = '';
    if (s.pending.length) pend = "<p class='note'>Waiting to be scored: " + e(s.pending.map(function (p) { return p.label + ' ' + p.play_name + ' on ' + p.date; }).join('; ')) + '. Trades are scored after the 16:00 close, in the evening or the next morning.</p>';
    if (s.no_fill.length) pend += "<p class='note'>Not scored, no fill price: " + e(s.no_fill.map(function (p) { return p.label + ' ' + p.play_name + ' on ' + p.date; }).join('; ')) + '. Type the entry and exit under Edit the ledger, or delete the trade if you did not take it.</p>';
    function table(rows, first) {
      return '<table><thead><tr><th></th><th>Trades</th><th>Won</th><th>Dollars</th><th>R</th></tr></thead><tbody>' + rows.map(function (m) {
        return '<tr><th>' + e(first(m)) + '</th><td>' + m.trades + '</td><td>' + m.wins + "</td><td class='" + cls(m.dollars) + "'>" + money(m.dollars, true) + '</td><td>' + rr(m.R) + '</td></tr>';
      }).join('') + '</tbody></table>';
    }
    var months = s.months.length ? "<section class='card'><h3>By month</h3>" + table(s.months.slice().reverse(), function (m) { return MONTHS[+m.month.slice(5) - 1] + ' ' + m.month.slice(0, 4); }) + '</section>' : '';
    var idx = s.by_index.length ? "<section class='card'><h3>By index</h3>" + table(s.by_index, function (m) { return m.label; }) + '</section>' : '';
    var days = s.days.length ? "<section class='card'><h3>Every trading day</h3><table><thead><tr><th>Day</th><th>Dollars</th><th>R</th><th>Balance</th></tr></thead><tbody>"
      + s.days.slice().reverse().map(function (d) { return '<tr><th>' + e(short(d.date)) + "</th><td class='" + cls(d.dollars) + "'>" + money(d.dollars, true) + '</td><td>' + rr(d.R) + '</td><td>$' + Math.round(d.balance).toLocaleString('en-US') + '</td></tr>'; }).join('')
      + '</tbody></table></section>' : '';
    var alltr = s.trades_list.length ? "<section class='card'><h3>Every trade</h3><table class='trades'><thead><tr><th>Day</th><th>Trade</th><th>In and out</th><th>Result</th></tr></thead><tbody>"
      + s.trades_list.slice().reverse().map(function (x) {
        return '<tr><th>' + e(short(x.date)) + '</th><td>' + e(x.label) + '<br><small>' + e(x.play_name) + ', ' + e(x.side) + ' ' + x.lots.toFixed(2) + '</small></td>'
          + '<td>' + comma(x.entry, 1) + '<br><small>' + (x.exit_reason === 'stop' ? 'stop' : x.exit_reason === 'by hand' ? 'by hand' : '16:00') + ' ' + comma(x.exit, 1) + '</small></td>'
          + "<td class='" + cls(x.dollars) + "'>" + money(x.dollars, true) + '<br><small>' + rr(x.R) + '</small></td></tr>';
      }).join('') + '</tbody></table></section>' : '';
    var empty = s.trades ? '' : "<section class='card'><p>No scored trades yet. Tick a step on the daily page after you place the trade. It is scored after the 16:00 close.</p></section>";
    var asOf = s.stale ? "<p class='note stale-note'>The chart and the comparison with the rule are from the last run" + (s.updated_new_york ? ', ' + e(s.updated_new_york) + ' New York' : '') + ', before your latest change. They update at the next run.</p>' : '';
    var foot = "<p class='note'>The progress section measures from a starting balance of " + money(s.start_balance) + '.</p>'
      + "<span id='ed-data' hidden></span>";
    var vs = versusHtml ? asOf + versusHtml : '', ch = chartHtml ? (versusHtml ? '' : asOf) + chartHtml : '';
    return tiles + empty + last + pend + vs + prog + ch + days + months + idx + alltr + foot;
  }
  // the edit form reads the starting balance from this mark, as it does from the job's view
  function mark(s) { var m = document.getElementById('ed-data'); if (m) { m.dataset.start = s.start_balance.toFixed(2); m.dataset.adj = (s.adjustment || 0).toFixed(2); } }
  window.whLive = {summarize: summarize, load: load, render: render, parse: parse, mark: mark};
})();
"""
