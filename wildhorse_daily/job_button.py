"""Buttons that start the daily job from a page: score the ledger and build the day's page.

Both buttons start the same GitHub job (daily.yml), which scores the trades in the ledger and builds the page in one run of
about two minutes. They show only on a device that holds the ledger key, and the key needs Actions read and write on
wildhorse-daily. Added on 14 December 2026 at the user's word, because GitHub has not started the job on its schedule.
"""

JOB_CSS = """
.jobbar { margin-top:14px; border-radius:14px; padding:10px 16px; background:var(--card); border:1px solid var(--line); }
.jobbar .jb-row { display:flex; flex-wrap:wrap; gap:10px; align-items:center; }
.jobbar button { min-height:44px; background:var(--accent); color:var(--bg); border:0; font-weight:700; border-radius:12px; padding:8px 16px; }
.jobbar button[disabled] { opacity:.5; }
.jobbar .jb-out { margin:8px 0 0; color:var(--soft); font-size:.9rem; }
"""

JOB_HTML = "<section class='jobbar' id='jobbar' aria-live='polite' hidden></section>"

JOB_JS = r"""
(function () {
  var box = document.getElementById('jobbar'); if (!box) return;
  var key = ''; try { key = localStorage.getItem('wildhorse-ledger-key') || ''; } catch (err) {}
  if (!key) return;
  var SITE = 'second-formation/wildhorse-daily', reloadMs = 150000;
  var row = document.createElement('div'); row.className = 'jb-row';
  var out = document.createElement('p'); out.className = 'jb-out'; out.setAttribute('role', 'status');
  function mk(label, done) {
    var b = document.createElement('button'); b.type = 'button'; b.textContent = label;
    b.addEventListener('click', function () { start(done); });
    row.appendChild(b); return b;
  }
  var buttons = [mk('Score my trades', 'Scoring has started. Your results show in about two minutes; this page reloads itself then.'),
                 mk("Build today's trades", "The build has started. The new page shows in about two minutes; this page reloads itself then.")];
  function start(done) {
    buttons.forEach(function (b) { b.disabled = true; });
    out.textContent = 'Starting the job.';
    fetch('https://api.github.com/repos/' + SITE + '/actions/workflows/daily.yml/dispatches', {method: 'POST',
      headers: {'Authorization': 'Bearer ' + key, 'Accept': 'application/vnd.github+json'}, body: JSON.stringify({ref: 'main'})})
      .then(function (r) {
        if (r.status === 204) {
          out.textContent = done;
          setTimeout(function () { location.replace(location.pathname + '?t=' + Date.now()); }, reloadMs);
          return;
        }
        buttons.forEach(function (b) { b.disabled = false; });
        out.textContent = (r.status === 403 || r.status === 404 ? 'The ledger key cannot start the job. It needs Actions read and write on wildhorse-daily.' : 'GitHub answered with error ' + r.status + '.') + ' You can start "Wild Horse daily" on GitHub instead.';
      }).catch(function () { buttons.forEach(function (b) { b.disabled = false; }); out.textContent = 'Could not reach GitHub. Check the connection and try again.'; });
  }
  box.appendChild(row); box.appendChild(out);
  out.textContent = 'Both buttons run the same job: it scores the trades in your ledger and builds the page.';
  box.hidden = false;
})();
"""

# The data check at the top of the daily page, added on 14 December 2026 at the user's word: a green check when the page is for
# today or a later day and every index's prices run through the 16:15 close of its last session with nothing missing.
CHECK_CSS = """
.datacheck { margin-top:14px; border-radius:14px; padding:10px 16px; border:2px solid var(--line); background:var(--card); }
.datacheck .dc-line { margin:0; font-weight:700; }
.datacheck ul { margin:6px 0 0; padding-left:20px; font-size:.9rem; }
.datacheck.ok { border-color:#1f9d55; } .datacheck.ok .dc-line { color:#1f9d55; }
.datacheck.bad { border-color:var(--warn); } .datacheck.bad .dc-line { color:var(--warn); }
"""

CHECK_JS = r"""
(function () {
  var box = document.getElementById('datacheck'); if (!box) return;
  var line = box.querySelector('.dc-line');
  function today() {
    try {
      var o = {};
      new Intl.DateTimeFormat('en-US', {timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit'})
        .formatToParts(new Date()).forEach(function (p) { o[p.type] = p.value; });
      return o.year + '-' + o.month + '-' + o.day;
    } catch (err) { return ''; }
  }
  function h12(s) {
    var m = /^(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})$/.exec(s || ''); if (!m) return s;
    var h = +m[2], ap = h < 12 ? 'am' : 'pm'; h = h % 12 || 12;
    return m[1] + ' at ' + h + ':' + m[3] + ap;
  }
  function show() {
    var d = box.dataset.date, built = box.dataset.built, ok = box.dataset.ok === '1', t = today();
    var stale = t && d < t;
    box.className = 'datacheck ' + (ok && !stale ? 'ok' : 'bad');
    if (stale) line.textContent = '✗ Old page. These plays were for ' + d + '. Press Build today\'s trades before 9:30am.';
    else if (!ok) line.textContent = '! The data is not complete for ' + d + '. Do not trade from these numbers until a build shows the green check.';
    else line.textContent = '✓ Current data for ' + d + '. Built ' + h12(built) + ' New York time, with every index through its last 4:15pm close.';
  }
  show();
  setInterval(show, 60000);
})();
"""
