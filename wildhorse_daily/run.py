"""Wild Horse daily run. Standard library only.

Reads the downloaded 15 minute files, scores every finished session that is not yet in the history, refits the tables
on the first run of a month, works out today's play for each index, and writes the page, the README block,
today.json and the call log.

Usage: python -m wildhorse_daily.run --data DATA_FOLDER [--date YYYY-MM-DD] [--root REPO_ROOT]
"""
import argparse
import csv
import html
import json
import os
import sys
from datetime import datetime, timedelta, timezone, date

from . import engine as E
from . import strategy_page

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIN_DAILY_BARS = 200          # daily bars needed before a session so that the day ATR has settled


def load_history(path):
    rows = []
    if os.path.exists(path):
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                rows.append(dict(date=date.fromisoformat(r["date"]), state=int(r["state"]), R=[float(r[p]) for p in E.PLAYS], traded=r["traded"], day_atr=float(r["day_atr"])))
    return rows


def save_history(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "state"] + E.PLAYS + ["traded", "day_atr"])
        for r in rows:
            w.writerow([r["date"].isoformat(), r["state"]] + [repr(float(x)) for x in r["R"]] + [r["traded"], repr(float(r["day_atr"]))])


def target_day(now_utc):
    """The session the plays are for: today before 16:00 New York on a weekday, otherwise the next weekday."""
    ny = E.to_ny(now_utc)
    d = ny.date()
    if d.weekday() < 5 and ny.hour < 16:
        return d
    d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def previous_weekday(d):
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def instruction(play, last16):
    if play == "P1":
        return "At 09:30, buy."
    if play == "P2":
        return "At 09:30, sell."
    if play == "P3":
        return "At 10:00, trade with the move from 09:30 to 10:00. Buy if the 10:00 price is above the 09:30 price. Sell if it is below."
    if play == "P4":
        return "At 10:00, trade against the move from 09:30 to 10:00. Sell if the 10:00 price is above the 09:30 price. Buy if it is below."
    ref = f"{last16:,.1f}" if last16 is not None else "yesterday's 16:00 close"
    if play == "P5":
        return f"At 09:30, trade with the gap. Buy if price is above yesterday's 16:00 close of {ref}. Sell if it is below."
    if play == "P6":
        return f"At 09:30, trade against the gap. Sell if price is above yesterday's 16:00 close of {ref}. Buy if it is below."
    if play == "P7":
        return ("From 09:45 to 15:00, watch each 15 minute close. At the first close more than 2 ATR(14) from the average of the last 20 closes, "
                "trade back toward the average. No stretch means no trade.")
    return "No trade today in this index."


def total_words(v):
    return f"a gain of {v:.2f}R in total" if v > 0 else f"a loss of {abs(v):.2f}R in total" if v < 0 else "flat in total"


def cap(s):
    return s[:1].upper() + s[1:]


def outcome(r):
    if r is None:
        return "did not trade"
    size = f"{abs(r):.2f}R" if abs(r) >= 0.005 else "under 0.01R"
    return f"gained {size}" if r > 0 else f"lost {size}" if r < 0 else "ended flat"


def run(data, root=HERE, target=None, now=None):
    cfg = json.load(open(os.path.join(root, "config.json")))
    now = now or datetime.now(timezone.utc)
    target = target or target_day(now)
    problems, idx, hist = [], {}, {}
    for name, c in cfg["indexes"].items():
        bid = E.read_bars(os.path.join(data, f"{name}_M15_bid.csv"))
        ask = E.read_bars(os.path.join(data, f"{name}_M15_ask.csv"))
        ix = idx[name] = E.Index(name, bid, ask, c.get("spread"))
        h = hist[name] = load_history(os.path.join(root, "history", f"{name}.csv"))
        known = {r["date"]: r for r in h}
        bars_before = {d: n for n, d in enumerate(ix.daily_keys)}
        # check: recompute the last sessions already in the history and compare
        worst = 0.0
        for r in h[-15:]:
            d = r["date"]
            if d in ix.res and ix.valid.get(d) and bars_before.get(d, 0) >= MIN_DAILY_BARS:
                worst = max(worst, max(abs((ix.res[d][j] or 0.0) - r["R"][j]) for j in range(7)))
                if ix.state[d] != r["state"] and d != ix.dates[0]:
                    problems.append(f"{c['label']}: the state of {d} does not match the history.")
        if worst > 0.01:
            problems.append(f"{c['label']}: recomputed results differ from the history by up to {worst:.3f}R. The price files may have been revised.")
        # add every finished session that is not yet in the history
        last = h[-1]["date"] if h else date(1900, 1, 1)
        for d in ix.dates:
            if last < d < target and ix.valid[d]:
                if bars_before.get(d, 0) < MIN_DAILY_BARS:
                    problems.append(f"{c['label']}: not enough price history before {d} to score it.")
                    continue
                r = ix.res[d]
                h.append(dict(date=d, state=ix.state[d], R=[x or 0.0 for x in r], traded="".join("1" if x is not None else "0" for x in r), day_atr=ix.atr_prev[d]))
        save_history(os.path.join(root, "history", f"{name}.csv"), h)

    # tables: refit on the first run of a month
    tpath = os.path.join(root, "tables", "tables.json")
    tabs = json.load(open(tpath)) if os.path.exists(tpath) else {}
    month = target.strftime("%Y-%m")
    if tabs.get("month") != month:
        first = date(target.year, target.month, 1)
        tabs = dict(month=month, fitted_on_days_before=first.isoformat(), tables={}, detail={})
        for name in cfg["indexes"]:
            t, a = E.fit_tables([(r["date"], r["state"], r["R"]) for r in hist[name]], first)
            tabs["tables"][name] = {str(k): v for k, v in t.items()}
            tabs["detail"][name] = {str(k): v for k, v in a.items()}
        json.dump(tabs, open(tpath, "w"), indent=1)

    # today's calls
    calls = []
    for name, c in cfg["indexes"].items():
        ix = idx[name]
        prior = [d for d in ix.dates if d < target]
        prev = prior[-1] if prior else None
        call = dict(index=name, label=c["label"], date=target.isoformat(), previous_session=prev.isoformat() if prev else None)
        if prev is None:
            problems.append(f"{c['label']}: no session before {target} in the price files.")
            call.update(play=None, play_name="No call", instruction="No call: the price files hold no earlier session.")
            calls.append(call)
            continue
        if prev != previous_weekday(target):
            problems.append(f"{c['label']}: the last session in the price files is {prev}. If {previous_weekday(target)} was a trading day, the data is behind.")
        if E.S1600 not in ix.grid[prev]:
            problems.append(f"{c['label']}: the session of {prev} has no 16:00 close. It was a short day or the data is incomplete.")
        r = ix.res[prev]
        st = ix.state_after(prev)
        play = tabs["tables"][name].get(str(st))
        atr = ix.atr_for(target)
        if atr is None:
            problems.append(f"{c['label']}: no day ATR for {target}.")
        last16 = ix.last16_now
        risk_dollars = cfg["balance"] * cfg["risk"]
        call.update(fade=outcome(r[6]), follow=outcome(r[2]), state=st, state_name=E.STATE_NAME[st], play=play, play_name=E.PLAY_NAME.get(play, "No trade"),
                    instruction=instruction(play, last16), day_atr=round(atr, 1) if atr else None, stop_points=round(atr, 1) if atr else None,
                    dollars_per_point=round(risk_dollars / atr, 2) if atr else None, risk_dollars=round(risk_dollars, 0),
                    yesterday_close=round(last16, 1) if last16 is not None else None,
                    last_bar_new_york=E.to_ny(ix.last_bar + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M"))
        calls.append(call)

    # the call log: fill in the results of earlier calls, then record today's
    lpath = os.path.join(root, "log", "calls.csv")
    log = list(csv.DictReader(open(lpath, newline=""))) if os.path.exists(lpath) else []
    for row in log:
        if row["result"] == "" and date.fromisoformat(row["date"]) < target:
            h = {r["date"]: r for r in hist[row["index"]]}
            d = date.fromisoformat(row["date"])
            if d in h:
                if row["play"] in E.PLAYS:
                    j = E.PLAYS.index(row["play"])
                    row["result"] = f"{h[d]['R'][j]:.4f}" if h[d]["traded"][j] == "1" else "no trade"
                else:
                    row["result"] = "no trade"
            elif hist[row["index"]] and d < hist[row["index"]][-1]["date"]:
                row["result"] = "no session"
    log = [row for row in log if row["date"] != target.isoformat()]
    for c in calls:
        log.append(dict(date=c["date"], index=c["index"], state=c.get("state", ""), play=c.get("play") or "none", stop_points=c.get("stop_points") or "", result=""))
    with open(lpath, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "index", "state", "play", "stop_points", "result"])
        w.writeheader()
        w.writerows(log)
    scored = [float(r["result"]) for r in log if r["result"] not in ("", "no trade", "no session")]
    record = dict(calls_scored=len(scored), total_R=round(sum(scored), 2), wins=sum(1 for x in scored if x > 0),
                  first_call=min((r["date"] for r in log), default=None))

    out = dict(date=target.isoformat(), weekday=target.strftime("%A"), generated_utc=now.strftime("%Y-%m-%d %H:%M"), generated_new_york=E.to_ny(now).strftime("%Y-%m-%d %H:%M"),
               balance=cfg["balance"], risk=cfg["risk"], tables_month=tabs["month"], calls=calls, problems=problems, record=record,
               recent=[r for r in log if r["date"] != target.isoformat()][-15:])
    json.dump(out, open(os.path.join(root, "today.json"), "w"), indent=1)
    write_page(out, os.path.join(root, "docs", "index.html"))
    strategy_page.write_strategy(out, tabs, os.path.join(root, "docs", "strategy.html"))
    write_readme_block(out, os.path.join(root, "README.md"))
    write_today(out, os.path.join(root, "TODAY.md"))
    return out


def md_block(o):
    d = datetime.fromisoformat(o["date"])
    lines = [f"## Plays for {d.strftime('%A')} {d.day} {d.strftime('%B %Y')}", ""]
    if o["problems"]:
        lines += ["**Check the data before trading:**", ""] + [f"1. {p}" for p in o["problems"]] + [""]
    for c in o["calls"]:
        lines += [f"### {c['label']}: {c['play_name']}", "", c["instruction"], ""]
        if c.get("play") and c.get("stop_points"):
            lines += [f"**Stop:** {c['stop_points']:,.1f} points from the fill. **Size:** ${c['dollars_per_point']:,.2f} a point.", ""]
        if "state" in c:
            lines += [f"Yesterday the fade {c['fade']} and the follow {c['follow']}.", ""]
    r = o["record"]
    lines += ["### Every day", "", "Every trade closes at 16:00 New York. The stop is 1 day ATR from the fill. "
              f"Size is for ${o['balance']:,.0f} at {o['risk'] * 100:g}% risk a trade.", "",
              f"Tables in force: {o['tables_month']}. Updated {o['generated_new_york']} New York time.", "",
              (f"Record of the calls made by this page: {r['calls_scored']} scored, {total_words(r['total_R'])}, {r['wins']} with a gain." if r["calls_scored"]
               else "Record of the calls made by this page: none scored yet.")]
    return "\n".join(lines)


def write_today(o, path):
    """TODAY.md: the day's plays alone, for a phone."""
    open(path, "w").write("# Wild Horse\n\n" + md_block(o).replace("## Plays for", "## Plays for", 1) + "\n")


def write_readme_block(o, path):
    a, b = "<!-- TODAY:START -->", "<!-- TODAY:END -->"
    text = open(path).read() if os.path.exists(path) else f"# Wild Horse daily\n\n{a}\n{b}\n"
    if a in text and b in text:
        text = text[:text.index(a) + len(a)] + "\n" + md_block(o) + "\n" + text[text.index(b):]
        open(path, "w").write(text)


def write_page(o, path):
    e = html.escape
    d = datetime.fromisoformat(o["date"])
    cards = []
    for c in o["calls"]:
        has = bool(c.get("play"))
        nums = ""
        if has and c.get("stop_points"):
            nums = (f"<div class='nums'><div><span>Stop</span><b>{c['stop_points']:,.1f} points</b></div>"
                    f"<div><span>Size</span><b>${c['dollars_per_point']:,.2f} a point</b></div>"
                    f"<div><span>Risk</span><b>${c['risk_dollars']:,.0f}</b></div></div>")
        why = (f"<p class='why'>Yesterday the fade {e(c['fade'])} and the follow {e(c['follow'])}. State: {e(c['state_name'])}.</p>" if "state" in c else "")
        cards.append(f"<section class='card{'' if has else ' none'}'><h2>{e(c['label'])}</h2><p class='play'>{e(c['play_name'])}</p>"
                     f"<p class='do'>{e(c['instruction'])}</p>{nums}{why}</section>")
    warn = ""
    if o["problems"]:
        warn = "<section class='warn'><h2>Check the data before trading</h2><ol>" + "".join(f"<li>{e(p)}</li>" for p in o["problems"]) + "</ol></section>"
    rows = "".join(f"<tr><td>{e(r['date'])}</td><td>{e(r['index'])}</td><td>{e(E.PLAY_NAME.get(r['play'], 'No trade'))}</td><td>{e(fmt_result(r['result']))}</td></tr>" for r in reversed(o["recent"]))
    r = o["record"]
    rec = (f"{r['calls_scored']} calls scored, {total_words(r['total_R'])}, {r['wins']} with a gain." if r["calls_scored"] else "No calls scored yet.")
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex, nofollow">
<title>Wild Horse plays for {e(d.strftime('%A'))} {d.day} {e(d.strftime('%B %Y'))}</title>
<style>
:root {{ color-scheme: light dark; --bg:#f6f5f1; --card:#ffffff; --ink:#1c1b19; --soft:#6b675f; --line:#e3e0d8; --accent:#8a4b12; --warn:#9c2b1b; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#16150f; --card:#201f18; --ink:#f1eee6; --soft:#a8a397; --line:#35332a; --accent:#cc8d49; --warn:#f08a78; }} }}
a {{ color: var(--accent); }}
* {{ box-sizing: border-box; }} body {{ margin:0; background:var(--bg); color:var(--ink); font:16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }}
main {{ max-width: 980px; margin: 0 auto; padding: 28px 18px 60px; }}
header h1 {{ font-size: 1.7rem; margin: 0 0 4px; letter-spacing: .01em; }} header p {{ margin:0; color:var(--soft); }}
.grid {{ display:grid; gap:16px; grid-template-columns: repeat(auto-fit, minmax(270px, 1fr)); margin-top:22px; }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:14px; padding:18px 18px 14px; }}
.card h2 {{ font-size:.85rem; text-transform:uppercase; letter-spacing:.08em; color:var(--soft); margin:0 0 6px; }}
.play {{ font-size:1.45rem; font-weight:700; margin:0 0 8px; color:var(--accent); }} .none .play {{ color:var(--soft); }}
.do {{ margin:0 0 12px; }} .why {{ margin:10px 0 0; color:var(--soft); font-size:.9rem; }}
.nums {{ display:grid; grid-template-columns: repeat(3, 1fr); gap:8px; border-top:1px solid var(--line); padding-top:10px; }}
.nums span {{ display:block; font-size:.75rem; color:var(--soft); text-transform:uppercase; letter-spacing:.06em; }} .nums b {{ font-variant-numeric: tabular-nums; }}
.warn {{ margin-top:18px; border:1px solid var(--warn); border-radius:14px; padding:12px 18px; }} .warn h2 {{ color:var(--warn); font-size:1rem; margin:0 0 6px; }}
.rules, .log {{ margin-top:26px; }} h3 {{ font-size:1rem; margin:0 0 8px; }}
table {{ width:100%; border-collapse:collapse; font-size:.92rem; }} td, th {{ text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); }}
footer {{ margin-top:28px; color:var(--soft); font-size:.85rem; }}
</style></head><body><main>
<header><h1>Wild Horse: {e(d.strftime('%A'))} {d.day} {e(d.strftime('%B %Y'))}</h1>
<p>Updated {e(o['generated_new_york'])} New York time. Tables in force: {e(o['tables_month'])}. Size is for ${o['balance']:,.0f} at {o['risk'] * 100:g}% risk a trade.</p>
<p><a href="strategy.html">The strategy on one page: how it works, its results and how to trade it</a></p></header>
{warn}
<div class="grid">{''.join(cards)}</div>
<section class="rules"><h3>Every day</h3>
<p>Every trade closes at 16:00 New York. The stop is 1 day ATR from the fill. At most one trade in each index. A play with no signal has no trade.</p></section>
<section class="log"><h3>Recent calls</h3><p>{e(rec)}</p>
<table><thead><tr><th>Date</th><th>Index</th><th>Play</th><th>Result</th></tr></thead><tbody>{rows}</tbody></table></section>
<footer>This page reports the rules of the Wild Horse playbook from the latest price files. It places no trades. It is not investment advice.</footer>
</main></body></html>
"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(page)


def fmt_result(x):
    if x == "":
        return "open"
    if x in ("no trade", "no session"):
        return cap(x)
    v = float(x)
    return f"Gain of {v:.2f}R" if v > 0 else f"Loss of {abs(v):.2f}R" if v < 0 else "Flat"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=None)
    ap.add_argument("--render-only", action="store_true", help="rebuild the pages from today.json without the price files")
    ap.add_argument("--root", default=HERE)
    ap.add_argument("--date", default=None, help="the session to call, YYYY-MM-DD. Default: today before 16:00 New York, otherwise the next weekday")
    a = ap.parse_args(argv)
    if a.render_only:
        o = json.load(open(os.path.join(a.root, "today.json")))
        write_page(o, os.path.join(a.root, "docs", "index.html"))
        strategy_page.write_strategy(o, json.load(open(os.path.join(a.root, "tables", "tables.json"))), os.path.join(a.root, "docs", "strategy.html"))
        write_readme_block(o, os.path.join(a.root, "README.md"))
        write_today(o, os.path.join(a.root, "TODAY.md"))
        print(md_block(o))
        return 0
    if not a.data:
        ap.error("--data is needed unless --render-only is given")
    o = run(a.data, a.root, date.fromisoformat(a.date) if a.date else None)
    print(md_block(o))
    return 0


if __name__ == "__main__":
    sys.exit(main())
