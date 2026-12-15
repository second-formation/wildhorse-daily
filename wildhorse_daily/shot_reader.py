"""Read closed trades from a screenshot of Match-Trader's Closed tab, on the ledger page.

Added on 14 December 2026 at the user's word ("Let's only do the button for close and we will manually enter the fill prices").
The screenshot is read in the browser with Tesseract.js; the picture never leaves the device. For each trade the Closed tab
shows the symbol, the side, TX3's profit, the close time (UTC), the volume and the close price, and at the foot the Total Profit.
The reader does not trust any one read: the index comes from the close price level, each profit is checked against the typed
fill, the lots and the exit, and the lines must add up to TX3's Total Profit. Nothing is saved until the reader confirms the
check screen. The fill prices are still typed by hand at entry.
"""

SHOT_CSS = """
.shot { margin:14px 0; padding:12px 14px; border:1px solid var(--line); border-radius:12px; }
.shot h4 { margin:0 0 6px; } .shot input[type=file] { margin:6px 0; max-width:100%; }
.shot .sh-list { list-style:none; padding:0; margin:8px 0; }
.shot .sh-list li { padding:8px 0; border-top:1px solid var(--line); }
.shot .sh-ok { color:#1f9d55; font-weight:700; } .shot .sh-bad { color:var(--bad, var(--warn)); font-weight:700; }
.shot .sh-sum { font-weight:700; margin:6px 0; }
.shot button { min-height:44px; border-radius:12px; padding:8px 16px; font-weight:700; background:var(--accent); color:var(--bg); border:1px solid var(--accent); }
.shot { background:var(--card); }
"""

SHOT_HTML = """<section class='shot' id='shot' hidden>
<h4>Read your closed trades from a screenshot</h4>
<p class='note'>After the close, take a screenshot of the Closed tab in Match-Trader with every trade of the day and the Total Profit line showing. The page reads it on this device; the picture is not sent anywhere. You check the result before anything is saved.</p>
<input type='file' id='sh-file' accept='image/*'>
<p class='note' id='sh-status' role='status'></p>
<div id='sh-out'></div>
</section>"""

# The parsing and matching core is plain functions on window.whShot, so it can be checked away from the page.
SHOT_CORE_JS = r"""
(function () {
  var LEVEL = [['US500', 1000, 15000], ['NAS100', 15000, 40000], ['US30', 40000, 90000]];  // index by the close price level
  var NAME = {US500: 'S&P 500', NAS100: 'Nasdaq 100', US30: 'Dow 30'};
  var TXSYM = {US500: 'SPX500', NAS100: 'NAS100', US30: 'US30'};
  function byLevel(p) { for (var i = 0; i < LEVEL.length; i++) if (p >= LEVEL[i][1] && p < LEVEL[i][2]) return LEVEL[i][0]; return ''; }
  function symOf(t) {
    var s = t.toUpperCase().replace(/\s+/g, '');
    if (/SPX|SP500|SPX5|PX500/.test(s)) return 'US500';
    if (/NAS|NAS1|AS100/.test(s)) return 'NAS100';
    if (/US30|USSO|US3O|U530/.test(s)) return 'US30';
    return '';
  }
  function sideOf(t) {
    var s = ' ' + t.toLowerCase() + ' ';
    if (/\bbuy\b|\bbuv\b|\bbuj\b/.test(s)) return 'buy';
    if (/\bsel+\b|\bsen\b|\bsell\b|\bse11\b/.test(s)) return 'sell';
    return '';
  }
  // the profit at the end of a header line: "+320.72", "-413.34", "=34.36" (a misread minus), "-41334" (a lost decimal point)
  function profitOf(t) {
    var m = /([+\-=−–—~])?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*[^\d]*$/.exec(t);
    if (!m) return null;
    var digits = m[2].replace(/,/g, ''), sign = m[1] ? (m[1] === '+' ? 1 : -1) : 0;
    var v;
    if (/\./.test(digits)) v = parseFloat(digits);
    else if (digits.length >= 3) v = parseInt(digits, 10) / 100;           // TX3 shows two decimals; the point was lost
    else return null;
    return {abs: v, sign: sign, guessedPoint: !/\./.test(digits)};
  }
  function nyDate(y, mo, d, h, mi, s) {
    var t = new Date(Date.UTC(y, mo - 1, d, h, mi, s)), o = {};
    new Intl.DateTimeFormat('en-US', {timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'})
      .formatToParts(t).forEach(function (p) { o[p.type] = p.value; });
    return {date: o.year + '-' + o.month + '-' + o.day, hm: o.hour + ':' + o.minute};
  }
  // One OCR text to blocks. A block is anchored on its "dd/mm/yyyy hh:mm:ss volume price" line, the steadiest line in the read;
  // the header above it (symbol, side, profit) is read where it can be.
  function parse(text) {
    var lines = text.split(/\n/).map(function (l) { return l.trim(); }).filter(Boolean), out = [], total = null;
    for (var i = 0; i < lines.length; i++) {
      var a = /(\d{2})\/(\d{2})\/(\d{4})\s+(\d{2}):(\d{2}):(\d{2})\s+(\d+[.,]\d{1,2})\s+(\d[\d,]*[.,]\d{1,2})/.exec(lines[i]);
      if (a) {
        var head = '';
        for (var j = i - 1; j >= 0 && j >= i - 3; j--) { if (/close\s*time|volume/i.test(lines[j])) continue; head = lines[j]; break; }
        var price = parseFloat(a[8].replace(/,(\d{1,2})$/, '.$1').replace(/,/g, '')), vol = parseFloat(a[7].replace(',', '.'));
        var ny = nyDate(+a[3], +a[2], +a[1], +a[4], +a[5], +a[6]);
        out.push({index: byLevel(price), readSymbol: symOf(head), side: sideOf(head), profit: profitOf(head), lots: vol, exit: price,
                  utc: a[3] + '-' + a[2] + '-' + a[1] + ' ' + a[4] + ':' + a[5] + ':' + a[6], date: ny.date, nyTime: ny.hm, head: head});
      }
      if (/total\s*prof/i.test(lines[i])) {
        for (var k = i; k < Math.min(lines.length, i + 4); k++) {
          var tm = /([+\-=−–—])?\s*(\d[\d,]*\.\d{2})/.exec(lines[k].replace(/total\s*profit/i, ''));
          if (tm) { total = (tm[1] && tm[1] !== '+' ? -1 : 1) * parseFloat(tm[2].replace(/,/g, '')); break; }
        }
      }
    }
    return {blocks: out, total: total};
  }
  // several reads of the same screenshot into one: blocks are the same trade when their close price, volume and time agree
  function merge(reads) {
    var base = null;
    reads.forEach(function (r) { if (!base || r.blocks.length > base.blocks.length) base = r; });
    if (!base) return {blocks: [], total: null};
    var blocks = base.blocks.map(function (b) { return Object.assign({profits: []}, b); });
    var total = null;
    reads.forEach(function (r) {
      if (total === null && r.total !== null) total = r.total;
      r.blocks.forEach(function (b) {
        var t = null;
        blocks.forEach(function (x) { if (!t && !x._taken && x.exit === b.exit && Math.abs(x.lots - b.lots) < 1e-9 && x.utc === b.utc) t = x; });
        if (!t) return;
        t._taken = true;
        if (b.profit) t.profits.push(b.profit);
        if (!t.side && b.side) t.side = b.side;
        if (!t.readSymbol && b.readSymbol) t.readSymbol = b.readSymbol;
      });
      blocks.forEach(function (x) { delete x._taken; });
    });
    return {blocks: blocks, total: total};
  }
  function n(v) { var x = parseFloat(String(v == null ? '' : v).replace(/[,$ ]/g, '')); return isFinite(x) ? x : null; }
  function tol(p) { return Math.max(0.05, 0.002 * Math.abs(p)); }
  // Blocks to ledger rows. rows: the ledger's rows for any days. Returns one result per block and the rows of the same day
  // with no block, each with what to save and anything to check.
  function match(read, rows) {
    var res = [], used = {}, dates = {};
    read.blocks.forEach(function (b) { dates[b.date] = true; });
    var day = rows.filter(function (r) { return dates[r.date] && r.index !== 'CLOSE' && r.play && r.play !== 'close'; });
    read.blocks.forEach(function (b, bi) {
      var flags = [], cands = day.filter(function (r, i) { r._i = i; return !used[i] && r.date === b.date && r.index === b.index; });
      var row = null;
      [function (r) { return Math.abs((n(r.lots) || 0) - b.lots) < 0.005 && (!b.side || r.side === b.side); },
       function (r) { return Math.abs((n(r.lots) || 0) - b.lots) < 0.005; },
       function (r) { return !b.side || r.side === b.side; }].some(function (ok) { row = cands.filter(ok)[0] || null; return !!row; });
      if (row) used[row._i] = true;
      if (!b.index) flags.push('The close price ' + b.exit + ' is not at any index\'s level.');
      if (b.readSymbol && b.index && b.readSymbol !== b.index) flags.push('The symbol read as ' + TXSYM[b.readSymbol] + ' but the price is at the ' + NAME[b.index] + ' level.');
      var out = {block: b, row: row, flags: flags, save: null};
      if (!row) { flags.push('Your ledger has no ' + (NAME[b.index] || '') + ' trade of ' + b.lots + ' lots on ' + b.date + '. Add it by hand if you took it.'); res.push(out); return; }
      var side = row.side || b.side, d = side === 'sell' ? -1 : 1, pv = n(row.dollars_per_point_1lot) || 1, stop = n(row.stop_points);
      if (b.side && row.side && b.side !== row.side) flags.push('TX3 shows a ' + b.side + '; your ledger has a ' + row.side + '. The ledger\'s side is kept.');
      if (Math.abs((n(row.lots) || 0) - b.lots) >= 0.005) flags.push('TX3 shows ' + b.lots + ' lots; your ledger has ' + (row.lots || 'none') + '. TX3\'s lots are saved.');
      var fill = n(row.fill) !== null ? n(row.fill) : n(row.entry), computed = fill !== null ? d * (b.exit - fill) * pv * b.lots : null;
      // choose the profit: a read that agrees with the prices first, then the read itself, then the prices
      var profit = null, how = '';
      var reads = (b.profits || (b.profit ? [b.profit] : [])).map(function (p) { return p.sign ? p.sign * p.abs : (computed !== null ? (computed >= 0 ? 1 : -1) * p.abs : null); }).filter(function (v) { return v !== null; });
      if (computed !== null) { reads.some(function (v) { if (Math.abs(v - computed) <= tol(v)) { profit = v; how = 'read'; return true; } return false; }); }
      if (profit === null && reads.length) { profit = reads[0]; how = 'read'; if (computed !== null) flags.push('TX3 shows ' + money(profit) + ' but your fill of ' + fill + ' gives ' + money(computed) + '. Check the fill price.'); }
      if (profit === null && computed !== null) { profit = Math.round(computed * 100) / 100; how = 'prices'; out.unread = 'The profit could not be read. ' + cap(money(profit)) + ' is worked out from your fill and TX3\'s close price.'; }
      if (profit === null) { flags.push('Neither the profit nor a fill price is available. Type the trade by hand.'); res.push(out); return; }
      var entry = fill, derived = false;
      if (entry === null) { entry = b.exit - d * profit / (pv * b.lots); derived = true; flags.push('No fill price was typed. The entry ' + entry.toFixed(2) + ' is worked out from TX3\'s profit.'); }
      var pts = d * (b.exit - entry), reason = '16:00 close';
      if (b.nyTime < '15:59') {
        var stopPx = stop ? entry - d * stop : null;
        reason = stopPx !== null && Math.abs(b.exit - stopPx) <= 0.15 * stop ? 'stop' : 'by hand';
        flags.push('Closed at ' + b.nyTime + ' New York, before 16:00: saved as ' + (reason === 'stop' ? 'stopped out' : 'closed by hand') + '.');
      }
      out.save = {lots: String(b.lots), entry: entry.toFixed(2), exit: b.exit.toFixed(2), exit_reason: reason, points: pts.toFixed(2),
                  dollars: profit.toFixed(2), R: stop ? (pts / stop).toFixed(4) : '', side: side, how: how, derived: derived};
      res.push(out);
    });
    var missing = day.filter(function (r, i) { return !used[i]; });
    var sum = res.reduce(function (s, x) { return s + (x.save ? n(x.save.dollars) : 0); }, 0);
    var totalOk = read.total !== null && Math.abs(sum - read.total) < 0.015 + 0.005 * res.length;
    // a profit worked out from the fill is confirmed when every line together adds up to TX3's Total Profit
    res.forEach(function (x) { if (x.unread) { if (totalOk) x.confirmed = 'Worked out from your fill and confirmed by TX3\'s Total Profit.'; else x.flags.push(x.unread); } });
    return {results: res, missing: missing, sum: Math.round(sum * 100) / 100, total: read.total, totalOk: totalOk};
  }
  function money(v) { return (v < 0 ? 'a loss of $' : '$') + Math.abs(v).toFixed(2); }
  function cap(t) { return t.charAt(0).toUpperCase() + t.slice(1); }
  window.whShot = {parse: parse, merge: merge, match: match, money: money, NAME: NAME};
})();
"""

# The page part: load the OCR library on first use, read the picture twice (as it is and in black and white), show the check
# screen, and save to trades.csv. Uses the ledger page's helpers through window.whLedger.
SHOT_JS = r"""
(function () {
  var box = document.getElementById('shot'); if (!box || !window.whLedger || !window.whShot) return;
  var L = window.whLedger, S = window.whShot;
  var file = document.getElementById('sh-file'), st = document.getElementById('sh-status'), out = document.getElementById('sh-out');
  var TJS = 'https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js';
  var OPTS = {workerPath: 'https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/worker.min.js',
              corePath: 'https://cdn.jsdelivr.net/npm/tesseract.js-core@5.1.1',
              langPath: 'https://cdn.jsdelivr.net/npm/@tesseract.js-data/eng@1.0.0/4.0.0_best_int'};
  window.whShotOpts = window.whShotOpts || {};
  function say(t) { st.textContent = t; }
  function el(tag, cls, text) { var x = document.createElement(tag); if (cls) x.className = cls; if (text != null) x.textContent = text; return x; }
  function lib() {
    if (window.Tesseract) return Promise.resolve(window.Tesseract);
    return new Promise(function (ok, bad) {
      var s = document.createElement('script'); s.src = window.whShotOpts.script || TJS;
      s.onload = function () { ok(window.Tesseract); }; s.onerror = function () { bad(new Error('The reader could not be loaded. Check the connection and try again.')); };
      document.head.appendChild(s);
    });
  }
  // the picture in several versions, best first: gray, then black and white at two cuts, then as it is
  function images(f) {
    return new Promise(function (ok, bad) {
      var img = new Image(), url = URL.createObjectURL(f);
      img.onload = function () {
        var c = document.createElement('canvas'); c.width = img.naturalWidth; c.height = img.naturalHeight;
        var g = c.getContext('2d'); g.drawImage(img, 0, 0);
        var plain = c.toDataURL('image/png'), src = g.getImageData(0, 0, c.width, c.height);
        function make(fn) {
          var d = g.createImageData(src.width, src.height), p = d.data, q = src.data;
          for (var i = 0; i < q.length; i += 4) { var v = fn(q[i], q[i + 1], q[i + 2]); p[i] = p[i + 1] = p[i + 2] = v; p[i + 3] = 255; }
          g.putImageData(d, 0, 0); return c.toDataURL('image/png');
        }
        var gray = make(function (r, gr, b) { return Math.round(0.299 * r + 0.587 * gr + 0.114 * b); });
        var bw210 = make(function (r, gr, b) { return Math.min(r, gr, b) < 210 ? 0 : 255; });
        var bw150 = make(function (r, gr, b) { return Math.min(r, gr, b) < 150 ? 0 : 255; });
        URL.revokeObjectURL(url);
        ok([[gray, '3'], [bw210, '3'], [bw150, '3'], [plain, '6']]);
      };
      img.onerror = function () { bad(new Error('That file could not be opened as a picture.')); };
      img.src = url;
    });
  }
  function complete(m) { return m.totalOk && !m.missing.length && m.results.every(function (x) { return x.save && !x.flags.length && !x.unread; }); }
  function draw(m, rows) {
    out.textContent = '';
    var ok = m.totalOk && !m.missing.length && m.results.every(function (x) { return x.save && !x.flags.length; });
    var sum = el('p', 'sh-sum');
    if (m.total === null) sum.appendChild(el('span', 'sh-bad', 'The Total Profit line could not be read, so the lines cannot be checked against it. '));
    else sum.appendChild(el('span', m.totalOk ? 'sh-ok' : 'sh-bad', (m.totalOk ? 'The trades add up to TX3\'s Total Profit, ' : 'The trades add up to ' + S.money(m.sum) + ', not TX3\'s Total Profit of ') + S.money(m.total) + '. '));
    out.appendChild(sum);
    var ul = el('ul', 'sh-list');
    m.results.forEach(function (x) {
      var b = x.block, li = el('li');
      li.appendChild(el('b', null, (S.NAME[b.index] || 'Unknown') + (x.row ? ', ' + ((window.whLedger.PLAYS || {})[x.row.play] || x.row.play) : '')));
      if (x.save) li.appendChild(el('div', null, (x.save.side === 'sell' ? 'Sold ' : 'Bought ') + x.save.lots + ' lots at ' + x.save.entry + ', closed at ' + x.save.exit + ': ' + S.money(+x.save.dollars) + (x.save.R ? ' (' + Math.abs(+x.save.R).toFixed(2) + 'R)' : ', no R without a stop') + '.'));
      if (x.row && x.row.status === 'scored') li.appendChild(el('div', 'note', 'The ledger has ' + S.money(+x.row.dollars || 0) + ' for it now.'));
      if (!x.flags.length && x.save) li.appendChild(el('div', 'sh-ok', x.confirmed || 'Checked against your fill.'));
      x.flags.forEach(function (f) { li.appendChild(el('div', 'sh-bad', f)); });
      ul.appendChild(li);
    });
    m.missing.forEach(function (r) {
      var li = el('li'); li.appendChild(el('b', null, (S.NAME[r.index] || r.index) + ', ' + ((window.whLedger.PLAYS || {})[r.play] || r.play)));
      li.appendChild(el('div', 'sh-bad', 'This trade is in your ledger on ' + r.date + ' but not in the screenshot. If you did not take it, delete it below. If the screenshot cut it off, take one that shows every trade.'));
      ul.appendChild(li);
    });
    out.appendChild(ul);
    var savable = m.results.filter(function (x) { return x.save; });
    if (!savable.length) { say('Nothing could be matched to your ledger.'); return; }
    var btn = el('button', 'ed-save', ok ? 'Save these results' : 'Save anyway, I checked them');
    btn.type = 'button';
    btn.addEventListener('click', function () {
      btn.disabled = true; say('Saving.');
      L.saveRows(function (cur) {
        savable.forEach(function (x) {
          var r = cur.filter(function (c) { return c.date === x.row.date && c.index === x.row.index && (c.play === 'NB') === (x.row.play === 'NB') && c.play === x.row.play; })[0];
          if (!r) return;
          Object.assign(r, {lots: x.save.lots, entry: x.save.entry, exit: x.save.exit, exit_reason: x.save.exit_reason, points: x.save.points,
                            dollars: x.save.dollars, R: x.save.R, status: 'scored', fill_source: 'typed', edited: 'yes', scored_utc: new Date().toISOString().slice(0, 16).replace('T', ' ')});
          if (!r.fill) r.fill = x.save.entry;
          r.note = (r.note ? r.note + ' ' : '') + 'From the TX3 screenshot.';
        });
      }, 'Closed trades from a TX3 screenshot').then(function (msg) {
        say(msg); out.textContent = ''; file.value = '';
        if (window.whShotSaved) window.whShotSaved(Object.keys(savable.reduce(function (o, x) { o[x.row.date] = true; return o; }, {})));
      })
        .catch(function (err) { btn.disabled = false; say(err.message); });
    });
    out.appendChild(btn);
    say(ok ? 'Everything checks. Tap Save.' : 'Check the lines marked in red before you save.');
  }
  file.addEventListener('change', function () {
    var f = file.files && file.files[0]; if (!f) return;
    out.textContent = ''; say('Reading the screenshot. This takes about half a minute the first time.');
    var T, rows;
    L.rows().then(function (r) { rows = r; return lib(); }).then(function (t) { T = t; return images(f); }).then(function (imgs) {
      return T.createWorker('eng', 1, Object.assign({}, OPTS, window.whShotOpts.paths || {})).then(function (w) {
        var texts = [];
        // read version after version, and stop once every line is read and checked
        function next(i) {
          if (i >= imgs.length) return Promise.resolve();
          if (i > 0) say('Reading the screenshot again, another way (' + (i + 1) + ' of ' + imgs.length + ').');
          return w.setParameters({tessedit_pageseg_mode: imgs[i][1]}).then(function () { return w.recognize(imgs[i][0]); }).then(function (r) {
            texts.push(r.data.text);
            var read = S.merge(texts.map(S.parse));
            if (read.blocks.length && complete(S.match(read, rows))) return;
            return next(i + 1);
          });
        }
        return next(0).then(function () { w.terminate(); return texts; });
      });
    }).then(function (texts) {
      window.whShotTexts = texts;
      var read = S.merge(texts.map(S.parse));
      if (!read.blocks.length) { say('No closed trades were found in that picture. Use a screenshot of the Closed tab.'); return; }
      draw(S.match(read, rows), rows);
    }).catch(function (err) { say(err.message || 'The screenshot could not be read.'); });
  });
  if (box.getAttribute('data-mode') === 'step') {
    // on the daily page the reader opens from its step, after the close
    window.whShotOpen = function () { box.hidden = false; out.textContent = ''; say(''); box.scrollIntoView({behavior: 'smooth', block: 'start'}); };
    window.whShotClose = function () { box.hidden = true; };
  } else box.hidden = !L.hasKey();
})();
"""
