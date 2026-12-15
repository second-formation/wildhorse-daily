"""The reader's own results: a summary of the scored trades in the private ledger.

Two views are written. The published one, docs/ledger.json and docs/ledger.html, holds percent of the starting balance
and R only: no dollars, no sizes, no notes. The full one, with dollars, is saved in the private ledger repository as
summary.json and ledger_view.html, and a device that has the ledger key reads it from there.

The progress is measured against the same prop firm rules as the evaluation page: a 10% profit target and a 10%
overall loss limit on the starting balance, and a 5% daily loss limit on the balance the day starts with.
Standard library only.
"""
import html
import json
import os
from datetime import date, timedelta

from . import job_button
from . import charts, live_summary, shot_reader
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
  var PLAYS = {P1: 'Buy the open', P2: 'Sell the open', P3: 'Follow the first half hour', P4: 'Fade the first half hour', P5: 'Follow the gap', P6: 'Fade the gap', P7: 'Fade the first stretch', '': 'Other', AS: 'Sell at noon', NB: 'Noon buy'};
  function $(id) { return document.getElementById(id); }
  var box = $('edit'); if (!box) return;
  var statusEl = $('ed-status'), list = $('ed-list'), keyWrap = $('ed-key'), body = $('ed-body'), startIn = $('ed-start');
  var key = ''; try { key = localStorage.getItem(KEYNAME) || ''; } catch (err) {}
  var rows = [], sha = null, setSha = null, settings = {}, dirty = false;
  function say(t) { statusEl.textContent = t; }
  function pubv(n) { var x = $('ed-data'); return x ? (x.dataset[n] || '') : ''; }      // the dollar view, when this device has loaded it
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
    startIn.value = settings.start_balance || pubv('start');
    $('ed-adj').value = settings.adjustment != null ? settings.adjustment : (pubv('adj') || '0');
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
      var k = r.date + '|' + r.index + (r.play === 'NB' ? '|NB' : '');     // the noon buy is a second trade in an index on the same day
      if (seen[k]) problem = 'There are two ' + (r.play === 'NB' ? 'noon buys' : 'trades') + ' for ' + (r.label || r.index) + ' on ' + r.date + '. The ledger holds one play and one noon buy an index a day.';
      seen[k] = true;
      out.push(r);
    });
    out.sort(function (a, b) { return (a.date + (a.ticked_ny || '') + a.index).localeCompare(b.date + (b.ticked_ny || '') + b.index); });
    return problem ? {problem: problem} : {rows: out};
  }
  // for the screenshot reader: read the ledger fresh, change rows, save, start the job
  window.whLedger = {
    PLAYS: PLAYS,
    hasKey: function () { return !!key; },
    rows: function () { return getFile('trades.csv').then(function (f) { return f.text ? parse(f.text) : []; }); },
    saveRows: function (fn, msg) {
      return getFile('trades.csv').then(function (f) {
        var rs = f.text ? parse(f.text) : []; fn(rs);
        return putFile('trades.csv', toText(rs), f.sha, msg);
      }).then(function () {
        if (!body.hidden) loadAll();
        document.dispatchEvent(new Event('wh-ledger-changed'));
        return 'Saved. The balance and the results above are updated.';
      });
    }
  };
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
    chain.then(function () {
      return loadAll().then(function () {
        document.dispatchEvent(new Event('wh-ledger-changed'));
        say('Saved. The balance and the results above are updated.');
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
  else document.addEventListener('wh-private-view', function () { getFile('settings.json').then(function (f) {
    var d = {}; try { d = f.text ? JSON.parse(f.text) : {}; } catch (err) {}
    var sb = parseFloat(d.start_balance), pub = parseFloat(pubv('start')), adj = parseFloat(d.adjustment) || 0, padj = parseFloat(pubv('adj')) || 0;
    if (sb > 0 && pub > 0 && (Math.abs(sb - pub) >= 0.005 || Math.abs(adj - padj) >= 0.005)) {
      var n = document.createElement('p'); n.className = 'card stale';
      n.textContent = 'You saved new account numbers: a starting balance of $' + sb.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}) + ' and $' + adj.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}) + ' before the ledger. The figures on this page update at the next run, after the close or before the open.';
      var h = document.querySelector('header'); h.parentNode.insertBefore(n, h.nextSibling);
    }
  }).catch(function () {}); });
  window.addEventListener('beforeunload', function (ev) { if (dirty) { ev.preventDefault(); ev.returnValue = ''; } });
})();
"""


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def share(v, base):
    return round(v / base, 6) if base else 0.0


# Fields that hold dollars, sizes or the reader's own words. They are left out of everything that is published.
PRIVATE_KEYS = {"start_balance", "adjustment", "balance", "total_dollars", "trades_dollars", "dollars", "floor", "room", "max_drawdown", "peak", "lots", "note"}


def summarize(rows, start_balance, labels, now_ny, adjustment=0.0):
    """rows: the ledger rows. adjustment: results before the ledger began, or any correction to match the platform.
    Returns the full summary, with dollars. Every dollar figure also has a share of the starting balance beside it,
    so that public_view can drop the dollars and keep the shares."""
    scored = [r for r in rows if r.get("status") == "scored" and r.get("index") != "CLOSE"]
    pending = [r for r in rows if r.get("index") != "CLOSE" and r.get("play") and r.get("status") in ("", None)]
    unscorable = [r for r in rows if r.get("index") != "CLOSE" and r.get("status") in ("no data", "no session")]
    no_fill = [r for r in rows if r.get("index") != "CLOSE" and r.get("status") == "no fill"]
    trades = [dict(date=r["date"], index=r["index"], label=r.get("label") or labels.get(r["index"], r["index"]), play=r.get("play", ""),
                   play_name=E.PLAY_NAME.get(r.get("play", ""), r.get("play", "")), side=r.get("side", ""), lots=f(r.get("lots")),
                   entry=f(r.get("entry")), exit=f(r.get("exit")), exit_reason=r.get("exit_reason", ""), fill_source=r.get("fill_source", ""),
                   points=f(r.get("points")), dollars=round(f(r.get("dollars")), 2), pct=share(f(r.get("dollars")), start_balance),
                   R=round(f(r.get("R")), 4), edited=r.get("edited") == "yes", note=r.get("note", "")) for r in scored]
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
        days.append(dict(date=d, trades=len(ts), wins=sum(1 for t in ts if t["dollars"] > 0), dollars=dv, pct=share(dv, start_balance),
                         R=round(sum(t["R"] for t in ts), 4), balance=bal, since_start_pct=share(bal - start_balance, start_balance)))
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
    for m in list(months.values()) + list(by_index.values()):
        m["pct"] = share(m["dollars"], start_balance)
    total = round(bal - start_balance, 2)            # all results from the starting balance, those before the ledger included
    n = len(trades)
    room = round(bal - start_balance * (1 - OVERALL), 2)
    return dict(
        updated_new_york=now_ny.strftime("%Y-%m-%d %H:%M"), start_balance=start_balance, adjustment=round(adjustment, 2), balance=bal, total_dollars=total,
        total_pct=share(total, start_balance), adjustment_pct=share(adjustment, start_balance),
        trades_dollars=round(sum(t["dollars"] for t in trades), 2),
        total_R=round(sum(t["R"] for t in trades), 4), trades=n, wins=sum(1 for t in trades if t["dollars"] > 0),
        average_R=round(sum(t["R"] for t in trades) / n, 4) if n else None,
        target=dict(pct=TARGET, dollars=round(start_balance * TARGET, 2), reached_pct=round(total / (start_balance * TARGET), 4) if start_balance else 0),
        overall=dict(pct=OVERALL, floor=round(start_balance * (1 - OVERALL), 2), room=room, room_pct=share(room, start_balance),
                     lost_frac=round(max(0.0, -total) / (start_balance * OVERALL), 4) if start_balance else 0),
        daily=dict(pct=DAILY, worst_day_pct=round(worst_daily_pct, 4)),
        max_drawdown=round(max_dd, 2), max_drawdown_pct=share(max_dd, start_balance), peak=round(peak, 2), streak=dict(days=streak, kind=kind or "none"),
        best_day=max(days, key=lambda x: x["dollars"]) if days else None, worst_day=min(days, key=lambda x: x["dollars"]) if days else None,
        days=days, months=sorted(months.values(), key=lambda m: m["month"]), by_index=sorted(by_index.values(), key=lambda m: m["index"]),
        trades_list=trades, pending=[dict(date=r["date"], label=r.get("label") or r["index"], play_name=E.PLAY_NAME.get(r.get("play", ""), "")) for r in pending],
        unscorable=len(unscorable),
        no_fill=[dict(date=r["date"], label=r.get("label") or r["index"], play_name=E.PLAY_NAME.get(r.get("play", ""), "")) for r in no_fill])


def public_view(s):
    """The summary without dollars, sizes or notes: percent of the starting balance and R only. This is what is published."""
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in PRIVATE_KEYS}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    out = strip(s)
    out["public"] = True
    return out


def compare(rows, calls, idx=None, day_start=None, plan_risk_pct=None):
    """The reader's scored trades against the calls the page published, over the days the ledger covers.
    rows: ledger rows. calls: rows of the call log. idx: index name to engine.Index, for the rule's side and entry price.
    day_start: date to the balance the day started with, for the size line. Everything it returns is in R, points or percent."""
    # a noon buy is a second trade in an index on the same day, so a trade is named by its day, its index and whether it is the noon buy
    led = {(r["date"], r["index"], r.get("play") == E.NOON_BUY): r for r in rows if r.get("index") != "CLOSE" and r.get("status") == "scored"}
    stamps = [r["date"] for r in rows if r.get("date")]
    if not led or not stamps:
        return dict(ready=False)
    first = min(stamps)
    rule, resolved = {}, []
    for c in calls:
        if c.get("date", "") < first or (c.get("result") or "") == "":
            continue                               # before the ledger began, or a call that is still open
        resolved.append(c["date"])
        try:
            v = float(c["result"])
        except ValueError:
            continue                               # no trade or no session: the rule did not trade
        rule[(c["date"], c["index"], c.get("play") == E.NOON_BUY)] = dict(play=c["play"], R=v, stop=f(c.get("stop_points")))
    last = max(resolved, default=None)             # the last day whose calls have their results
    if last is None:
        return dict(ready=False, waiting=len(led))
    mine = {k: r for k, r in led.items() if k[0] <= last}
    waiting = len(led) - len(mine)                 # scored trades on days whose call has no result yet
    parts = dict(missed=0.0, extra=0.0, side=0.0, fill=0.0, rest=0.0)
    n = dict(called=len(rule), taken=0, missed=0, extra=0, side=0, fills=0)
    gaps, risks, has_prices = {}, [], False
    for k in sorted(set(rule) | set(mine)):
        r, u = rule.get(k), mine.get(k)
        w = E.NOON_BUY_RISK if k[2] else 1.0       # a noon buy is at half risk. Both sides are counted in units of the plan's risk a trade
        if u is None:
            n["missed"] += 1; parts["missed"] -= r["R"]
            continue
        ru = w * f(u.get("R"))
        lots, stop_u, pv = f(u.get("lots")), f(u.get("stop_points")), f(u.get("dollars_per_point_1lot")) or 1.0
        if day_start and day_start.get(k[0]) and lots and stop_u:
            risks.append(lots * stop_u * pv / day_start[k[0]] * 100.0)
        if r is None:
            n["extra"] += 1; parts["extra"] += ru
            continue
        n["taken"] += 1
        diff = ru - r["R"]
        ent = None
        ix = (idx or {}).get(k[1])
        if ix is not None:
            try:
                if k[2]:
                    g = ix.grid.get(date.fromisoformat(k[0])) or {}
                    ent = (1, g[E.S1200][0] + g[E.S1200][3]) if E.S1200 in g and g[E.S1200][3] is not None else None
                else:
                    ent = ix.entry_of(date.fromisoformat(k[0]), r["play"])
            except ValueError:
                ent = None
        d_u = 1 if u.get("side") == "buy" else -1 if u.get("side") == "sell" else 0
        if ent is not None:
            has_prices = True
            d_r, px = ent
            if d_u and d_u != d_r:
                n["side"] += 1; parts["side"] += diff
                continue
            stop = r["stop"] or stop_u
            if u.get("fill_source") == "typed" and stop and f(u.get("entry")):
                pts = d_r * (px - f(u.get("entry")))             # above zero: the reader's fill was better than the rule's price
                n["fills"] += 1; parts["fill"] += w * pts / stop
                gaps.setdefault(k[1], []).append(pts)
                diff -= w * pts / stop
        parts["rest"] += diff
    rule_R, your_R = sum(r["R"] for r in rule.values()), sum((E.NOON_BUY_RISK if k[2] else 1.0) * f(u.get("R")) for k, u in mine.items())
    return dict(ready=True, first=first, last=last, has_prices=has_prices, waiting=waiting,
                called=n["called"], taken=n["taken"], missed=n["missed"], extra=n["extra"], opposite=n["side"], typed_fills=n["fills"],
                rule_R=round(rule_R, 4), your_R=round(your_R, 4), diff=round(your_R - rule_R, 4), parts={k: round(v, 4) for k, v in parts.items()},
                fill_by_index=[dict(index=k, n=len(v), average_points=round(sum(v) / len(v), 2)) for k, v in sorted(gaps.items())],
                risk=dict(yours_pct=round(sum(risks) / len(risks), 3), plan_pct=plan_risk_pct, n=len(risks)) if risks else None)


def e(x):
    return html.escape(str(x), quote=True)


def money(v, signed=False):
    s = f"${abs(v):,.2f}"
    if v < 0:
        return "−" + s
    return ("+" + s) if signed and v > 0 else s


def pc(v, signed=False):
    """A share written as a percent."""
    s = f"{abs(v) * 100:.2f}%"
    if v < 0:
        return "−" + s
    return ("+" + s) if signed and v > 0 else s


def rr(v):
    return ("−" if v < 0 else "") + f"{abs(v):.2f}R"


def effect(v):
    """A difference in R in words."""
    return "no difference" if abs(v) < 0.005 else f"{'a gain' if v > 0 else 'a loss'} of {abs(v):.2f}R"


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


def versus_html(v, labels):
    """The rule and the reader, side by side. It holds R, points and percent only, so it is the same in both views."""
    if not v or not v.get("ready"):
        return ("<section class='card' id='versus'><h3>The rule and you</h3><p>No scored trades yet. Once your first trade is scored, this section sets your trades "
                "beside the calls the page published for the same days.</p></section>")
    p = v["parts"]
    rows = (f"<tr><th>The rule's calls</th><td>{v['called']}</td><td>{rr(v['rule_R'])}</td></tr>"
            f"<tr><th>Your trades</th><td>{v['taken'] + v['extra']}</td><td>{rr(v['your_R'])}</td></tr>"
            f"<tr><th>Difference</th><td></td><td class='{'pos' if v['diff'] >= 0 else 'neg'}'>{rr(v['diff'])}</td></tr>")
    items = [f"<li><b>Calls you did not take: {v['missed']}.</b> Effect: {effect(p['missed'])}.</li>"]
    if v["extra"]:
        items.append(f"<li><b>Trades with no call from the rule: {v['extra']}.</b> Effect: {effect(p['extra'])}.</li>")
    if v["has_prices"]:
        items.append(f"<li><b>Trades on the opposite side to the rule: {v['opposite']}.</b> Effect: {effect(p['side'])}.</li>")
        if v["typed_fills"]:
            per = "; ".join(f"{labels.get(x['index'], x['index'])} {abs(x['average_points']):,.1f} points {'better' if x['average_points'] >= 0 else 'worse'}" for x in v["fill_by_index"])
            items.append(f"<li><b>Your fills against the rule's prices, {v['typed_fills']} typed fills:</b> effect: {effect(p['fill'])}. On average: {e(per)}.</li>")
        else:
            items.append("<li><b>Your fills against the rule's prices:</b> no fill price was typed, so the page's own price was used.</li>")
        items.append(f"<li><b>Exits, stops and the rest:</b> effect: {effect(p['rest'])}.</li>")
    else:
        items.append(f"<li><b>Trades you took that the rule also took:</b> effect: {effect(p['rest'])}. The split by side and fill price needs the price files, which this run did not have.</li>")
    risk = ""
    if v.get("risk"):
        plan = f" The page's risk is {v['risk']['plan_pct']:g}%." if v["risk"].get("plan_pct") else ""
        risk = f"<p><b>Size:</b> your average risk a trade was {v['risk']['yours_pct']:.2f}% of the balance the day started with.{plan}</p>"
    wait = f" {v['waiting']} of your scored trades wait for the rule's result of the same day." if v.get("waiting") else ""
    return (f"<section class='card' id='versus'><h3>The rule and you: {e(short(v['first']))} to {e(short(v['last']))}</h3>"
            f"<table><thead><tr><th></th><th>Trades</th><th>Result</th></tr></thead><tbody>{rows}</tbody></table>"
            f"<p><b>Where the difference came from</b></p><ul class='vs'>{''.join(items)}</ul>{risk}"
            f"<p class='note'>The rule's results count the spread in the price files as the only cost. The parts add up to the difference.{wait}</p></section>")


def sections(s, private, labels=None):
    """The results as HTML. private: with dollars, for a device that has the ledger key. Otherwise percent of the starting balance and R."""
    P, labels = private, labels or {}
    cls = lambda v: "pos" if v >= 0 else "neg"

    def amt(x, signed=True):
        return money(x["dollars"], signed) if P else pc(x["pct"], signed)

    if P:
        tiles = (f"<div class='tiles'>"
                 f"<div><span>Balance</span><b>{money(s['balance'])}</b><small>started at {money(s['start_balance'])}" + (f", {money(s['adjustment'], True)} before the ledger" if s.get('adjustment') else "") + "</small></div>"
                 f"<div><span>Profit</span><b class='{cls(s['total_dollars'])}'>{money(s['total_dollars'], True)}</b><small>{rr(s['total_R'])} from the ledger's trades</small></div>")
    else:
        tiles = (f"<div class='tiles'>"
                 f"<div><span>Profit</span><b class='{cls(s['total_pct'])}'>{pc(s['total_pct'], True)}</b><small>of the starting balance" + (f", {pc(s['adjustment_pct'], True)} of it before the ledger" if s.get('adjustment_pct') else "") + "</small></div>"
                 f"<div><span>From the trades</span><b>{rr(s['total_R'])}</b><small>in R</small></div>")
    tiles += (f"<div><span>Trades</span><b>{s['trades']}</b><small>{s['wins']} won" + (f", {s['wins'] / s['trades'] * 100:.0f}%" if s['trades'] else "") + "</small></div>"
              f"<div><span>Average trade</span><b>{rr(s['average_R']) if s['average_R'] is not None else 'none yet'}</b><small>in R</small></div></div>")
    t, o, dl = s["target"], s["overall"], s["daily"]
    if P:
        p1 = f"{money(max(0, s['total_dollars']))} of {money(t['dollars'])}, {max(0.0, t['reached_pct']) * 100:.0f}% of the way."
        p2 = f"the balance must stay above {money(o['floor'])}. Room left: {money(o['room'])}."
        p4 = f"Largest drop from a high: {money(s['max_drawdown'])}. "
    else:
        p1 = f"{max(0.0, t['reached_pct']) * 100:.0f}% of the way."
        p2 = f"room left is {pc(o['room_pct'])} of the starting balance."
        p4 = f"Largest drop from a high: {pc(s['max_drawdown_pct'])} of the starting balance. "
    prog = (f"<section class='card'><h3>Progress against the prop firm rules</h3>"
            f"<p><b>Profit target, {t['pct'] * 100:.0f}%:</b> {p1}</p>{bar(t['reached_pct'], 'good')}"
            f"<p><b>Overall loss limit, {o['pct'] * 100:.0f}%:</b> {p2}</p>{bar(o['lost_frac'], 'warn')}"
            f"<p><b>Daily loss limit, {dl['pct'] * 100:.0f}%:</b> worst day so far lost {dl['worst_day_pct'] * 100:.2f}% of the balance it started with.</p>{bar(dl['worst_day_pct'] / dl['pct'], 'warn')}"
            f"<p class='note'>{p4}"
            + (f"Current run: {s['streak']['days']} {s['streak']['kind']} {'day' if s['streak']['days'] == 1 else 'days'} in a row." if s['streak']['days'] else "")
            + "</p></section>")
    chart = ""
    if len(s["days"]) >= 2:
        day0 = (date.fromisoformat(s["days"][0]["date"]) - timedelta(days=1)).isoformat()
        if P:
            pts = [[day0, round(s["start_balance"] + s.get("adjustment", 0), 2)]] + [[d["date"], d["balance"]] for d in s["days"]]
            svg, hp = charts.line_svg(pts, "lg", "Your balance after each trading day", refs=[(s["start_balance"], "Start", "below")])
            title = "Your balance after each trading day"
        else:
            pts = [[day0, round(s.get("adjustment_pct", 0) * 100, 4)]] + [[d["date"], round(d["since_start_pct"] * 100, 4)] for d in s["days"]]
            svg, hp = charts.line_svg(pts, "lg", "Your result after each trading day, in percent of the starting balance", refs=[(0.0, "Start", "below")], unit="%")
            title = "Your result after each trading day, in percent of the starting balance"
        chart = (f"<section class='card'><h3>{title}</h3><div class='chart' id='lg-chart' data-pts='{e(json.dumps(hp, separators=(',', ':')))}'>{svg}"
                 "<div id='lg-tip' class='c-tip'></div></div></section>")
    last = ""
    if s["days"]:
        d = s["days"][-1]

        def line(x):
            size = f" {x['lots']:.2f} lots" if P else ""
            return (f"<li><b>{e(x['label'])}: {e(x['play_name'])}</b><span>{'Bought' if x['side'] == 'buy' else 'Sold'}{size} at {x['entry']:,.1f}"
                    f"{', the page price' if x['fill_source'] == 'model' else ''}. {how(x['exit_reason'])} at {x['exit']:,.1f}.{' Edited by hand.' if x.get('edited') else ''}</span>"
                    f"<span class='{cls(x['R'] if not P else x['dollars'])}'>{amt(x)}, {rr(x['R'])}</span></li>")
        rows = "".join(line(x) for x in s["trades_list"] if x["date"] == d["date"])
        after = f" Balance after: {money(d['balance'])}." if P else f" Since the start: {pc(d['since_start_pct'], True)}."
        last = (f"<section class='card'><h3>Last session: {e(long_date(d['date']))}</h3><ul class='tl'>{rows}</ul>"
                f"<p class='tot'>Day total: {amt(d)}, {rr(d['R'])}.{after}</p></section>")
    pend = ""
    if s["pending"]:
        pend = ("<p class='note'>Waiting to be scored: " + e("; ".join(f"{p['label']} {p['play_name']} on {p['date']}" for p in s["pending"]))
                + ". Trades are scored after the 16:00 close, in the evening or the next morning.</p>")
    if s.get("no_fill"):
        pend += ("<p class='note'>Not scored, no fill price: " + e("; ".join(f"{p['label']} {p['play_name']} on {p['date']}" for p in s["no_fill"]))
                 + ". Type the entry and exit under Edit the ledger, or delete the trade if you did not take it.</p>")
    head = "Dollars" if P else "Percent"

    def table(rows, first):
        body = "".join(f"<tr><th>{e(first(m))}</th><td>{m['trades']}</td><td>{m['wins']}</td><td class='{cls(m['R'] if not P else m['dollars'])}'>{amt(m)}</td><td>{rr(m['R'])}</td></tr>" for m in rows)
        return f"<table><thead><tr><th></th><th>Trades</th><th>Won</th><th>{head}</th><th>R</th></tr></thead><tbody>{body}</tbody></table>"
    months = (f"<section class='card'><h3>By month</h3>{table(reversed(s['months']), lambda m: MONTHS[int(m['month'][5:]) - 1] + ' ' + m['month'][:4])}</section>") if s["months"] else ""
    idx = (f"<section class='card'><h3>By index</h3>{table(s['by_index'], lambda m: m['label'])}</section>") if s["by_index"] else ""
    days = ""
    if s["days"]:
        body = "".join(f"<tr><th>{e(short(d['date']))}</th><td class='{cls(d['R'] if not P else d['dollars'])}'>{amt(d)}</td><td>{rr(d['R'])}</td>"
                       f"<td>{'$' + format(d['balance'], ',.0f') if P else pc(d['since_start_pct'], True)}</td></tr>" for d in reversed(s["days"]))
        days = (f"<section class='card'><h3>Every trading day</h3><table><thead><tr><th>Day</th><th>{head}</th><th>R</th><th>{'Balance' if P else 'Since the start'}</th></tr></thead>"
                f"<tbody>{body}</tbody></table></section>")
    alltr = ""
    if s["trades_list"]:
        body = "".join(f"<tr><th>{e(short(x['date']))}</th><td>{e(x['label'])}<br><small>{e(x['play_name'])}, {e(x['side'])}{' ' + format(x['lots'], '.2f') if P else ''}</small></td>"
                       f"<td>{x['entry']:,.1f}<br><small>{ {'stop': 'stop', 'by hand': 'by hand'}.get(x['exit_reason'], '16:00') } {x['exit']:,.1f}</small></td>"
                       f"<td class='{cls(x['R'] if not P else x['dollars'])}'>{amt(x)}<br><small>{rr(x['R'])}</small></td></tr>" for x in reversed(s["trades_list"]))
        alltr = f"<section class='card'><h3>Every trade</h3><table class='trades'><thead><tr><th>Day</th><th>Trade</th><th>In and out</th><th>Result</th></tr></thead><tbody>{body}</tbody></table></section>"
    empty = "" if s["trades"] else "<section class='card'><p>No scored trades yet. Tick a step on the daily page after you place the trade. It is scored after the 16:00 close.</p></section>"
    foot = ""
    if P:
        foot = (f"<p class='note'>The progress section measures from a starting balance of {money(s['start_balance'])}.</p>"
                f"<span id='ed-data' data-start='{s['start_balance']:.2f}' data-adj='{s.get('adjustment', 0):.2f}' hidden></span>")
    return f"{tiles}\n{empty}{last}{pend}\n{versus_html(s.get('versus'), labels)}\n{prog}\n{chart}\n{days}{months}{idx}{alltr}\n{foot}"


VIEW_MARK = "<!-- wild horse ledger view -->"


def private_fragment(s, labels=None):
    """The same results with dollars. It is saved in the private ledger and read by a device that has the ledger key."""
    return VIEW_MARK + "\n" + sections(s, True, labels) + "\n"


VIEW_JS = r"""
(function () {
  var KEYNAME = 'wildhorse-ledger-key', API = 'https://api.github.com/repos/second-formation/wildhorse-ledger', MARK = '<!-- wild horse ledger view -->';
  var main = document.getElementById('lg-main'), modeEl = document.getElementById('lg-mode');
  function chart() { var c = document.getElementById('lg-chart'); if (c && window.whChart) { try { whChart('lg', JSON.parse(c.getAttribute('data-pts'))); } catch (err) {} } }
  chart();
  var key = ''; try { key = localStorage.getItem(KEYNAME) || ''; } catch (err) {}
  if (!key || !main) return;
  function raw(name) {
    return fetch(API + '/contents/' + name, {cache: 'no-store', headers: {'Authorization': 'Bearer ' + key, 'Accept': 'application/vnd.github.raw+json'}})
      .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.text(); });
  }
  // the job's dollar view gives the balance chart and the comparison with the rule; the rest is worked out here from the ledger
  function show() {
    var frag = raw('ledger_view.html').catch(function () { return ''; }), base = raw('summary.json').then(JSON.parse).catch(function () { return null; });
    return Promise.all([frag, base]).then(function (res) {
      var t = res[0] && res[0].indexOf(MARK) === 0 ? res[0] : '', box = document.createElement('div');
      box.innerHTML = t;
      var c = box.querySelector('#lg-chart'), v = box.querySelector('#versus');
      var chartHtml = c ? c.closest('section').outerHTML : '', versusHtml = v ? v.outerHTML : '';
      if (!window.whLive) throw new Error('no live view');
      return window.whLive.load(key, res[1]).then(function (s) {
        main.innerHTML = window.whLive.render(s, chartHtml, versusHtml); window.whLive.mark(s); chart();
        if (modeEl) modeEl.textContent = 'Dollars are shown because this device has your ledger key. Other devices see percent and R only.';
        document.dispatchEvent(new Event('wh-private-view'));
      }).catch(function () {
        if (!t) throw new Error('no view');
        main.innerHTML = t; chart();
        if (modeEl) modeEl.textContent = 'Dollars are shown as of the last run. Your latest changes could not be read from the ledger.';
        document.dispatchEvent(new Event('wh-private-view'));
      });
    }).catch(function () { if (modeEl) modeEl.textContent = 'Percent and R are shown. The dollar view could not be read from your private ledger.'; });
  }
  show();
  document.addEventListener('wh-ledger-changed', show);
})();
"""


def write_ledger_page(s, path, labels=None):
    """The published page: percent and R only. s is the public view. A device with the ledger key swaps in the dollar view."""
    if not s.get("public"):
        s = public_view(s)
    t, o, dl = s["target"], s["overall"], s["daily"]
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
.tot {{ font-weight:700; }} .vs {{ margin:4px 0 6px; padding-left:20px; }} .vs li {{ margin-bottom:5px; }}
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
{charts.CSS}{job_button.JOB_CSS}{shot_reader.SHOT_CSS}</style></head><body><main>
<header><h1>My Wild Horse ledger</h1><p>Updated {e(s['updated_new_york'])} New York time.</p><a class="back" href="index.html">Back to today's plays</a></header>
<p class="note" id="lg-mode" role="status">Percent of the starting balance and R are shown. Dollars show on a device that has your ledger key.</p>
<div id="lg-main">
{sections(s, False, labels)}
</div>
{shot_reader.SHOT_HTML.replace("class='shot'", "class='card shot'")}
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
<p class="note" id="ed-status" role="status"></p></details>
<footer><p>Trades come from the steps ticked on the daily page. Each is scored from your fill price on Dukascopy 15 minute prices: stopped when the price reached the stop, otherwise closed at 16:00. Your broker's prices can differ by a few points and commissions are not included, so your broker statement is the final record.</p>
<p>The progress section uses a {t['pct'] * 100:.0f}% target, a {o['pct'] * 100:.0f}% overall loss limit and a {dl['pct'] * 100:.0f}% daily loss limit, all measured from the starting balance. This page is published with percent and R only. Dollar amounts stay in the private ledger.</p></footer>
</main><script>{charts.JS}</script><script>{live_summary.LIVE_JS}</script><script>{VIEW_JS}</script><script>{EDIT_JS}</script><script>{shot_reader.SHOT_CORE_JS}</script><script>{shot_reader.SHOT_JS}</script></body></html>
"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(page)
