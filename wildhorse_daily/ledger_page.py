"""The reader's own results: a summary of the scored trades in the private ledger, published as docs/ledger.json
and the page docs/ledger.html. The daily page shows the last session and the progress from docs/ledger.json.

The progress is measured against the same prop firm rules as the evaluation page: a 10% profit target and a 10%
overall loss limit on the starting balance, and a 5% daily loss limit on the balance the day starts with.
Standard library only.
"""
import html
import json
import os
from datetime import date, timedelta

from . import charts
from . import engine as E

TARGET, OVERALL, DAILY = 0.10, 0.10, 0.05
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


EDIT_JS = r"""
(function () {
  var REPO = 'second-formation/wildhorse-ledger', SITE = 'second-formation/wildhorse-daily', KEYNAME = 'wildhorse-ledger-key';
  var API = 'https://api.github.com/repos/' + REPO;
  var FIELDS = ['date', 'index', 'label', 'play', 'side', 'lots', 'fill', 'stop_points', 'dollars_per_point_1lot', 'ticked_ny',
                'status', 'fill_source', 'entry', 'exit', 'exit_reason', 'points', 'dollars', 'R', 'scored_utc', 'edited', 'note'];
  var LABELS = {US500: 'S&P 500', NAS100: 'Nasdaq 100', US30: 'Dow 30'};
  var PLAYS = {P1: 'Buy the open', P2: 'Sell the open', P3: 'Follow the first half hour', P4: 'Fade the first half hour', P5: 'Follow the gap', P6: 'Fade the gap', P7: 'Fade the first stretch', '': 'Other'};
  function $(id) { return document.getElementById(id); }
  var box = $('edit'); if (!box) return;
  var statusEl = $('ed-status'), list = $('ed-list'), keyWrap = $('ed-key'), body = $('ed-body'), startIn = $('ed-start');
  var key = ''; try { key = localStorage.getItem(KEYNAME) || ''; } catch (err) {}
  var rows = [], sha = null, setSha = null, settings = {}, dirty = false;
  function say(t) { statusEl.textContent = t; }
  function num(v) { var x = parseFloat(String(v == null ? '' : v).replace(/[,$ ]/g, '')); return isFinite(x) ? x : null; }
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
  function cellOut(v) { v = v == null ? '' : String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
  function toText(rs) { return [FIELDS.join(',')].concat(rs.map(function (r) { return FIELDS.map(function (f) { return cellOut(r[f]); }).join(','); })).join('\n') + '\n'; }
  function dec(b) { var bin = atob(b.replace(/\s/g, '')), u = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return new TextDecoder().decode(u); }
  function enc(t) { var u = new TextEncoder().encode(t), bin = ''; for (var i = 0; i < u.length; i++) bin += String.fromCharCode(u[i]); return btoa(bin); }
  function call(url, method, body) {
    return fetch(url, {method: method || 'GET', cache: 'no-store', headers: {'Authorization': 'Bearer ' + key, 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json'}, body: body ? JSON.stringify(body) : undefined});
  }
  function getFile(name) {
    return call(API + '/contents/' + name).then(function (res) {
      if (res.status === 404) return {text: null, sha: null};
      if (res.status === 401) throw new Error('GitHub did not accept the ledger key. Paste a new key.');
      if (!res.ok) throw new Error('GitHub answered with error ' + res.status + '.');
      return res.json().then(function (j) { return {text: dec(j.content || ''), sha: j.sha}; });
    });
  }
  function putFile(name, text, s, msg) {
    var b = {message: msg, content: enc(text)}; if (s) b.sha = s;
    return call(API + '/contents/' + name, 'PUT', b).then(function (res) {
      if (res.status === 409 || res.status === 422) throw new Error('The ledger changed on another device while you were editing. Reload this page and make the change again.');
      if (res.status === 403) throw new Error('The ledger key cannot write to the ledger. Give it Contents read and write.');
      if (!res.ok) throw new Error('GitHub answered with error ' + res.status + '.');
      return res.json();
    });
  }
  function opt(sel, value, label, cur) { var o = document.createElement('option'); o.value = value; o.textContent = label; if (value === cur) o.selected = true; sel.appendChild(o); }
  function field(card, label, name, value, kind) {
    var w = document.createElement('label'); w.className = 'ed-f'; w.appendChild(document.createTextNode(label));
    var inp;
    if (kind === 'side') { inp = document.createElement('select'); opt(inp, 'buy', 'Buy', value); opt(inp, 'sell', 'Sell', value); }
    else if (kind === 'index') { inp = document.createElement('select'); Object.keys(LABELS).forEach(function (k) { opt(inp, k, LABELS[k], value); }); }
    else if (kind === 'play') { inp = document.createElement('select'); Object.keys(PLAYS).forEach(function (k) { opt(inp, k, PLAYS[k], value); }); }
    else if (kind === 'exit') { inp = document.createElement('select'); opt(inp, '16:00 close', 'Closed at 16:00', value); opt(inp, 'stop', 'Stopped out', value); opt(inp, 'by hand', 'Closed by hand', value); }
    else { inp = document.createElement('input'); inp.value = value == null ? '' : value; inp.autocomplete = 'off';
           if (kind === 'date') inp.type = 'date'; else if (kind === 'text') inp.type = 'text'; else inp.inputMode = 'decimal'; }
    inp.dataset.f = name; w.appendChild(inp); card.appendChild(w); return inp;
  }
  function recalc(card) {
    var g = function (n) { return card.querySelector('[data-f="' + n + '"]'); };
    var d = g('side').value === 'sell' ? -1 : 1, en = num(g('entry').value), ex = num(g('exit').value), lots = num(g('lots').value);
    var pv = num(card._row.dollars_per_point_1lot) || 1, stop = num(g('stop_points').value);
    if (en === null || ex === null || lots === null) return;
    var pts = d * (ex - en);
    g('dollars').value = (pts * pv * lots).toFixed(2);
    if (stop) g('R').value = (pts / stop).toFixed(4);
  }
  function cardFor(r, isNew) {
    var c = document.createElement('div'); c.className = 'ed-card'; c._row = r; c._new = !!isNew;
    var head = document.createElement('p'); head.className = 'ed-h';
    head.textContent = isNew ? 'New trade' : (r.date + ', ' + (r.label || LABELS[r.index] || r.index) + (r.status === 'scored' ? '' : ', waiting to be scored') + (r.edited === 'yes' ? ', edited' : ''));
    c.appendChild(head);
    var grid = document.createElement('div'); grid.className = 'ed-grid'; c.appendChild(grid);
    if (isNew) { field(grid, 'Date', 'date', r.date, 'date'); field(grid, 'Index', 'index', r.index, 'index'); field(grid, 'Play', 'play', r.play, 'play'); }
    field(grid, 'Side', 'side', r.side || 'buy', 'side');
    field(grid, 'Lots', 'lots', r.lots);
    if (r.status === 'scored' || isNew) {
      field(grid, 'Entry price', 'entry', r.entry || r.fill);
      field(grid, 'Exit price', 'exit', r.exit);
      field(grid, 'How it closed', 'exit_reason', r.exit_reason || '16:00 close', 'exit');
      field(grid, 'Stop, points', 'stop_points', r.stop_points);
      field(grid, 'Dollars, after costs', 'dollars', r.dollars);
      field(grid, 'R', 'R', r.R);
    } else {
      field(grid, 'Fill price', 'fill', r.fill);
      field(grid, 'Stop, points', 'stop_points', r.stop_points);
    }
    field(grid, 'Note', 'note', r.note, 'text');
    Array.prototype.forEach.call(c.querySelectorAll('[data-f]'), function (inp) {
      inp.addEventListener('input', function () { dirty = true; if (/^(side|entry|exit|lots|stop_points)$/.test(inp.dataset.f) && c.querySelector('[data-f="dollars"]')) recalc(c); });
      inp.addEventListener('change', function () { dirty = true; });
    });
    var del = document.createElement('button'); del.type = 'button'; del.className = 'ed-del'; del.textContent = isNew ? 'Discard this new trade' : 'Delete this trade';
    del.addEventListener('click', function () {
      if (!isNew && !confirmDelete(c)) return;
      c._deleted = true; c.hidden = true; dirty = true; say(isNew ? 'New trade discarded.' : 'Trade marked for deletion. Tap Save to delete it from the ledger.');
    });
    c.appendChild(del);
    return c;
  }
  function confirmDelete(c) {
    if (c._armed) return true;
    c._armed = true; c.querySelector('.ed-del').textContent = 'Tap again to delete this trade'; return false;
  }
  function draw() {
    list.textContent = '';
    rows.filter(function (r) { return r.index !== 'CLOSE' && r.play !== 'close'; })
        .sort(function (a, b) { return (b.date + b.index).localeCompare(a.date + a.index); })
        .forEach(function (r) { list.appendChild(cardFor(r, false)); });
    startIn.value = settings.start_balance || $('ed-data').dataset.start;
    $('ed-adj').value = settings.adjustment != null ? settings.adjustment : ($('ed-data').dataset.adj || '0');
  }
  function loadAll() {
    say('Reading your ledger.');
    return Promise.all([getFile('trades.csv'), getFile('settings.json')]).then(function (res) {
      rows = res[0].text ? parse(res[0].text) : []; sha = res[0].sha;
      try { settings = res[1].text ? JSON.parse(res[1].text) : {}; } catch (err) { settings = {}; }
      setSha = res[1].sha; dirty = false; draw(); body.hidden = false; keyWrap.hidden = true;
      say(rows.length ? 'Change any number, then tap Save.' : 'The ledger has no trades yet. You can add one by hand.');
    }).catch(function (err) { say(err.message); keyWrap.hidden = false; });
  }
  function collect() {
    var out = rows.filter(function (r) { return r.index === 'CLOSE' || r.play === 'close'; });
    var seen = {}, problem = '';
    Array.prototype.forEach.call(list.querySelectorAll('.ed-card'), function (c) {
      if (c._deleted) return;
      var r = Object.assign({}, c._row), changed = c._new;
      Array.prototype.forEach.call(c.querySelectorAll('[data-f]'), function (inp) {
        var v = inp.value.trim(), f = inp.dataset.f;
        if (inp.tagName === 'INPUT' && inp.inputMode === 'decimal' && v !== '') {
          var n = num(v); if (n === null) { problem = 'One of the numbers is not a number: ' + v; return; }
          if (num(r[f]) === n) return;          // the same number, perhaps written differently: unchanged
          v = String(n);
        }
        if ((r[f] || '') !== v) { r[f] = v; changed = true; }
      });
      if (c._new) {
        if (!r.date || !r.entry || !r.exit || !r.lots) { problem = 'A new trade needs a date, lots, an entry price and an exit price.'; }
        r.label = LABELS[r.index] || r.index; r.status = 'scored'; r.fill = r.entry; r.fill_source = 'typed'; r.dollars_per_point_1lot = r.dollars_per_point_1lot || '1';
      }
      if (changed && (r.status === 'scored' || c._new)) {
        r.edited = 'yes';
        var en = num(r.entry), ex = num(r.exit);
        if (en !== null && ex !== null) r.points = ((r.side === 'sell' ? -1 : 1) * (ex - en)).toFixed(2);
      }
      var k = r.date + '|' + r.index;
      if (seen[k]) problem = 'There are two trades for ' + (r.label || r.index) + ' on ' + r.date + '. The ledger holds one trade an index a day.';
      seen[k] = true;
      out.push(r);
    });
    out.sort(function (a, b) { return (a.date + (a.ticked_ny || '') + a.index).localeCompare(b.date + (b.ticked_ny || '') + b.index); });
    return problem ? {problem: problem} : {rows: out};
  }
  function publishNow() {
    return call('https://api.github.com/repos/' + SITE + '/actions/workflows/daily.yml/dispatches', 'POST', {ref: 'main'}).then(function (res) { return res.status === 204; }).catch(function () { return false; });
  }
  $('ed-save').addEventListener('click', function () {
    var c = collect();
    if (c.problem) { say(c.problem); return; }
    var sb = num(startIn.value), adj = num($('ed-adj').value);
    if ($('ed-adj').value.trim() && adj === null) { say('Results before this ledger is not a number.'); return; }
    if (adj === null) adj = 0;
    say('Saving.');
    var chain = putFile('trades.csv', toText(c.rows), sha, 'Edit the ledger by hand');
    if ((sb && sb > 0 && sb !== num(settings.start_balance)) || adj !== (num(settings.adjustment) || 0)) {
      chain = chain.then(function () { return putFile('settings.json', JSON.stringify(Object.assign({}, settings, {start_balance: sb && sb > 0 ? sb : settings.start_balance, adjustment: adj}), null, 1) + '\n', setSha, 'Set the starting balance'); });
    }
    chain.then(function () { return publishNow(); }).then(function (ok) {
      return loadAll().then(function () {
        say(ok ? 'Saved. The results on this page and the daily page update in about two minutes. Reload then.'
               : 'Saved to your ledger. The results update at the next scheduled run, after the close or before the open. To make them update within minutes, give the ledger key Actions read and write on wildhorse-daily.');
      });
    }).catch(function (err) { say(err.message); });
  });
  $('ed-add').addEventListener('click', function () {
    var today = new Date().toISOString().slice(0, 10);
    var c = cardFor({date: today, index: 'US500', play: '', side: 'buy', lots: '', entry: '', exit: '', exit_reason: '16:00 close', dollars: '', R: '', stop_points: ''}, true);
    list.insertBefore(c, list.firstChild); dirty = true; say('Fill in the new trade, then tap Save.');
  });
  $('ed-connect').addEventListener('click', function () {
    var v = ($('ed-keyin').value || '').trim(); if (!v) { say('Paste the key first.'); return; }
    key = v; $('ed-keyin').value = ''; try { localStorage.setItem(KEYNAME, key); } catch (err) {}
    loadAll();
  });
  box.addEventListener('toggle', function () { if (box.open && key && !rows.length && body.hidden) loadAll(); });
  if (!key) { keyWrap.hidden = false; say('Editing needs your ledger key on this device.'); }
  else getFile('settings.json').then(function (f) {
    var d = {}; try { d = f.text ? JSON.parse(f.text) : {}; } catch (err) {}
    var sb = parseFloat(d.start_balance), pub = parseFloat($('ed-data').dataset.start), adj = parseFloat(d.adjustment) || 0, padj = parseFloat($('ed-data').dataset.adj) || 0;
    if (sb > 0 && (Math.abs(sb - pub) >= 0.005 || Math.abs(adj - padj) >= 0.005)) {
      var n = document.createElement('p'); n.className = 'card stale';
      n.textContent = 'You saved new account numbers: a starting balance of $' + sb.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}) + ' and $' + adj.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}) + ' before the ledger. The figures on this page update at the next run, after the close or before the open.';
      var h = document.querySelector('header'); h.parentNode.insertBefore(n, h.nextSibling);
    }
  }).catch(function () {});
  window.addEventListener('beforeunload', function (ev) { if (dirty) { ev.preventDefault(); ev.returnValue = ''; } });
})();
"""


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def summarize(rows, start_balance, labels, now_ny, adjustment=0.0):
    """rows: the ledger rows. adjustment: results before the ledger began, or any correction to match the platform.
    Returns the summary that the pages read."""
    scored = [r for r in rows if r.get("status") == "scored" and r.get("index") != "CLOSE"]
    pending = [r for r in rows if r.get("index") != "CLOSE" and r.get("play") and r.get("status") in ("", None)]
    unscorable = [r for r in rows if r.get("index") != "CLOSE" and r.get("status") in ("no data", "no session")]
    trades = [dict(date=r["date"], index=r["index"], label=r.get("label") or labels.get(r["index"], r["index"]), play=r.get("play", ""),
                   play_name=E.PLAY_NAME.get(r.get("play", ""), r.get("play", "")), side=r.get("side", ""), lots=f(r.get("lots")),
                   entry=f(r.get("entry")), exit=f(r.get("exit")), exit_reason=r.get("exit_reason", ""), fill_source=r.get("fill_source", ""),
                   points=f(r.get("points")), dollars=round(f(r.get("dollars")), 2), R=round(f(r.get("R")), 4), edited=r.get("edited") == "yes", note=r.get("note", "")) for r in scored]
    trades.sort(key=lambda t: (t["date"], t["index"]))
    first = round(start_balance + adjustment, 2)
    days, bal, peak, max_dd, worst_daily_pct = [], first, max(start_balance, first), max(0.0, -adjustment), 0.0
    for d in sorted({t["date"] for t in trades}):
        ts = [t for t in trades if t["date"] == d]
        dv = round(sum(t["dollars"] for t in ts), 2)
        day_start = bal
        bal = round(bal + dv, 2)
        peak = max(peak, bal)
        max_dd = max(max_dd, peak - bal)
        if dv < 0 and day_start > 0:
            worst_daily_pct = max(worst_daily_pct, -dv / day_start)
        days.append(dict(date=d, trades=len(ts), wins=sum(1 for t in ts if t["dollars"] > 0), dollars=dv,
                         R=round(sum(t["R"] for t in ts), 4), balance=bal))
    streak, kind = 0, ""
    for dd in reversed(days):
        k = "green" if dd["dollars"] > 0 else "red" if dd["dollars"] < 0 else "flat"
        if not kind:
            kind = k
        if k != kind:
            break
        streak += 1
    months = {}
    for t in trades:
        m = months.setdefault(t["date"][:7], dict(month=t["date"][:7], trades=0, wins=0, dollars=0.0, R=0.0))
        m["trades"] += 1; m["wins"] += t["dollars"] > 0; m["dollars"] = round(m["dollars"] + t["dollars"], 2); m["R"] = round(m["R"] + t["R"], 4)
    by_index = {}
    for t in trades:
        m = by_index.setdefault(t["index"], dict(index=t["index"], label=t["label"], trades=0, wins=0, dollars=0.0, R=0.0))
        m["trades"] += 1; m["wins"] += t["dollars"] > 0; m["dollars"] = round(m["dollars"] + t["dollars"], 2); m["R"] = round(m["R"] + t["R"], 4)
    total = round(bal - start_balance, 2)            # all results from the starting balance, those before the ledger included
    n = len(trades)
    return dict(
        updated_new_york=now_ny.strftime("%Y-%m-%d %H:%M"), start_balance=start_balance, adjustment=round(adjustment, 2), balance=bal, total_dollars=total,
        trades_dollars=round(sum(t["dollars"] for t in trades), 2),
        total_R=round(sum(t["R"] for t in trades), 4), trades=n, wins=sum(1 for t in trades if t["dollars"] > 0),
        average_R=round(sum(t["R"] for t in trades) / n, 4) if n else None,
        target=dict(pct=TARGET, dollars=round(start_balance * TARGET, 2), reached_pct=round(total / (start_balance * TARGET), 4) if start_balance else 0),
        overall=dict(pct=OVERALL, floor=round(start_balance * (1 - OVERALL), 2), room=round(bal - start_balance * (1 - OVERALL), 2)),
        daily=dict(pct=DAILY, worst_day_pct=round(worst_daily_pct, 4)),
        max_drawdown=round(max_dd, 2), peak=round(peak, 2), streak=dict(days=streak, kind=kind or "none"),
        best_day=max(days, key=lambda x: x["dollars"]) if days else None, worst_day=min(days, key=lambda x: x["dollars"]) if days else None,
        days=days, months=sorted(months.values(), key=lambda m: m["month"]), by_index=sorted(by_index.values(), key=lambda m: m["index"]),
        trades_list=trades, pending=[dict(date=r["date"], label=r.get("label") or r["index"], play_name=E.PLAY_NAME.get(r.get("play", ""), "")) for r in pending],
        unscorable=len(unscorable))


def e(x):
    return html.escape(str(x), quote=True)


def money(v, signed=False):
    s = f"${abs(v):,.2f}"
    if v < 0:
        return "−" + s
    return ("+" + s) if signed and v > 0 else s


def rr(v):
    return ("−" if v < 0 else "") + f"{abs(v):.2f}R"


def long_date(iso):
    d = date.fromisoformat(iso)
    return f"{d.strftime('%A')} {d.day} {MONTHS[d.month - 1]}"


def short(iso):
    d = date.fromisoformat(iso)
    return f"{d.strftime('%a')} {d.day} {MONTHS[d.month - 1][:3]}"


def how(reason):
    return {"stop": "Stopped out", "by hand": "Closed by hand"}.get(reason, "Closed at 16:00")


def bar(frac, cls=""):
    w = max(0.0, min(1.0, frac)) * 100
    return f"<div class='bar {cls}' role='presentation'><span style='width:{w:.1f}%'></span></div>"


def write_ledger_page(s, path):
    tiles = (f"<div class='tiles'>"
             f"<div><span>Balance</span><b>{money(s['balance'])}</b><small>started at {money(s['start_balance'])}" + (f", {money(s['adjustment'], True)} before the ledger" if s.get('adjustment') else "") + "</small></div>"
             f"<div><span>Profit</span><b class='{'pos' if s['total_dollars'] >= 0 else 'neg'}'>{money(s['total_dollars'], True)}</b><small>{rr(s['total_R'])} from the ledger's trades</small></div>"
             f"<div><span>Trades</span><b>{s['trades']}</b><small>{s['wins']} won" + (f", {s['wins'] / s['trades'] * 100:.0f}%" if s['trades'] else "") + "</small></div>"
             f"<div><span>Average trade</span><b>{rr(s['average_R']) if s['average_R'] is not None else 'none yet'}</b><small>in R</small></div></div>")
    t, o, dl = s["target"], s["overall"], s["daily"]
    lost_frac = max(0.0, -s["total_dollars"]) / (s["start_balance"] * o["pct"]) if s["start_balance"] else 0
    prog = (f"<section class='card'><h3>Progress against the prop firm rules</h3>"
            f"<p><b>Profit target, {t['pct'] * 100:.0f}%:</b> {money(max(0, s['total_dollars']))} of {money(t['dollars'])}, {max(0.0, t['reached_pct']) * 100:.0f}% of the way.</p>{bar(t['reached_pct'], 'good')}"
            f"<p><b>Overall loss limit, {o['pct'] * 100:.0f}%:</b> the balance must stay above {money(o['floor'])}. Room left: {money(o['room'])}.</p>{bar(lost_frac, 'warn')}"
            f"<p><b>Daily loss limit, {dl['pct'] * 100:.0f}%:</b> worst day so far lost {dl['worst_day_pct'] * 100:.2f}% of the balance it started with.</p>{bar(dl['worst_day_pct'] / dl['pct'], 'warn')}"
            f"<p class='note'>Largest drop from a high: {money(s['max_drawdown'])}. "
            + (f"Current run: {s['streak']['days']} {s['streak']['kind']} {'day' if s['streak']['days'] == 1 else 'days'} in a row." if s['streak']['days'] else "")
            + "</p></section>")
    chart, scripts = "", ""
    if len(s["days"]) >= 2:
        pts = [[s["days"][0]["date"], round(s["start_balance"] + s.get("adjustment", 0), 2)]] + [[d["date"], d["balance"]] for d in s["days"]]
        pts[0][0] = (date.fromisoformat(s["days"][0]["date"]) - timedelta(days=1)).isoformat()
        svg, hp = charts.line_svg(pts, "lg", "Your balance after each trading day", refs=[(s["start_balance"], "Start", "below")])
        chart = f"<section class='card'><h3>Your balance after each trading day</h3><div class='chart'>{svg}<div id='lg-tip' class='c-tip'></div></div></section>"
        scripts = "<script>" + charts.JS + "whChart('lg', " + json.dumps(hp, separators=(",", ":")) + ");</script>"
    last = ""
    if s["days"]:
        d = s["days"][-1]
        rows = "".join(f"<li><b>{e(x['label'])}: {e(x['play_name'])}</b><span>{'Bought' if x['side'] == 'buy' else 'Sold'} {x['lots']:.2f} lots at {x['entry']:,.1f}"
                       f"{', the page price' if x['fill_source'] == 'model' else ''}. {how(x['exit_reason'])} at {x['exit']:,.1f}.{' Edited by hand.' if x.get('edited') else ''}</span>"
                       f"<span class='{'pos' if x['dollars'] >= 0 else 'neg'}'>{money(x['dollars'], True)}, {rr(x['R'])}</span></li>"
                       for x in s["trades_list"] if x["date"] == d["date"])
        last = (f"<section class='card'><h3>Last session: {e(long_date(d['date']))}</h3><ul class='tl'>{rows}</ul>"
                f"<p class='tot'>Day total: {money(d['dollars'], True)}, {rr(d['R'])}. Balance after: {money(d['balance'])}.</p></section>")
    pend = ""
    if s["pending"]:
        pend = ("<p class='note'>Waiting to be scored: " + e("; ".join(f"{p['label']} {p['play_name']} on {p['date']}" for p in s["pending"]))
                + ". Trades are scored after the 16:00 close, in the evening or the next morning.</p>")
    def table(rows, first):
        body = "".join(f"<tr><th>{e(first(m))}</th><td>{m['trades']}</td><td>{m['wins']}</td><td class='{'pos' if m['dollars'] >= 0 else 'neg'}'>{money(m['dollars'], True)}</td><td>{rr(m['R'])}</td></tr>" for m in rows)
        return f"<table><thead><tr><th></th><th>Trades</th><th>Won</th><th>Dollars</th><th>R</th></tr></thead><tbody>{body}</tbody></table>"
    months = (f"<section class='card'><h3>By month</h3>{table(reversed(s['months']), lambda m: MONTHS[int(m['month'][5:]) - 1] + ' ' + m['month'][:4])}</section>") if s["months"] else ""
    idx = (f"<section class='card'><h3>By index</h3>{table(s['by_index'], lambda m: m['label'])}</section>") if s["by_index"] else ""
    days = ""
    if s["days"]:
        body = "".join(f"<tr><th>{e(short(d['date']))}</th><td class='{'pos' if d['dollars'] >= 0 else 'neg'}'>{money(d['dollars'], True)}</td><td>{rr(d['R'])}</td><td>${d['balance']:,.0f}</td></tr>" for d in reversed(s["days"]))
        days = f"<section class='card'><h3>Every trading day</h3><table><thead><tr><th>Day</th><th>Dollars</th><th>R</th><th>Balance</th></tr></thead><tbody>{body}</tbody></table></section>"
    alltr = ""
    if s["trades_list"]:
        body = "".join(f"<tr><th>{e(short(x['date']))}</th><td>{e(x['label'])}<br><small>{e(x['play_name'])}, {e(x['side'])} {x['lots']:.2f}</small></td>"
                       f"<td>{x['entry']:,.1f}<br><small>{ {'stop': 'stop', 'by hand': 'by hand'}.get(x['exit_reason'], '16:00') } {x['exit']:,.1f}</small></td>"
                       f"<td class='{'pos' if x['dollars'] >= 0 else 'neg'}'>{money(x['dollars'], True)}<br><small>{rr(x['R'])}</small></td></tr>" for x in reversed(s["trades_list"]))
        alltr = f"<section class='card'><h3>Every trade</h3><table class='trades'><thead><tr><th>Day</th><th>Trade</th><th>In and out</th><th>Result</th></tr></thead><tbody>{body}</tbody></table></section>"
    empty = "" if s["trades"] else "<section class='card'><p>No scored trades yet. Tick a step on the daily page after you place the trade. It is scored after the 16:00 close.</p></section>"
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex, nofollow">
<title>My Wild Horse ledger</title>
<style>
:root {{ color-scheme: light dark; --bg:#f6f5f1; --card:#ffffff; --ink:#1c1b19; --soft:#6b675f; --line:#e3e0d8; --accent:#8a4b12; --good:#2f6b3a; --bad:#9c2b1b; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#16150f; --card:#201f18; --ink:#f1eee6; --soft:#a8a397; --line:#35332a; --accent:#cc8d49; --good:#7fbf86; --bad:#f08a78; }} }}
* {{ box-sizing:border-box; }} body {{ margin:0; background:var(--bg); color:var(--ink); font:16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width:760px; margin:0 auto; padding:26px 18px 60px; }} a {{ color:var(--accent); }}
header h1 {{ font-size:1.7rem; margin:0 0 4px; }} header p {{ margin:0; color:var(--soft); }}
.back {{ display:inline-flex; align-items:center; min-height:44px; padding:8px 16px; margin-top:12px; border-radius:12px; background:var(--accent); color:var(--bg); font-weight:700; text-decoration:none; }}
.tiles {{ display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:18px; }} .tiles div {{ background:var(--card); border:1px solid var(--line); border-radius:14px; padding:12px 14px; }}
.tiles span {{ display:block; font-size:.75rem; text-transform:uppercase; letter-spacing:.06em; color:var(--soft); }} .tiles b {{ display:block; font-size:1.45rem; font-variant-numeric:tabular-nums; }} .tiles small {{ color:var(--soft); }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:14px; padding:14px 16px; margin-top:16px; }}
.card h3 {{ font-size:.8rem; text-transform:uppercase; letter-spacing:.07em; color:var(--soft); margin:0 0 8px; }} .card p {{ margin:10px 0 4px; }}
.bar {{ height:12px; border-radius:6px; background:var(--line); overflow:hidden; }} .bar span {{ display:block; height:100%; border-radius:6px; background:var(--accent); }}
.bar.good span {{ background:var(--good); }} .bar.warn span {{ background:var(--bad); }}
.pos {{ color:var(--good); }} .neg {{ color:var(--bad); }} .note {{ color:var(--soft); font-size:.88rem; }}
.tl {{ list-style:none; margin:0; padding:0; }} .tl li {{ border-top:1px solid var(--line); padding:8px 0; }} .tl li:first-child {{ border-top:0; }} .tl span {{ display:block; }} .tl span:last-child {{ font-weight:700; }}
.tot {{ font-weight:700; }}
table {{ width:100%; border-collapse:collapse; font-size:.88rem; }} td, th {{ text-align:left; padding:6px 4px; border-bottom:1px solid var(--line); font-variant-numeric:tabular-nums; vertical-align:top; }}
tbody th {{ font-weight:600; white-space:nowrap; }} td.pos, td.neg, td:last-child {{ white-space:nowrap; }} td small {{ color:var(--soft); }}
.edit summary {{ cursor:pointer; font-weight:700; }} .ed-f {{ display:block; font-size:.78rem; color:var(--soft); margin-top:8px; }}
.ed-f input, .ed-f select {{ display:block; width:100%; margin-top:3px; padding:8px 10px; font:inherit; font-size:1rem; color:var(--ink); background:var(--bg); border:1.5px solid var(--soft); border-radius:9px; }}
.ed-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:0 10px; }} .ed-card {{ border-top:1px solid var(--line); padding:10px 0; }} .ed-h {{ font-weight:700; margin:0; }}
button {{ font:inherit; padding:9px 14px; border-radius:10px; border:1px solid var(--line); background:var(--bg); color:var(--ink); cursor:pointer; }}
.ed-save {{ background:var(--accent); color:var(--bg); border-color:var(--accent); font-weight:700; }} .ed-actions {{ display:flex; gap:10px; margin:12px 0; }} .ed-actions button {{ flex:1; min-height:44px; }}
.ed-del {{ margin-top:10px; color:var(--bad); }} #ed-key button {{ margin-top:8px; }}
.stale {{ border-left:4px solid var(--accent); font-weight:600; }}
footer {{ margin-top:24px; color:var(--soft); font-size:.85rem; }}
{charts.CSS}</style></head><body><main>
<header><h1>My Wild Horse ledger</h1><p>Updated {e(s['updated_new_york'])} New York time.</p><a class="back" href="index.html">Back to today's plays</a></header>
{tiles}
{empty}{last}{pend}
{prog}
{chart}
{days}{months}{idx}{alltr}
<details class="card edit" id="edit"><summary>Edit the ledger</summary>
<p class="note">Change any number to match your broker: lots, entry, exit, how it closed, dollars after commission and R. Changing a price or the lots works the dollars and R out again; type over them to set them yourself. Trades you edit are never rescored. You can also add a trade you did not tick, or delete one.</p>
<div id="ed-key" hidden><label class="ed-f">Ledger key<input id="ed-keyin" type="password" autocomplete="off" autocapitalize="off" spellcheck="false"></label><button type="button" id="ed-connect">Connect</button></div>
<div id="ed-body" hidden>
<label class="ed-f">Starting balance, $. The account size the prop firm rules are measured from<input id="ed-start" inputmode="decimal" autocomplete="off"></label>
<label class="ed-f">Results before this ledger, $. Losses with a minus sign, for example -3176.20<input id="ed-adj" inputmode="decimal" autocomplete="off"></label>
<div class="ed-actions"><button type="button" id="ed-add">Add a trade</button><button type="button" id="ed-save" class="ed-save">Save</button></div>
<div id="ed-list"></div>
<div class="ed-actions"><button type="button" onclick="document.getElementById('ed-save').click()" class="ed-save">Save</button></div>
</div>
<p class="note" id="ed-status" role="status"></p><span id="ed-data" data-start="{s['start_balance']:.2f}" data-adj="{s.get('adjustment', 0):.2f}" hidden></span></details>
<footer><p>Trades come from the steps ticked on the daily page. Each is scored from your fill price on Dukascopy 15 minute prices: stopped when the price reached the stop, otherwise closed at 16:00. Your broker's prices can differ by a few points and commissions are not included, so your broker statement is the final record.</p>
<p>The progress section uses a {t['pct'] * 100:.0f}% target, a {o['pct'] * 100:.0f}% overall loss limit and a {dl['pct'] * 100:.0f}% daily loss limit on a starting balance of {money(s['start_balance'])}.</p></footer>
</main>{scripts}<script>{EDIT_JS}</script></body></html>
"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(page)
