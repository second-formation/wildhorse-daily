"""The rule on a prop firm evaluation: an evaluation is started on every trading day in the history and run to its end.

Rules, as the page's owner gave them from the firm's rule sheet:
  daily drawdown 5%, based on the previous day's high water mark
  overall drawdown 10% of the starting balance
  profit target 10% to pass the stage
The previous day's high water mark is taken as the higher of balance and equity at the end of the previous day.
Every trade is closed by 16:00 New York, so that is the balance the day starts with.
Two views of a loss limit: on end of day balances, and on the worst the day could have looked (every open trade at its stop at once).
Standard library only.
"""
import html
import json
import os
from datetime import date

from . import charts

TARGET, OVERALL, DAILY = 0.10, 0.10, 0.05
RISKS = (0.005, 0.01, 0.015, 0.02)
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def run_one(days, i0, risk, worst=False, keep_path=False):
    """One evaluation started on day i0 of days [(date, R of the day, risk at stake)]. The risk at stake is in units of the risk a
    trade: 1 for each trade and 0.5 for a noon buy. Returns (outcome, trading days used, reason, path)."""
    bal, path = 1.0, []
    for j in range(i0, len(days)):
        d, R, n = days[j]
        day_floor = bal * (1 - DAILY)                      # 5% under the balance the day starts with
        low = bal * (1 - risk * n) if worst else bal       # the worst the day could have looked
        end = bal * (1 + risk * R)
        if keep_path:
            path.append([d.isoformat(), round(100000 * end)])
        if min(low, end) <= day_floor:
            return "failed", j - i0 + 1, "daily", path
        if min(low, end) <= 1 - OVERALL:
            return "failed", j - i0 + 1, "overall", path
        bal = end
        if bal >= 1 + TARGET:
            return "passed", j - i0 + 1, "", path
    return "open", len(days) - i0, "", path


def tally(days, risk, worst=False):
    return [run_one(days, i, risk, worst) for i in range(len(days))]


def block(res):
    n = len(res)
    p = [r for r in res if r[0] == "passed"]
    f = [r for r in res if r[0] == "failed"]
    used = sorted(r[1] for r in p)
    return dict(starts=n, passed=len(p), failed=len(f), open=n - len(p) - len(f),
                failed_daily=sum(1 for r in f if r[2] == "daily"), failed_overall=sum(1 for r in f if r[2] == "overall"),
                median_days=used[len(used) // 2] if used else None)


def compute(days):
    res1 = tally(days, 0.01)
    by_year = {}
    for (d, _, _), r in zip(days, res1):
        by_year.setdefault(d.year, []).append(r)
    out = dict(first=days[0][0].isoformat(), last=days[-1][0].isoformat(), starts=len(days), at_1=block(res1), at_1_worst=block(tally(days, 0.01, True)),
               by_year={y: block(v) for y, v in by_year.items()},
               by_risk={f"{r * 100:g}": dict(end_of_day=block(tally(days, r)), worst=block(tally(days, r, True))) for r in RISKS}, examples=[])
    last_year = days[-1][0].year
    for y in sorted({2022, last_year - 1, last_year}):
        i = next((k for k, (d, _, _) in enumerate(days) if d.year == y), None)
        if i is None:
            continue
        o, used, why, path = run_one(days, i, 0.01, keep_path=True)
        start = [(days[i - 1][0] if i else days[i][0]).isoformat(), 100000]
        out["examples"].append(dict(start=days[i][0].isoformat(), outcome=o, days=used, reason=why, end=path[-1][0], path=[start] + path))
    return out


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def bars_svg(rows, uid, aria):
    """rows: [(label, passed, failed, open)]. One 100% bar a row: passed from the left, then failed, then still open (hatched). The share passed is printed at the right."""
    W, L, R, T, RH, BH = 360, 46, 44, 18, 24, 15
    H = T + RH * len(rows) + 6
    x0, x1 = L, W - R

    def X(share):
        return x0 + (x1 - x0) * share / 100.0

    axis = "".join(f"<text class='c-tick' x='{X(v):.1f}' y='11' text-anchor='{a}'>{v}%</text>" for v, a in ((0, "start"), (50, "middle"), (100, "end")))
    axis += f"<line class='c-grid' x1='{X(50):.1f}' x2='{X(50):.1f}' y1='{T - 3}' y2='{H - 4}'/>"
    out = ""
    for k, (label, p, f, o) in enumerate(rows):
        tot = p + f + o
        sp, sf = pct(p, tot), pct(f, tot)
        y = T + RH * k + (RH - BH) / 2
        tip = f"{label}: {p:,} passed, {f:,} failed, {o:,} still open, of {tot:,} starts"
        seg = f"<rect class='s-track' x='{x0}' y='{y:.1f}' width='{x1 - x0}' height='{BH}' rx='3'/>"
        if p:
            seg += f"<rect class='s-pass' x='{x0}' y='{y:.1f}' width='{X(sp) - x0:.1f}' height='{BH}'/>"
        if f:
            seg += f"<rect class='s-fail' x='{X(sp):.1f}' y='{y:.1f}' width='{X(sp + sf) - X(sp):.1f}' height='{BH}'/>"
        if o:
            seg += f"<rect class='s-open' x='{X(sp + sf):.1f}' y='{y:.1f}' width='{x1 - X(sp + sf):.1f}' height='{BH}' fill='url(#{uid}-hatch)'/>"
        for edge, on in ((sp, p and (f or o)), (sp + sf, f and o)):
            if on:
                seg += f"<line class='s-gap' x1='{X(edge):.1f}' x2='{X(edge):.1f}' y1='{y - 0.5:.1f}' y2='{y + BH + 0.5:.1f}'/>"
        out += (f"<g class='bar' tabindex='0' data-tip='{html.escape(tip)}'><title>{html.escape(tip)}</title>"
                f"<text class='c-lab' x='{x0 - 8}' y='{y + BH / 2 + 4.5:.1f}' text-anchor='end'>{html.escape(str(label))}</text>{seg}"
                f"<text class='c-val' x='{x1 + 7}' y='{y + BH / 2 + 4.5:.1f}'>{sp:.0f}%</text>"
                f"<rect x='0' y='{T + RH * k}' width='{W}' height='{RH}' fill='transparent'/></g>")
    return (f"<svg id='{uid}-svg' viewBox='0 0 {W} {H}' role='img' aria-label='{html.escape(aria)}'>"
            f"<defs><pattern id='{uid}-hatch' width='6' height='6' patternUnits='userSpaceOnUse' patternTransform='rotate(45)'>"
            f"<rect width='6' height='6' class='h-bg'/><line x1='1' y1='0' x2='1' y2='6' class='h-line'/></pattern></defs>{axis}{out}</svg>")


def long_date(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def write_eval(days, path, ask_url=""):
    e = html.escape
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ask = f"<a href='{e(ask_url)}' target='_blank' rel='noopener'>Ask a question</a>" if ask_url else ""
    if len(days) < 250:
        page = TEMPLATE.split("<!--BODY-->")[0] + "<section><p>The history is too short for this test.</p></section></main></body></html>"
        open(path, "w").write(page.replace("@@CHARTCSS@@", charts.CSS).replace("@@ASK@@", ask))
        return None
    r = compute(days)
    a, w = r["at_1"], r["at_1_worst"]
    md = a["median_days"]
    fail_note = (f"{a['failed']:,} starts, all on the 10% overall limit" if a["failed"] and not a["failed_daily"] else f"{a['failed']:,} starts")
    tiles = "".join(f"<div class='tile'><span>{e(x)}</span><b>{e(y)}</b><i>{e(z)}</i></div>" for x, y, z in (
        ("Passed", f"{pct(a['passed'], a['starts']):.0f}%", f"{a['passed']:,} of {a['starts']:,} starts"),
        ("Failed", f"{pct(a['failed'], a['starts']):.0f}%", fail_note),
        ("Still open", f"{pct(a['open'], a['starts']):.0f}%", f"{a['open']:,} starts, not decided when the data ends"),
        ("Median time to pass", f"{md} trading days" if md else "None passed", f"about {md / 21:.0f} months" if md else ""),
    ))
    years = sorted(r["by_year"])
    yrows = [(str(y), r["by_year"][y]["passed"], r["by_year"][y]["failed"], r["by_year"][y]["open"]) for y in years]
    ytable = "".join(f"<tr><th scope='row'>{y}</th><td>{p:,}</td><td>{f:,}</td><td>{o:,}</td><td>{pct(p, p + f + o):.0f}%</td></tr>" for y, p, f, o in yrows)
    rrows, rtable = [], ""
    for k in sorted(r["by_risk"], key=float):
        b, bw = r["by_risk"][k]["end_of_day"], r["by_risk"][k]["worst"]
        rrows.append((f"{k}%", b["passed"], b["failed"], b["open"]))
        mdk = f"{b['median_days']} days" if b["median_days"] else "none passed"
        rtable += (f"<tr><th scope='row'>{k}%</th><td>{pct(b['passed'], b['starts']):.0f}%</td><td>{pct(b['failed'], b['starts']):.0f}%</td>"
                   f"<td>{b['failed_daily']:,}</td><td>{mdk}</td><td>{pct(bw['passed'], bw['starts']):.0f}%</td></tr>")
    ex_html, scripts = "", "<script>" + charts.JS + BAR_JS
    for k, ex in enumerate(r["examples"]):
        uid = f"x{k}"
        svg, pts = charts.line_svg(ex["path"], uid, f"Balance of an evaluation started on {long_date(ex['start'])}",
                                   refs=[(110000, "", "below"), (90000, "", "above")])
        what = (f"Passed on {long_date(ex['end'])}, after {ex['days']} trading days." if ex["outcome"] == "passed" else
                f"Failed on {long_date(ex['end'])}, after {ex['days']} trading days, on the {'daily' if ex['reason'] == 'daily' else '10% overall'} limit." if ex["outcome"] == "failed" else
                f"Still open after {ex['days']} trading days. Neither line has been reached.")
        ex_html += (f"<div><h3>Started on {e(long_date(ex['start']))}</h3><div class='chart'>{svg}<div id='{uid}-tip' class='c-tip'></div></div><p class='note'>{e(what)}</p></div>")
        scripts += f"whChart('{uid}', {json.dumps(pts, separators=(',', ':'))});"
    scripts += "whBars('y1');whBars('r1');</script>"
    page = TEMPLATE.replace("<!--BODY-->", "")
    for k, v in {"@@TILES@@": tiles, "@@YSVG@@": bars_svg(yrows, "y1", "Share of evaluations passed, failed and still open, by the year they were started"),
                 "@@YTABLE@@": ytable, "@@RSVG@@": bars_svg(rrows, "r1", "Share of evaluations passed, failed and still open, by the risk on each trade"),
                 "@@RTABLE@@": rtable, "@@EXAMPLES@@": ex_html, "@@SCRIPTS@@": scripts, "@@FIRST@@": e(long_date(r["first"])), "@@LAST@@": e(long_date(r["last"])),
                 "@@STARTS@@": f"{r['starts']:,}", "@@WORSTPASS@@": f"{pct(w['passed'], w['starts']):.0f}%", "@@WORSTFAIL@@": f"{pct(w['failed'], w['starts']):.0f}%",
                 "@@CHARTCSS@@": charts.CSS, "@@ASK@@": ask}.items():
        page = page.replace(k, v)
    ya = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest_2025_2026.json")))["years_all"]
    page = page.replace("@@LOSTYEARS@@", f"It lost in {sum(1 for r in ya if r['profit'] < 0)} of its {len(ya)} years.")
    open(path, "w").write(page)
    return r


BAR_JS = """
function whBars(uid) {
  var svg = document.getElementById(uid + '-svg'), out = document.getElementById(uid + '-tip');
  if (!svg || !out) return;
  var bars = svg.querySelectorAll('.bar');
  function show(b) { out.textContent = b.getAttribute('data-tip'); for (var i = 0; i < bars.length; i++) bars[i].classList.toggle('on', bars[i] === b); }
  for (var i = 0; i < bars.length; i++) (function (b) {
    b.addEventListener('pointerenter', function () { show(b); }); b.addEventListener('click', function () { show(b); }); b.addEventListener('focus', function () { show(b); });
  })(bars[i]);
}
"""

TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex, nofollow">
<title>Wild Horse on a prop firm evaluation</title>
<style>
:root { color-scheme: light dark; --bg:#f6f5f1; --card:#ffffff; --ink:#1c1b19; --soft:#6b675f; --line:#e3e0d8; --accent:#8a4b12; --fail:#2b7bc0; }
@media (prefers-color-scheme: dark) { :root { --bg:#16150f; --card:#201f18; --ink:#f1eee6; --soft:#a8a397; --line:#35332a; --accent:#cc8d49; --fail:#3a8fd9; } }
* { box-sizing: border-box; } body { margin:0; background:var(--bg); color:var(--ink); font:16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 820px; margin: 0 auto; padding: 26px 18px 56px; }
a { color: var(--accent); }
header h1 { font-size: 1.6rem; margin: 0 0 4px; } header p { margin: 0; color: var(--soft); }
.nav { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:14px; max-width:560px; } .nav a { display:flex; align-items:center; justify-content:center; min-height:48px; padding:10px 14px; border-radius:12px; background:var(--accent); color:var(--bg); font-weight:700; text-decoration:none; text-align:center; line-height:1.25; } .nav a:hover, .nav a:focus-visible { filter:brightness(1.12); outline:2px solid var(--ink); outline-offset:2px; }
section { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 16px 18px 12px; margin-top: 16px; }
h2 { font-size: 1.05rem; margin: 0 0 8px; } h3 { font-size: .8rem; text-transform: uppercase; letter-spacing: .07em; color: var(--soft); margin: 12px 0 6px; }
p { margin: 0 0 8px; } ul { margin: 0 0 6px; padding-left: 22px; } li { margin-bottom: 5px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; margin-bottom: 8px; }
.tile { border: 1px solid var(--line); border-radius: 10px; padding: 8px 10px; }
.tile span { display: block; font-size: .72rem; color: var(--soft); text-transform: uppercase; letter-spacing: .06em; }
.tile b { display: block; font-size: 1.2rem; font-variant-numeric: tabular-nums; } .tile i { font-style: normal; font-size: .82rem; color: var(--soft); }
.note { color: var(--soft); font-size: .88rem; }
table { width: 100%; border-collapse: collapse; font-size: .88rem; font-variant-numeric: tabular-nums; } th, td { text-align: left; padding: 4px 10px 4px 0; border-bottom: 1px solid var(--line); }
thead th { color: var(--soft); font-weight: 600; } tr:last-child th, tr:last-child td { border-bottom: 0; }
.scroll { overflow-x: auto; } table.wide { min-width: 560px; }
.legend { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: .85rem; color: var(--soft); margin: 2px 0 6px; } .legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend i { width: 14px; height: 14px; border-radius: 3px; display: inline-block; } .legend .l-pass { background: var(--accent); } .legend .l-fail { background: var(--fail); }
.legend .l-open { background: repeating-linear-gradient(45deg, var(--soft) 0 2px, var(--bg) 2px 6px); border: 1px solid var(--line); }
.bars { max-width: 560px; }
.s-pass { fill: var(--accent); } .s-fail { fill: var(--fail); } .s-track { fill: var(--bg); } .s-gap { stroke: var(--card); stroke-width: 2; }
.h-bg { fill: var(--bg); } .h-line { stroke: var(--soft); stroke-width: 2; }
.c-lab { fill: var(--ink); font-size: 12.5px; } .c-val { fill: var(--ink); font-size: 12.5px; font-weight: 700; font-variant-numeric: tabular-nums; }
.bar { cursor: pointer; outline: none; } .bar.on .c-lab, .bar:focus .c-lab { font-weight: 700; }
.bar-tip { min-height: 1.4em; font-size: .88rem; color: var(--ink); margin: 2px 0 8px; }
.pair { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 6px 22px; }
details { margin-top: 4px; } summary { cursor: pointer; color: var(--accent); font-size: .9rem; margin-bottom: 6px; }
footer { margin-top: 22px; color: var(--soft); font-size: .85rem; }
@@CHARTCSS@@
</style></head><body><main>
<header><h1>Wild Horse on a prop firm evaluation</h1>
<p>What would have happened if an evaluation had been started on each trading day in the history.</p>
<nav class="nav" aria-label="More pages"><a href="./">Today's plays</a><a href="guide.html">How to use the daily page</a><a href="strategy.html">The strategy</a>@@ASK@@</nav></header>
<!--BODY-->
<section><h2>The rules</h2>
<div class="tiles">
<div class="tile"><span>Profit target</span><b>10%</b><i>Reach it to pass the stage</i></div>
<div class="tile"><span>Overall drawdown</span><b>10%</b><i>Measured from the starting balance</i></div>
<div class="tile"><span>Daily drawdown</span><b>5%</b><i>From the previous day's high water mark</i></div>
</div>
<p class="note">One stage on a $100,000 account, with no time limit. An evaluation is started on each of the @@STARTS@@ trading days from @@FIRST@@ to @@LAST@@ and run until it passes, fails, or the data ends. The strategy is traded as the daily page gives it: at most one trade a day in each of the three indexes, closed by 16:00 New York.</p>
</section>

<section><h2>At 1% risk a trade</h2>
<div class="tiles">@@TILES@@</div>
<p class="note">A firm watches its loss limits inside the day. This history has the account balance at the end of each day only. If every open trade stood at its stop at the same moment, which is the worst a day could look, @@WORSTPASS@@ of the starts pass and @@WORSTFAIL@@ fail. The true figures lie between the two views.</p>
</section>

<section><h2>By the year the evaluation was started</h2>
<div class="legend"><span><i class="l-pass"></i>Passed</span><span><i class="l-fail"></i>Failed</span><span><i class="l-open"></i>Still open when the data ends</span></div>
<div class="chart bars">@@YSVG@@</div>
<p class="bar-tip" id="y1-tip" aria-live="polite">The number at the right is the share that passed. Tap a bar for its counts.</p>
<details><summary>The numbers as a table</summary><div class="scroll"><table><thead><tr><th>Start year</th><th>Passed</th><th>Failed</th><th>Still open</th><th>Share passed</th></tr></thead><tbody>@@YTABLE@@</tbody></table></div></details>
</section>

<section><h2>By the risk on each trade</h2>
<div class="legend"><span><i class="l-pass"></i>Passed</span><span><i class="l-fail"></i>Failed</span><span><i class="l-open"></i>Still open when the data ends</span></div>
<div class="chart bars">@@RSVG@@</div>
<p class="bar-tip" id="r1-tip" aria-live="polite">The number at the right is the share that passed. Tap a bar for its counts.</p>
<div class="scroll"><table class="wide"><thead><tr><th>Risk a trade</th><th>Passed</th><th>Failed</th><th>Of those, failed on the daily limit</th><th>Median time to pass</th><th>Passed, worst case inside the day</th></tr></thead><tbody>@@RTABLE@@</tbody></table></div>
<p class="note">A day has three trades at most, and on days 1 to 15 up to three noon buys at half risk beside them. So the worst day is 4.5 stops' worth. At 1% a trade that is a 4.5% loss, which is inside the 5% daily limit. At 1.5% a trade it is 6.75%, which is past it. Since 13 December 2026 the plan also has a daily cap: a day's total stop risk is at most 90% of the room above $45,000 and at most 4% of the balance, so a day with every stop hit stays above the floor and inside the daily limit.</p>
</section>

<section><h2>Three starts at 1% risk</h2>
<p class="note">Each chart is one evaluation, started on the first trading day of its year. The dashed lines are the $110,000 target and the $90,000 limit.</p>
<div class="pair">@@EXAMPLES@@</div>
</section>

<section><h2>How to read this</h2>
<ul>
<li>It is a backtest. No evaluation has been traded with this rule.</li>
<li>The starts overlap. One bad stretch fails every evaluation that was open during it, so the counts describe the history and are not independent trials.</li>
<li>The previous day's high water mark is taken as the higher of balance and equity at the end of the previous day. Every trade is closed by 16:00 New York, so that is the balance the day starts with.</li>
<li>The rule sheet says the target leads to the next stage. Only this stage is tested here.</li>
<li>The only cost is the spread in the price data. The firm's own spread, commission and fills are left out, and so is any rule on lot size, news or minimum days.</li>
<li>The year by year results of the strategy are on the <a href="strategy.html">strategy page</a>. @@LOSTYEARS@@</li>
</ul></section>

<footer>This page reports a backtest of a rule under one set of evaluation rules. It is not investment advice. Whether to trade it or buy an evaluation is your decision.</footer>
</main>@@SCRIPTS@@</body></html>
"""
