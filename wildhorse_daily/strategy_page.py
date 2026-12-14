"""The strategy on one page: what it is, its backtest results for 2025 and 2026, and how to trade it.

The page is rebuilt on every run so that the tables shown are the tables in force.
The results block comes from backtest_2025_2026.json, a fixed record of the backtest.
"""
import html
import json
import os
from datetime import date, datetime

from . import engine as E

HERE = os.path.dirname(os.path.abspath(__file__))
BACKTEST = os.path.join(HERE, "backtest_2025_2026.json")
INDEX_LABEL = {"US500": "S&P 500", "NAS100": "Nasdaq 100", "US30": "Dow 30"}
PLAY_DOES = [
    ("P1", "At 09:30, buy."),
    ("P2", "At 09:30, sell."),
    ("P3", "At 10:00, buy if price is above the 09:30 price. Sell if it is below."),
    ("P4", "At 10:00, sell if price is above the 09:30 price. Buy if it is below."),
    ("P5", "At 09:30, buy if price is above yesterday's 16:00 close. Sell if it is below."),
    ("P6", "At 09:30, sell if price is above yesterday's 16:00 close. Buy if it is below."),
    ("P7", "From 09:45 to 15:00, at the first 15 minute close more than 2 ATR(14) from the average of the last 20 closes, "
           "trade back toward the average. No stretch means no trade."),
    (E.SALE, "Between 11:30 and 12:00, sell. Only on sessions from the 16th of the month to the third Friday."),
]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def money(v):
    return f"${v:,.0f}"


def gain_words(v):
    return f"{money(v)} gain" if v >= 0 else f"{money(-v)} loss"


def r_words(v):
    return f"{v:.1f}R" if v >= 0 else f"{abs(v):.1f}R loss"


def chart_svg(curve):
    """One line: the balance through both years. Returns the svg and the points for the hover layer."""
    W, H, L, R, T, B = 470, 220, 44, 70, 12, 26
    d0, d1 = date.fromisoformat(curve[0][0]), date.fromisoformat(curve[-1][0])
    span = (d1 - d0).days
    top = max(v for _, v in curve)
    step = 20000 if top <= 180000 else 50000
    lo, hi = 95000, step * (int(top // step) + 1)          # the scale follows the curve's high
    levels = list(range(100000, hi + 1, step))

    def X(d):
        return L + (W - L - R) * (date.fromisoformat(d) - d0).days / span

    def Y(v):
        return T + (H - T - B) * (1 - (v - lo) / (hi - lo))

    pts = [(round(X(d), 1), round(Y(v), 1), d, v) for d, v in curve]
    path = "M" + " L".join(f"{x},{y}" for x, y, _, _ in pts)
    grid = "".join(f"<line class='grid' x1='{L}' x2='{W - R}' y1='{Y(v):.1f}' y2='{Y(v):.1f}'/>"
                   f"<text class='tick' x='{L - 8}' y='{Y(v) + 4:.1f}' text-anchor='end'>${v // 1000}k</text>" for v in levels)
    ticks = "".join(f"<text class='tick' x='{X(d):.1f}' y='{H - 8}' text-anchor='{a}'>{t}</text>"
                    for d, t, a in (("2025-01-01", "Jan 2025", "start"), ("2025-07-01", "Jul 2025", "middle"), ("2026-01-01", "Jan 2026", "middle"), ("2026-07-01", "Jul 2026", "middle")))
    yx = X("2026-01-01")
    ex, ey, _, ev = pts[-1]
    svg = (f"<svg id='curve' viewBox='0 0 {W} {H}' role='img' aria-label='Backtest balance from $100,000 on 2 January 2025 to {money(ev)} on 10 December 2026'>"
           f"{grid}<line class='grid' x1='{yx:.1f}' x2='{yx:.1f}' y1='{T}' y2='{H - B}' stroke-dasharray='3 4'/>{ticks}"
           f"<path class='line' d='{path}'/>"
           f"<line id='hairline' class='hair' x1='0' x2='0' y1='{T}' y2='{H - B}' visibility='hidden'/>"
           f"<circle id='hairdot' class='dot' r='4' cx='0' cy='0' visibility='hidden'/>"
           f"<circle class='dot' r='4' cx='{ex}' cy='{ey}'/>"
           f"<text class='end' x='{ex + 8}' y='{ey + 4}'>{money(ev)}</text>"
           f"<rect id='hit' x='{L}' y='{T}' width='{W - L - R}' height='{H - T - B}' fill='transparent'/></svg>")
    return svg, [[x, y, d, v] for x, y, d, v in pts]


def long_date(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def write_strategy(o, tabs, path, backtest_path=BACKTEST):
    e = html.escape
    bt = json.load(open(backtest_path))
    curve = [list(p) for p in bt["curve"]]
    svg, pts = chart_svg(curve)

    plays = "".join(f"<tr><th scope='row'>{e(E.PLAY_NAME[p])}</th><td>{e(t)}</td></tr>" for p, t in PLAY_DOES)
    order = [i for i in ("US500", "NAS100", "US30") if i in tabs["tables"]]
    head = "".join(f"<th>{e(INDEX_LABEL.get(i, i))}</th>" for i in order)
    trows = ""
    for s in range(6):
        cells = "".join(f"<td>{e(E.PLAY_NAME.get(tabs['tables'][i].get(str(s)) or '', 'No trade'))}</td>" for i in order)
        trows += f"<tr><th scope='row'>{e(E.STATE_NAME[s])}</th>{cells}</tr>"
    ty, tm = tabs["month"].split("-")
    month_words = f"{MONTHS[int(tm) - 1]} {ty}"

    y1, y2 = bt["years"]
    tiles = "".join(f"<div class='tile'><span>{e(a)}</span><b>{e(b)}</b><i>{e(c)}</i></div>" for a, b, c in (
        (y1["label"], gain_words(y1["profit"]), f"{y1['trades']} trades, {y1['R']:.1f}R"),
        (y2["label"], gain_words(y2["profit"]), f"{y2['trades']} trades, {y2['R']:.1f}R"),
        ("Largest drawdown", f"{bt['drawdown']}%", "both years run together"),
        ("Worst day", f"{bt['worst_day_R']}% loss", "all three trades stopped"),
        ("Average trade", f"{bt['avg_R']}R", f"{bt['trades']:,} trades"),
        ("Winning trades", f"{bt['wins']}%", f"{bt['months_gained']} of {bt['months']} months gained"),
    ))
    q = dict(bt["quarters"])
    qrows = "".join(f"<tr><th scope='row'>{y}</th>" + "".join(f"<td>{e(r_words(q[f'{y} Q{k}']))}</td>" for k in (1, 2, 3, 4)) + "</tr>" for y in ("2025", "2026"))
    ya = bt["years_all"]
    half = (len(ya) + 1) // 2
    ytabs = "".join("<table><thead><tr><th>Year</th><th>Result</th><th>Drawdown</th></tr></thead><tbody>"
                    + "".join(f"<tr><th scope='row'>{e(r['label'])}</th><td>{e(gain_words(r['profit']))}</td><td>{r['drawdown']}%</td></tr>" for r in part)
                    + "</tbody></table>" for part in (ya[:half], ya[half:]))
    won = sum(1 for r in ya if r["profit"] > 0)
    ysum = f"{won} of the {len(ya)} years gained and {len(ya) - won} lost."

    ex = next((c for c in o["calls"] if c.get("stop_points")), None)
    example = ""
    if ex:
        risk = o["balance"] * o["risk"]
        example = (f" Example from the latest page: the {e(ex['label'])} stop is {ex['stop_points']:,.1f} points, so on {money(o['balance'])} "
                   f"the size is {money(risk)} divided by {ex['stop_points']:,.1f}, which is ${ex['dollars_per_point']:,.2f} a point.")
    page = TEMPLATE
    for k, v in {
        "@@PLAYS@@": plays, "@@THEAD@@": head, "@@TROWS@@": trows, "@@MONTH@@": e(month_words), "@@TILES@@": tiles, "@@SVG@@": svg,
        "@@POINTS@@": json.dumps(pts, separators=(",", ":")), "@@QROWS@@": qrows, "@@YTABS@@": ytabs, "@@YSUM@@": e(ysum), "@@EXAMPLE@@": example,
        "@@THROUGH@@": e(long_date(bt["through"])), "@@END@@": money(bt["end_balance"]),
        "@@UPDATED@@": e(o["generated_new_york"]),
    }.items():
        page = page.replace(k, v)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(page)


TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex, nofollow">
<title>Wild Horse: the strategy on one page</title>
<style>
:root { color-scheme: light dark; --bg:#f6f5f1; --card:#ffffff; --ink:#1c1b19; --soft:#6b675f; --line:#e3e0d8; --accent:#8a4b12; }
@media (prefers-color-scheme: dark) { :root { --bg:#16150f; --card:#201f18; --ink:#f1eee6; --soft:#a8a397; --line:#35332a; --accent:#cc8d49; } }
* { box-sizing: border-box; } html { font-size: 15px; } body { margin:0; background:var(--bg); color:var(--ink); font:1rem/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 1040px; margin: 0 auto; padding: 24px 18px 48px; }
a { color: var(--accent); }
.nav { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:14px; max-width:560px; } .nav a { display:flex; align-items:center; justify-content:center; min-height:48px; padding:10px 14px; border-radius:12px; background:var(--accent); color:var(--bg); font-weight:700; text-decoration:none; text-align:center; line-height:1.25; } .nav a:hover, .nav a:focus-visible { filter:brightness(1.12); outline:2px solid var(--ink); outline-offset:2px; }
header h1 { font-size: 1.7rem; margin: 0 0 2px; } header p { margin: 0; color: var(--soft); }
.cols { display: grid; gap: 16px; grid-template-columns: repeat(auto-fit, minmax(330px, 1fr)); margin-top: 18px; align-items: start; }
.years { display: grid; gap: 0 22px; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); margin-bottom: 6px; } .years td, .years th { white-space: nowrap; }
.two { display: grid; gap: 8px 28px; grid-template-columns: repeat(auto-fit, minmax(330px, 1fr)); align-items: start; }
section { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 16px 18px 14px; }
section.wide { margin-top: 16px; }
h2 { font-size: 1.05rem; margin: 0 0 8px; } h3 { font-size: .8rem; text-transform: uppercase; letter-spacing: .07em; color: var(--soft); margin: 14px 0 6px; }
p { margin: 0 0 8px; } ol, ul { margin: 0 0 8px; padding-left: 20px; } li { margin-bottom: 4px; }
table { width: 100%; border-collapse: collapse; font-size: .88rem; } th, td { text-align: left; vertical-align: top; padding: 4px 8px 4px 0; border-bottom: 1px solid var(--line); }
thead th { color: var(--soft); font-weight: 600; } tbody th { font-weight: 600; } tr:last-child th, tr:last-child td { border-bottom: 0; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 8px; margin-bottom: 10px; }
.tile { border: 1px solid var(--line); border-radius: 10px; padding: 8px 10px; }
.tile span { display: block; font-size: .72rem; color: var(--soft); text-transform: uppercase; letter-spacing: .06em; }
.tile b { display: block; font-size: 1.15rem; font-variant-numeric: tabular-nums; } .tile i { font-style: normal; font-size: .8rem; color: var(--soft); }
.chart { position: relative; margin: 4px 0 6px; } svg { display: block; width: 100%; height: auto; }
.grid { stroke: var(--line); stroke-width: 1; } .tick { fill: var(--soft); font-size: 12px; } .end { fill: var(--ink); font-size: 13px; font-weight: 600; }
.line { fill: none; stroke: var(--accent); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
.dot { fill: var(--accent); stroke: var(--card); stroke-width: 2; } .hair { stroke: var(--soft); stroke-width: 1; }
#tip { position: absolute; top: 0; left: 0; pointer-events: none; background: var(--ink); color: var(--bg); font-size: .78rem; padding: 3px 7px; border-radius: 6px; white-space: nowrap; visibility: hidden; }
.note { color: var(--soft); font-size: .85rem; } .intro { margin-bottom: 12px; } footer { margin-top: 18px; color: var(--soft); font-size: .82rem; }
@media (min-width: 760px) { .plays th { white-space: nowrap; } }
@page { size: letter; margin: 9mm; }
@media print { html { font-size: 9.6px; } body { line-height: 1.34; background: #fff; } main { padding: 0; max-width: none; } a { color: inherit; }
  .cols, .two { grid-template-columns: 1fr 1fr; } .cols { gap: 8px; margin-top: 8px; } .two { gap: 4px 18px; }
  section { padding: 8px 11px 5px; border-radius: 8px; } section.wide { margin-top: 8px; break-inside: avoid; } #tip, #hairline, #hairdot, .nav { display: none; }
  header h1 { font-size: 1.6rem; margin: 0; } h2 { margin-bottom: 5px; } h3 { margin: 7px 0 3px; } p { margin-bottom: 5px; } li { margin-bottom: 2px; } ol { margin-bottom: 4px; }
  th, td { padding: 2px 6px 2px 0; } .tiles { grid-template-columns: repeat(3, 1fr); gap: 5px; margin-bottom: 6px; } .tile { padding: 4px 7px; } .tile b { font-size: 1.1rem; }
  .chart { width: 72%; } .years { grid-template-columns: 1fr 1fr; gap: 0 16px; margin-bottom: 3px; } .plays th { white-space: nowrap; } footer { margin-top: 7px; } }
</style></head><body><main>
<header><h1>Wild Horse: the strategy on one page</h1>
<p>A same day rule for the S&amp;P 500, the Nasdaq 100 and the Dow 30. <a href="./">Today's plays are on the daily page.</a></p>
<nav class="nav" aria-label="More pages"><a href="./">Today's plays</a><a href="guide.html">How to use the daily page</a><a href="eval.html">Prop firm test</a><a href="https://claude.ai/artifact/WdCEpzbXbECf4QncVdkD1T" target="_blank" rel="noopener">Ask a question</a></nav></header>

<section class="wide intro"><h2>Why the plan works</h2>
<p>Wild Horse trades the days on which large investors must buy or sell on a calendar, whatever the price. Each part of the plan sits on one of those flows, and the plan stays out where the tests found no flow.</p>
<ol>
<li><b>Days 1 to 15: new money.</b> Pay cheques, pension and retirement contributions and fund inflows arrive around the turn of the month and are put into stocks over the first half of it. That steady buying is why the plan's opening plays earn most of their gain from buys on these days, and why a second buy at noon adds to it. The noon buy is skipped against an open sale, where it lost in the tests.</li>
<li><b>The 16th to the third Friday: options expiry.</b> Monthly index options expire on the third Friday. In the days before it, the positions and hedges tied to those options are closed out, and that selling shows in the afternoon. The plan sells all three indexes at noon on these days. It is the plan's strongest part.</li>
<li><b>After the third Friday: no scheduled flow, except in December.</b> Between expiry and the month end there is no calendar flow. More than two hundred rules were tested on these days, reading the morning, volume, bonds, currencies, the VIX and the month's trend; none held up, and the plan does not trade them. December is the exception. Tax loss selling ends by mid December, and thin holiday trading, year end bonuses and retirement contributions tend to lift prices in the last weeks of the year. The plan buys the open on those days.</li>
<li><b>The last three sessions: rebalancing.</b> Pension and balanced funds keep fixed shares of stocks and bonds. When stocks have run ahead of bonds over the month they must sell stocks at the month end, and buy them when bonds have run ahead. The plan trades with them when the gap is 3 points or more. Most of the signal comes from the bond side.</li>
<li><b>Risk is fixed before the trade.</b> Every trade has a stop set from the day's normal range and risks a fixed share of the balance. The daily cap keeps a day's total stop risk inside the room above the evaluation's floor, so one bad day cannot end the account.</li>
</ol>
<p class="note">These reasons are the readings that fit the tests. The tests show that the parts made money over 2018 to 2025 and in 2026; they do not prove the reasons.</p>
</section>

<div class="cols">
<section><h2>The strategy</h2>
<ol>
<li><b>Three indexes, one play a day in each at most.</b> Trades are opened in the New York morning, or between 11:30 and 12:00, and closed between 16:00 and 16:15 New York. Nothing is held overnight. On days 1 to 15 a noon buy at half risk is added beside the play.</li>
<li><b>Read yesterday.</b> In each index two plays are scored every day, whether or not they were traded: the fade (fade the first stretch) and the follow (follow the first half hour). The fade gained, lost or did not trade. The follow gained or did not. That gives six states.</li>
<li><b>Look up today's play.</b> Each index has its own table from yesterday's state to today's play. For each state the table holds the play with the best average result on all earlier days in that state, with at least 15 such days and an average above zero. A state with no such play has no trade. The tables are refit on the first of each month.</li>
<li><b>On days 1 to 15, add the noon buy at half risk.</b> Between 11:30 and 12:00 the plan buys each index, unless the table's trade in that index is a sale that is still open. Where the table's trade is a buy, the noon buy is a second buy. Where that trade was stopped out, or its stretch has not come, the plan buys. The stop is 1 day ATR from the fill and the buy is closed at 16:00. It risks half of what the other trades risk, or less under the daily cap.</li>
<li><b>The daily cap.</b> The daily cap: a day's total stop risk is at most 90% of the room above $45,000 and at most 4% of the balance. The noon buys are cut first; if the morning trades alone are over the cap, every trade of the day is cut by the same share and there is no noon buy. Approved on 13 December 2026. The <a href="eval.html">prop firm test</a> page shows the pass rates with and without it from your balance, on the plan as it is traded now.</li>
<li><b>From the 16th to the third Friday, sell at noon.</b> On sessions from the 16th of the month up to the third Friday the table is set aside and all three indexes are sold between 11:30 and 12:00. That is 0 to 5 sessions a month.</li>
<li><b>After the third Friday, no trade.</b> From the session after the third Friday to the end of the month the plan does not trade, with two exceptions, the December gap day buy and the month end trade. In the tests the table's plays showed no edge on those days. The table's play is traded on days 1 to 15.</li>
<li><b>In December, buy the open after the third Friday.</b> On the December sessions after the third Friday that come before the last three full sessions of the month, the plan buys all three indexes at 09:30, stop 1 day ATR, out at 16:00. Short sessions such as 24 December are not traded. That is 1 to 6 sessions a year.</li>
<li><b>On the last three sessions of the month, the month end trade.</b> The plan measures stocks against bonds over the month so far: the S&amp;P 500's move less the move of a 10 year bond, read from the 10 year Treasury yield. Funds that hold both in fixed shares sell the one that has led. When the two are 3 points or more apart the plan trades with those funds: it sells all three indexes at 09:30 when stocks have led and buys them when bonds have led. Under 3 points there is no trade. That is about 19 sessions a year.</li>
<li><b>Trade it with a fixed risk.</b> The stop is 1 day ATR from the fill (the 14 day ATR of daily bars through the day before), and 0.75 day ATR for the month end trade (from 13 December 2026: it made 45.03R against 30.48R over 2018 to 2025, t 1.85 against 1.62). Each trade risks 1% of the balance.</li>
</ol>
<h3>The plays</h3>
<table class="plays"><tbody>@@PLAYS@@</tbody></table>
<p class="note">All times are New York. A price "at 09:30" is the price at that minute, the close of the 15 minute bar that ends there.</p>
</section>

<section><h2>Results for 2025 and 2026</h2>
<p class="note">Backtest on $100,000 at 1% risk a trade. Each year starts at $100,000. 2026 runs through @@THROUGH@@.</p>
<div class="tiles">@@TILES@@</div>
<h3>Balance with both years run together: $100,000 to @@END@@</h3>
<div class="chart">@@SVG@@<div id="tip"></div></div>
<h3>By quarter</h3>
<table><thead><tr><th>Year</th><th>Q1</th><th>Q2</th><th>Q3</th><th>Q4</th></tr></thead><tbody>@@QROWS@@</tbody></table>
<p class="note">1R is the risk on one trade, 1% of the balance.</p>
<h3>Every year from 2015</h3>
<div class="years">@@YTABS@@</div>
<p class="note">@@YSUM@@ Each year starts at $100,000. 2015 starts in February with the noon sale and the month end trade, and its tables trade from May, when they had enough days. 2026 runs to 10 December. Drawdown is the largest fall inside that year. The tables of 2015 to 2017 were fitted on less than three years of days.</p>
<p class="note">The noon sale joined the plan on 12 December 2026, and the days after the third Friday left it the same day. The month end trade and the noon buy joined that evening, and the December gap day buy on 13 December. Every result on this page is a backtest of the plan as it stands now. Results in R are in units of the risk on a full trade, so a noon buy counts half.</p>
<p class="note">The noon buy made 83.94R on 1,735 trades over 2018 to 2025 at full risk, with a gain in each stretch of years. Those are the years it was chosen on, as the best of five forms. On 2026, its one unseen year, it made 2.59R on 221 trades. At full risk it had seven days in eight years that lost 5R or more, so it was added at half risk at the trader's word. At half risk the worst day is a loss of 4.5R.</p>
<p class="note">The December gap day buy joined the plan on 13 December 2026 at the trader's word. Over 2018 to 2025 it made 16.83R on 90 trades, won 69% of them, and met the test standard with a t of 2.16, but on only 30 sessions in eight years, and most of its gain came in 2018 to 2021. The same buy in each of the other eleven months did not meet the standard. Its first unseen read is December 2026.</p>
<p class="note">The month end trade is the least supported part of the plan. On 2018 to 2025 it made 30.48R on 462 trades with a gain in each stretch of years, but its t of 1.62 is under the 2.0 the other parts met. On 2026 it made 5.15R on 48 trades. It was added at the trader's word with that known. On 13 December 2026 its stop became 0.75 day ATR, also at the trader's word: on the same trades it made 45.03R, t 1.85, over 2018 to 2025 and 7.02R on 2026 (not a clean holdout). Most of that gain is the larger position a tighter stop gives at the same risk.</p>
<p class="note">The only cost in the test is the spread: 0.4 points on the S&amp;P 500 and the price file's spread on the other two. Commission and slippage are left out. The average trade is small, so a small extra cost takes a large share of it.</p>
</section>
</div>

<section class="wide"><div class="two"><div><h2>How to implement it</h2>
<ol>
<li><b>Before the open, read the <a href="./">daily page</a>.</b> It is rebuilt every weekday morning from fresh prices. For each index it gives the play, the stop in points and an order ticket. Type the prices into the ticket and it gives the side, the size in lots and the stop loss price.</li>
<li><b>Size the trade.</b> Dollars a point = 1% of your balance divided by the stop in points. The daily page shows the size for $100,000.@@EXAMPLE@@</li>
<li><b>Enter at the time the play gives.</b> That is 09:30, 10:00, between 11:30 and 12:00 on a noon sale day, or the first stretch between 09:45 and 15:00. If the play is "Fade the first stretch" and no stretch comes, there is no trade in that index.</li>
<li><b>On days 1 to 15, between 11:30 and 12:00, make the noon buy.</b> Buy each index at half size, unless your trade in it is a sale that is still open. The daily page gives the size.</li>
<li><b>Place the stop</b> 1 day ATR from your fill, on the losing side (0.75 day ATR for the month end trade; the daily page gives it in points). The stop is not moved.</li>
<li><b>Close between 16:00 and 16:15 New York</b> if the stop has not been hit (16:15 tested 13 December 2026: 2.3% more than 16:00 over 2018 to 2025, within noise). One play in each index a day at most, with the noon buy beside it on days 1 to 15.</li>
<li><b>Do nothing else.</b> The states, the monthly refit of the tables and the record of every call are kept by the daily page. The page does not know market holidays, so there is no trade on a day the market is closed.</li>
</ol></div>
<div><h2>Tables in force for @@MONTH@@</h2>
<table><thead><tr><th>Yesterday in that index</th>@@THEAD@@</tr></thead><tbody>@@TROWS@@</tbody></table>
<p class="note">Read a row by what the fade and the follow did yesterday in that index. The cell is today's play there.</p></div></div>
</section>

<footer>Updated @@UPDATED@@ New York time. This page describes a rule and its test. It places no trades. It is not investment advice. Whether to trade it is your decision.</footer>
</main>
<script>
(function () {
  var pts = @@POINTS@@, svg = document.getElementById('curve'), hit = document.getElementById('hit');
  var line = document.getElementById('hairline'), dot = document.getElementById('hairdot'), tip = document.getElementById('tip');
  if (!svg || !hit) return;
  var months = ['January','February','March','April','May','June','July','August','September','October','November','December'];
  function show(ev) {
    var box = svg.getBoundingClientRect(), vb = svg.viewBox.baseVal, x = (ev.clientX - box.left) * vb.width / box.width, best = pts[0];
    for (var i = 1; i < pts.length; i++) if (Math.abs(pts[i][0] - x) < Math.abs(best[0] - x)) best = pts[i];
    line.setAttribute('x1', best[0]); line.setAttribute('x2', best[0]); dot.setAttribute('cx', best[0]); dot.setAttribute('cy', best[1]);
    line.setAttribute('visibility', 'visible'); dot.setAttribute('visibility', 'visible');
    var d = best[2].split('-');
    tip.textContent = Number(d[2]) + ' ' + months[Number(d[1]) - 1] + ' ' + d[0] + ': $' + Math.round(best[3]).toLocaleString('en-US');
    tip.style.visibility = 'visible';
    var px = best[0] * box.width / vb.width, w = tip.offsetWidth;
    tip.style.left = Math.max(0, Math.min(box.width - w, px - w / 2)) + 'px';
  }
  function hide() { line.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); tip.style.visibility = 'hidden'; }
  hit.addEventListener('pointermove', show); hit.addEventListener('pointerdown', show); hit.addEventListener('pointerleave', hide);
})();
</script>
</body></html>
"""
