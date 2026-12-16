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
import math
import os
import sys
from datetime import datetime, timedelta, timezone, date

from . import engine as E
from . import clock12
from . import job_button
from . import live_summary
from . import shot_reader
from . import strategy_page
from . import charts
from . import guide_page
from . import eval_page
from . import mood
from . import market_calendar as cal

SITE_REPO = "second-formation/wildhorse-daily"      # this repository: the page starts its job here when the reader asks for a build
LEDGER_REPO = "second-formation/wildhorse-ledger"   # the private trade ledger, read and written by the page with the reader's key
FORWARD_CHART_FROM = 20                             # the chart of the page's own calls appears once this many calls are scored
ASK_URL = "https://claude.ai/artifact/WdCEpzbXbECf4QncVdkD1T"      # the question page, a Claude artifact

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIN_DAILY_BARS = 200          # daily bars needed before a session so that the day ATR has settled


def load_history(path):
    rows = []
    if os.path.exists(path):
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                rows.append(dict(date=date.fromisoformat(r["date"]), state=int(r["state"]), R=[float(r[p]) for p in E.PLAYS], traded=r["traded"], day_atr=float(r["day_atr"]),
                                 sale=float(r[E.SALE]) if r.get(E.SALE) not in (None, "") else None, me=r.get("ME") or "",
                                 mx=float(r["MX"]) if r.get("MX") not in (None, "") else None,
                                 nb=read_noon_buy(r.get(E.NOON_BUY))))
    return rows


def read_noon_buy(x):
    """The history's NB column: the noon buy's result as a full unit, "no" when the buy was not taken (the table's trade was a
    sale still open at 12:00), None when the session is not a noon buy day or is not scored yet."""
    if x in (None, ""):
        return None
    return "no" if x == "no" else float(x)


def save_history(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "state"] + E.PLAYS + ["traded", "day_atr", E.SALE, "ME", E.NOON_BUY, "MX"])
        for r in rows:
            w.writerow([r["date"].isoformat(), r["state"]] + [repr(float(x)) for x in r["R"]] + [r["traded"], repr(float(r["day_atr"])),
                                                                                          "" if r.get("sale") is None else repr(float(r["sale"])), r.get("me") or "",
                                                                                          "" if r.get("nb") is None else "no" if r["nb"] == "no" else repr(float(r["nb"])),
                                                                                          "" if r.get("mx") is None else repr(float(r["mx"]))])


def target_day(now_utc):
    """The session the plays are for: today before 16:00 New York when today is a full session, otherwise the next full session.
    Weekends, exchange holidays and short sessions are skipped: the rule trades full sessions only."""
    ny = E.to_ny(now_utc)
    d = ny.date()
    if cal.is_full(d) and ny.hour < 16:
        return d
    return cal.next_full(d)


def previous_weekday(d):
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def load_yields(path):
    """The 10 year Treasury yield by day, oldest first: [(date, percent)]. The file is history/DGS10.csv."""
    rows = []
    if os.path.exists(path):
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                try:
                    rows.append((date.fromisoformat(r["date"]), float(r["yield"])))
                except (KeyError, ValueError):
                    continue
    return sorted(rows)


def before_and_month_end(rows, d):
    """From [(date, value)] in date order: the last row dated before d, and the last row of the month before d's month. None where missing."""
    first = date(d.year, d.month, 1)
    month_before = (first - timedelta(days=1))
    last = [x for x in rows if x[0] < d]
    prev = [x for x in rows if (x[0].year, x[0].month) == (month_before.year, month_before.month)]
    return (last[-1] if last else None), (prev[-1] if prev else None)


def month_end_reading(d, sp_closes, yields):
    """What the month end trade needs for session d, from figures dated before d: the gap between stocks and bonds over the month so far
    and the play it gives. sp_closes: the S&P 500's 16:00 closes [(date, close)]. yields: load_yields(). 'missing' names what is not there."""
    s1, s0 = before_and_month_end(sp_closes, d)
    y1, y0 = before_and_month_end(yields, d)
    if s1 is None or s0 is None:
        return dict(play=None, gap=None, missing="the S&P 500's closes")
    if y1 is None or y0 is None:
        return dict(play=None, gap=None, missing="the 10 year Treasury yield")
    gap = E.month_end_gap(s1[1], s0[1], y1[1], y0[1])
    return dict(play=E.month_end_play(gap), gap=gap, stocks=100.0 * (s1[1] / s0[1] - 1.0), bonds=-E.BOND_LENGTH * (y1[1] - y0[1]),
                sp_date=s1[0], yield_date=y1[0], yield_now=y1[1], yield_month_end=y0[1], missing=None)


def instruction(play, last16):
    if play == "P1":
        return "At 09:30, buy."
    if play == "P2":
        return "At 09:30, sell."
    if play == "P3":
        return "At 10:00, trade with the move from 09:30 to 10:00. Buy if the 10:00 price is above the 09:30 price. Sell if it is below."
    if play == "P4":
        return "At 10:00, trade against the move from 09:30 to 10:00. Sell if the 10:00 price is above the 09:30 price. Buy if it is below."
    if play == E.SALE:
        return "At 12:00, sell."
    if play == "OUT":
        return "No trade. The plan does not trade after the third Friday of the month."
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
    problems, idx, hist, last_px = [], {}, {}, {}
    if not cal.covered(target):
        problems.append(f"The exchange calendar in the app ends on {cal.LAST.day} {cal.LAST.strftime('%B %Y')}. Holidays and short sessions after that day are not known to the page.")
    for name, c in cfg["indexes"].items():
        bid = E.read_bars(os.path.join(data, f"{name}_M15_bid.csv"))
        ask = E.read_bars(os.path.join(data, f"{name}_M15_ask.csv"))
        ix = idx[name] = E.Index(name, bid, ask, c.get("spread"))
        last_px[name] = bid[ix.last_bar][3] if ix.last_bar in bid else None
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
                h.append(dict(date=d, state=ix.state[d], R=[x or 0.0 for x in r], traded="".join("1" if x is not None else "0" for x in r), day_atr=ix.atr_prev[d],
                              sale=ix.sale(d)))
        # the noon sale of a session already in the history, where it is not yet scored and the prices are in the files
        for r in h:
            if r.get("sale") is None and r["date"] in ix.grid and bars_before.get(r["date"], 0) >= MIN_DAILY_BARS:
                r["sale"] = ix.sale(r["date"])
        # the noon buy of a session on days 1 to 15, where it is not yet scored and the prices are in the files.
        # It depends on the play the table of that month gave, so the table is fitted the way daily_series fits it.
        fit_rows, fits = [(r["date"], r["state"], r["R"]) for r in h], {}
        for r in h:
            d = r["date"]
            if r.get("nb") is None and E.noon_buy_window(d) and d in ix.grid and bars_before.get(d, 0) >= MIN_DAILY_BARS:
                if (d.year, d.month) not in fits:
                    fits[(d.year, d.month)] = E.fit_tables(fit_rows, date(d.year, d.month, 1))[0]
                r["nb"] = ix.noon_buy(d, fits[(d.year, d.month)].get(r["state"]))
        save_history(os.path.join(root, "history", f"{name}.csv"), h)

    # the month end trade: the play of the finished month end sessions goes into the history, and today's reading is worked out once
    yields = load_yields(os.path.join(root, "history", "DGS10.csv"))
    spx = idx.get("US500")
    sp_closes = sorted((d, g[E.S1600][0]) for d, g in spx.grid.items() if E.S1600 in g) if spx else []
    for name in cfg["indexes"]:
        changed = False
        for r in hist[name][-15:]:
            if cal.covered(r["date"]) and E.month_end_window(r["date"]):
                m = month_end_reading(r["date"], sp_closes, yields)
                if m["missing"] is None and (r.get("me") or "") != (m["play"] or ""):
                    r["me"] = m["play"] or ""
                    r["mx"] = None
                    changed = True
        # the month end trade's own result, at its stop of MONTH_END_STOP day ATR (the MX column), where the prices are in the files
        for r in hist[name]:
            if r.get("me") and r.get("mx") is None and name in idx and r["date"] in idx[name].grid:
                r["mx"] = idx[name].month_end_trade(r["date"], r["me"])
                changed = changed or r["mx"] is not None
        if changed:
            save_history(os.path.join(root, "history", f"{name}.csv"), hist[name])
    month_end = month_end_reading(target, sp_closes, yields) if E.month_end_window(target) else None
    if month_end is not None:
        if month_end["missing"]:
            problems.append(f"The month end trade needs {month_end['missing']}, and the app does not have it for {target}.")
        else:
            want = cal.last_full_on_or_before(target - timedelta(days=1))
            if month_end["yield_date"] < want:
                problems.append(f"The 10 year Treasury yield in the app is from {month_end['yield_date']}. The month end trade is worked out from it, so check the yield before trading.")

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
        # the last full session that has finished by now must be in the price files
        ny_now = E.to_ny(now)
        finished = ny_now.date() if ny_now.hour >= 16 else ny_now.date() - timedelta(days=1)
        need = cal.last_full_on_or_before(min(finished, target - timedelta(days=1)))
        if prev < need:
            problems.append(f"{c['label']}: the last session in the price files is {prev}. {need} was a trading day, so the data is behind.")
        if E.S1600 not in ix.grid[prev] and cal.is_full(prev):
            problems.append(f"{c['label']}: the session of {prev} has no 16:00 close. The data is incomplete.")
        r = ix.res[prev]
        st = ix.state_after(prev)
        table_play = tabs["tables"][name].get(str(st))
        # from the 16th of the month to the third Friday the plan sells at noon in place of the table's play,
        # and after the third Friday it has no trade
        # on the last three sessions of the month the month end trade takes the place of "no trade", when stocks and bonds are far enough apart
        out_day = E.sits_out(target)
        me = None if E.sale_window(target) else month_end
        # on December's gap days the plan buys the open (the December gap day buy, added 2026-12-13)
        dg = me is None and E.december_gap_day(target)
        play = (E.SALE if E.sale_window(target) else me["play"] if me is not None else "P1" if dg else None if out_day else table_play)
        atr = ix.atr_for(target)
        stop_mult = E.MONTH_END_STOP if (me is not None and play) else 1.0      # the month end trade's stop is MONTH_END_STOP day ATR
        if atr is None:
            problems.append(f"{c['label']}: no day ATR for {target}.")
        last16 = ix.last16_now
        risk_dollars = cfg["balance"] * cfg["risk"]
        if dg:
            name_of_play, words = "December gap day buy: buy the open", instruction(play, last16)
        elif me is not None and play:
            name_of_play, words = "Month end trade: " + E.PLAY_NAME[play].lower(), instruction(play, last16)
        elif me is not None and me["missing"]:
            name_of_play, words = "No trade", f"No trade. The month end trade needs {me['missing']}, and the app does not have it."
        elif me is not None:
            name_of_play, words = "No trade", (f"No trade. Stocks and bonds are {abs(me['gap']):.1f} points apart over the month so far. "
                                               f"The month end trade needs {E.BIG_GAP:g} points.")
        else:
            name_of_play, words = E.PLAY_NAME.get(play, "No trade"), instruction("OUT" if out_day else play, last16)
        me_out = None if me is None else dict(play=play, missing=me["missing"], gap=None if me["gap"] is None else round(me["gap"], 2),
                                              stocks=round(me["stocks"], 2) if me.get("stocks") is not None else None,
                                              bonds=round(me["bonds"], 2) if me.get("bonds") is not None else None,
                                              yield_date=me["yield_date"].isoformat() if me.get("yield_date") else None,
                                              yield_now=me.get("yield_now"), yield_month_end=me.get("yield_month_end"))
        call.update(fade=outcome(r[6]), follow=outcome(r[2]), state=st, state_name=E.STATE_NAME[st], play=play, play_name=name_of_play,
                    table_play=table_play, table_play_name=E.PLAY_NAME.get(table_play, "No trade"), sits_out=out_day and me is None and not dg, december_gap=dg, month_end=me_out,
                    instruction=words, day_atr=round(atr, 1) if atr else None, stop_points=round(stop_mult * atr, 1) if atr else None, stop_atr=stop_mult,
                    dollars_per_point=round(risk_dollars / (stop_mult * atr), 2) if atr else None, risk_dollars=round(risk_dollars, 0),
                    yesterday_close=round(last16, 1) if last16 is not None else None,
                    last_price=round(last_px[name], 1) if last_px.get(name) is not None else None,
                    last_bar_new_york=E.to_ny(ix.last_bar + timedelta(minutes=15)).strftime("%Y-%m-%d %H:%M"))
        if E.noon_buy_window(target) and atr:
            call["noon_buy"] = dict(risk_share=E.NOON_BUY_RISK, stop_points=round(atr, 1), risk_dollars=round(risk_dollars * E.NOON_BUY_RISK, 0),
                                    dollars_per_point=round(risk_dollars * E.NOON_BUY_RISK / atr, 2))
        calls.append(call)

    # the daily cap on stop risk (approved 2026-12-13): the noon buys are cut first, then every trade of the day
    floor = float(cfg.get("eval_floor", E.EVAL_FLOOR))
    n_morning = sum(1 for c in calls if c.get("play") and c.get("stop_points"))
    n_noon = sum(1 for c in calls if c.get("noon_buy"))
    cap_dollars, m_share, n_share = E.day_cap(cfg["balance"], cfg["risk"], n_morning, n_noon, floor)
    for c in calls:
        if c.get("play") and c.get("stop_points"):
            c["risk_share"] = round(m_share, 4)
            c["risk_dollars"] = round(cfg["balance"] * cfg["risk"] * m_share, 0)
            c["dollars_per_point"] = round(cfg["balance"] * cfg["risk"] * m_share / c["stop_points"], 2)
        if c.get("noon_buy"):
            nb = c["noon_buy"]
            nb["risk_share"] = round(n_share, 4)
            nb["risk_dollars"] = round(cfg["balance"] * cfg["risk"] * n_share, 0)
            nb["dollars_per_point"] = round(cfg["balance"] * cfg["risk"] * n_share / nb["stop_points"], 2)
    day_cap = dict(floor=floor, room_share=E.CAP_ROOM_SHARE, max_share=E.CAP_MAX, cap_dollars=round(cap_dollars, 0),
                   morning_trades=n_morning, noon_buys=n_noon, morning_share=round(m_share, 4), noon_share=round(n_share, 4))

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
                    mx = h[d].get("mx") if h[d].get("me") == row["play"] else None    # a month end call is scored at its own stop
                    row["result"] = ("no trade" if h[d]["traded"][j] != "1" else f"{mx:.4f}" if mx is not None else f"{h[d]['R'][j]:.4f}")
                elif row["play"] == E.SALE:
                    row["result"] = f"{h[d]['sale']:.4f}" if h[d].get("sale") is not None else "no trade"
                elif row["play"] == E.NOON_BUY:
                    # at half risk, so the result is in the units of the plan's other trades
                    nb = h[d].get("nb")
                    row["result"] = f"{E.NOON_BUY_RISK * nb:.4f}" if isinstance(nb, float) else "no trade"
                else:
                    row["result"] = "no trade"
            elif hist[row["index"]] and d < hist[row["index"]][-1]["date"]:
                row["result"] = "no session"
    log = [row for row in log if row["date"] != target.isoformat()]
    for c in calls:
        log.append(dict(date=c["date"], index=c["index"], state=c.get("state", ""), play=c.get("play") or "none", stop_points=c.get("stop_points") or "", result=""))
    for c in calls:
        if c.get("noon_buy"):
            log.append(dict(date=c["date"], index=c["index"], state=c.get("state", ""), play=E.NOON_BUY, stop_points=c["noon_buy"]["stop_points"], result=""))
    with open(lpath, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "index", "state", "play", "stop_points", "result"])
        w.writeheader()
        w.writerows(log)
    scored = [float(r["result"]) for r in log if r["result"] not in ("", "no trade", "no session")]
    record = dict(calls_scored=len(scored), total_R=round(sum(scored), 2), wins=sum(1 for x in scored if x > 0),
                  first_call=min((r["date"] for r in log), default=None))

    out = dict(date=target.isoformat(), weekday=target.strftime("%A"), generated_utc=now.strftime("%Y-%m-%d %H:%M"), generated_new_york=E.to_ny(now).strftime("%Y-%m-%d %H:%M"),
               balance=cfg["balance"], risk=cfg["risk"], day_cap=day_cap, tables_month=tabs["month"], calls=calls, problems=problems, record=record,
               recent=[r for r in log if r["date"] != target.isoformat()][-15:])
    series = add_derived(out, root, cfg)
    json.dump(out, open(os.path.join(root, "today.json"), "w"), indent=1)
    write_pages(out, tabs, root, series)
    return out


def cap_words(o):
    """The sizing line for the daily cap, for the balance in the config."""
    k = o.get("day_cap")
    if not k:
        return ""
    return (f"**Daily cap:** a day's total stop risk is at most {k['room_share'] * 100:g}% of the room above ${k['floor']:,.0f} and at most "
            f"{k['max_share'] * 100:g}% of the balance. At ${o['balance']:,.0f} that is ${k['cap_dollars']:,.0f} today: "
            f"{k['morning_trades']} trade{'s' if k['morning_trades'] != 1 else ''} at {100 * k['morning_share']:.3g}% of full risk"
            + (f" and {k['noon_buys']} noon buy{'s' if k['noon_buys'] != 1 else ''} at {100 * k['noon_share']:.3g}% of full risk each." if k["noon_buys"] else "."))


def daily_parts(root, names):
    """Every session in the history from the first trade on: [(date, morning R, morning trades, noon buy R, noon buys)].
    Morning means every trade of the plan other than the noon buy (the table's play, the noon sale, the month end trade), each at
    full risk. Noon buy R is in units of a full trade's risk as if it were taken at full risk; the plan takes it at NOON_BUY_RISK,
    or less under the daily cap. It is what the plan would have called: the noon sale from the 16th of the month to the third
    Friday, no trade after the third Friday except the month end trade on the last three sessions (the history's ME column, at its
    own stop) and the December gap day buy (the open bought on December's other sessions after the third Friday), and on days 1 to 15 the play of the table in force that month and the noon buy. Every month's table is fitted on the
    days before that month only."""
    by_day = {}
    for name in names:
        h = load_history(os.path.join(root, "history", f"{name}.csv"))
        rows = [(r["date"], r["state"], r["R"]) for r in h]
        dgap = E.december_gap_set([r["date"] for r in h])
        table, cur = None, None
        for r in h:
            d = r["date"]
            if (d.year, d.month) != cur:
                cur = (d.year, d.month)
                table, _ = E.fit_tables(rows, date(d.year, d.month, 1))
            cell = by_day.setdefault(d, [0.0, 0, 0.0, 0])
            if E.sale_window(d):
                if r.get("sale") is not None:
                    cell[0] += r["sale"]
                    cell[1] += 1
                continue
            if r.get("me"):
                # a month end trade: the open bought or sold on one of the last three sessions of the month, at its own stop
                # (the MX column, MONTH_END_STOP day ATR); a session not yet scored at that stop falls back to the play's 1 ATR result
                j = E.PLAYS.index(r["me"])
                if r["traded"][j] == "1":
                    cell[0] += r["mx"] if r.get("mx") is not None else r["R"][j]
                    cell[1] += 1
                continue
            if d in dgap:
                # the December gap day buy: the open bought at 09:30, stop 1 day ATR (the history's P1 column)
                if r["traded"][0] == "1":
                    cell[0] += r["R"][0]
                    cell[1] += 1
                continue
            if E.sits_out(d):
                continue
            play = table.get(r["state"])
            if bool(play) and r["traded"][E.PLAYS.index(play)] == "1":
                cell[0] += r["R"][E.PLAYS.index(play)]
                cell[1] += 1
            # the noon buy on days 1 to 15 (the history's NB column holds it as a full unit)
            if isinstance(r.get("nb"), float) and E.noon_buy_window(d):
                cell[2] += r["nb"]
                cell[3] += 1
    days = sorted(by_day)
    first = next((i for i, d in enumerate(days) if by_day[d][1] or by_day[d][3]), len(days))
    return [(d, by_day[d][0], by_day[d][1], by_day[d][2], by_day[d][3]) for d in days[first:]]


def daily_series(root, names, units=False):
    """Every session in the history from the first trade on: [(date, total R of the day, number of trades)], from daily_parts.
    The noon buy counts at NOON_BUY_RISK. With units=True the third figure is the risk at stake that day in units of the plan's
    risk a trade: a noon buy counts NOON_BUY_RISK, every other trade 1. R is in those same units throughout. No daily cap."""
    return [(d, m + E.NOON_BUY_RISK * nr, (mn + E.NOON_BUY_RISK * nn) if units else (mn + nn)) for d, m, mn, nr, nn in daily_parts(root, names)]


def recent_curve(root, names, sessions=250, start=100000.0, risk=0.01, series=None):
    """The balance of the rule over the last sessions in the history. It is a backtest."""
    series = daily_series(root, names) if series is None else series
    tail = series[-sessions:]
    if len(tail) < 20:
        return None
    bal, pts = start, [[(tail[0][0] - timedelta(days=1)).isoformat(), round(start)]]
    for d, r, _ in tail:
        bal *= 1 + risk * r
        pts.append([d.isoformat(), round(bal)])
    return dict(points=pts, sessions=len(tail), trades=sum(n for _, _, n in tail), total_R=round(sum(r for _, r, _ in tail), 2),
                last5_R=round(sum(r for _, r, _ in tail[-5:]), 4),
                first=tail[0][0].isoformat(), last=tail[-1][0].isoformat(), start=round(start), end=round(bal))


def table_changes(root, cfg, target):
    """What the monthly refit changed: the tables in force this month against last month's, by index and state.
    Both are fitted here from the history, each on the days before its own month."""
    first = date(target.year, target.month, 1)
    before = date(first.year - 1, 12, 1) if first.month == 1 else date(first.year, first.month - 1, 1)
    out = []
    for name, c in cfg["indexes"].items():
        rows = [(r["date"], r["state"], r["R"]) for r in load_history(os.path.join(root, "history", f"{name}.csv"))]
        now_t, _ = E.fit_tables(rows, first)
        was_t, _ = E.fit_tables(rows, before)
        for st in range(6):
            if now_t.get(st) != was_t.get(st):
                out.append(dict(index=name, label=c["label"], state=st, state_name=E.STATE_NAME[st],
                                was=E.PLAY_NAME.get(was_t.get(st), "No trade"), now=E.PLAY_NAME.get(now_t.get(st), "No trade")))
    return dict(month=first.strftime("%B %Y"), previous_month=before.strftime("%B"), changes=out)


def forward_record(root):
    """The record of the calls this page published before their session: the running total in R after each scored day."""
    path = os.path.join(root, "log", "calls.csv")
    log = list(csv.DictReader(open(path, newline=""))) if os.path.exists(path) else []
    by_day = {}
    for r in log:
        try:
            v = float(r["result"])
        except ValueError:
            continue                       # open, no trade or no session
        by_day.setdefault(r["date"], []).append(v)
    days = sorted(by_day)
    total, pts = 0.0, []
    for d in days:
        total += sum(by_day[d])
        pts.append([d, round(total, 4)])
    scored = [x for d in days for x in by_day[d]]
    if pts:
        pts.insert(0, [(date.fromisoformat(days[0]) - timedelta(days=1)).isoformat(), 0.0])
    return dict(points=pts, calls=len(scored), wins=sum(1 for x in scored if x > 0), total_R=round(total, 2),
                first=days[0] if days else None, last=days[-1] if days else None)


def add_derived(o, root, cfg):
    """The chart and the mood from the history files, the table changes of this month, and the record of the page's own calls.
    Returns the full daily series for the evaluation page."""
    series = daily_series(root, list(cfg["indexes"]))
    o["curve"] = recent_curve(root, list(cfg["indexes"]), start=float(cfg["balance"]), risk=float(cfg["risk"]), series=series)
    o["mood"] = mood.describe(o["curve"]["last5_R"]) if o["curve"] else None
    o["table_changes"] = table_changes(root, cfg, date.fromisoformat(o["date"]))
    o["forward"] = forward_record(root)
    return series


def write_build_stamp(o, path):
    """A small file the open page checks, so that it can reload itself when a newer build exists."""
    json.dump(dict(date=o["date"], stamp=o["generated_utc"]), open(path, "w"))


def write_pages(o, tabs, root, series):
    write_page(o, os.path.join(root, "docs", "index.html"))
    write_build_stamp(o, os.path.join(root, "docs", "build.json"))
    strategy_page.write_strategy(o, tabs, os.path.join(root, "docs", "strategy.html"))
    guide_page.write_guide(os.path.join(root, "docs", "guide.html"))
    eval_page.write_eval(daily_parts(root, [c["index"] for c in o["calls"]]), os.path.join(root, "docs", "eval.html"), ASK_URL,
                         balance=o.get("balance"), floor=(o.get("day_cap") or {}).get("floor", E.EVAL_FLOOR))
    write_readme_block(o, os.path.join(root, "README.md"))
    write_today(o, os.path.join(root, "TODAY.md"))


def stop_how(points, play):
    """The stop loss price in words: add the points to the Sell price, or subtract them from the Buy price (added 2026-12-13 19:14 at the user's word)."""
    side = {"P1": "buy", "P2": "sell", E.SALE: "sell", E.NOON_BUY: "buy"}.get(play, "")
    sub, add = f"subtract {points:,.1f} from your Buy price", f"add {points:,.1f} to your Sell price"
    if side == "buy":
        return f"Stop loss price: {sub}."
    if side == "sell":
        return f"Stop loss price: {add}."
    return f"Stop loss price: if you buy, {sub}. If you sell, {add}."


def md_block(o):
    d = datetime.fromisoformat(o["date"])
    lines = [f"## Plays for {d.strftime('%A')} {d.day} {d.strftime('%B %Y')}", ""]
    if o["problems"]:
        lines += ["**Check the data before trading:**", ""] + [f"1. {p}" for p in o["problems"]] + [""]
    for c in in_order(o["calls"]):
        t = when_words(c.get("play")) if c.get("play") else ""
        lines += [f"### {t + ' New York. ' if t else ''}{c['label']}: {c['play_name']}", "", c["instruction"], ""]
        if c.get("play") and c.get("stop_points"):
            lines += [f"**Stop:** {c['stop_points']:,.1f} points from the fill. **Size:** ${c['dollars_per_point']:,.2f} a point.", "",
                      f"**{stop_how(c['stop_points'], 'P1' if c.get('december_gap') else c['play'])}**", ""]
        if "state" in c:
            lines += [f"Yesterday the fade {c['fade']} and the follow {c['follow']}.", ""]
        nb = c.get("noon_buy")
        if nb:
            lines += [f"**12:00 New York, noon buy at {100 * nb['risk_share']:.3g}% of a full trade's risk, under the daily cap:** buy {c['label']} unless your trade in it is a sale that is still open. "
                      f"Stop {nb['stop_points']:,.1f} points from the fill. **{stop_how(nb['stop_points'], E.NOON_BUY)}** Size ${nb['dollars_per_point']:,.2f} a point. Close at 4:00pm.", ""]
    r = o["record"]
    lines += ["### Every day", "", "Every trade closes at 4:00pm New York. The stop is 1 day ATR from the fill, and 0.75 day ATR for the month end trade. "
              f"Size is for ${o['balance']:,.0f} at {o['risk'] * 100:g}% risk a trade.", "", cap_words(o), "",
              f"Tables in force: {o['tables_month']}. Updated {o['generated_new_york']} New York time.", "",
              (f"Record of the calls made by this page: {r['calls_scored']} scored, {total_words(r['total_R'])}, {r['wins']} with a gain." if r["calls_scored"]
               else "Record of the calls made by this page: none scored yet.")]
    return "\n".join(lines)


def write_today(o, path):
    """TODAY.md: the day's plays alone, for a phone."""
    open(path, "w").write(clock12.text("# Wild Horse\n\n" + md_block(o).replace("## Plays for", "## Plays for", 1) + "\n"))


def write_readme_block(o, path):
    a, b = "<!-- TODAY:START -->", "<!-- TODAY:END -->"
    text = open(path).read() if os.path.exists(path) else f"# Wild Horse daily\n\n{a}\n{b}\n"
    if a in text and b in text:
        text = text[:text.index(a) + len(a)] + "\n" + clock12.text(md_block(o)) + "\n" + text[text.index(b):]
        open(path, "w").write(text)


WHEN = {"P1": "09:30", "P2": "09:30", "P5": "09:30", "P6": "09:30", "P7": "09:45", "P3": "10:00", "P4": "10:00", E.SALE: "12:00"}


def in_order(calls):
    """The calls in the order they are acted on: 09:30 plays, then the stretch watch from 09:45, then 10:00 plays, then no trade."""
    return sorted(calls, key=lambda c: WHEN.get(c.get("play"), "99:99"))


def when_words(play):
    return "09:45 to 15:00" if play == "P7" else WHEN.get(play, "")


TICKET_CSS = """
.acct { margin-top:18px; background:var(--card); border:1px solid var(--line); border-radius:14px; padding:14px 18px 12px; }
.acct h3, .ticket h3, .curve h3 { font-size:.8rem; text-transform:uppercase; letter-spacing:.07em; color:var(--soft); margin:0 0 8px; }
.acct-grid { display:grid; gap:10px 14px; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); }
.acct label, .tk-row label, .tk-row > span { font-size:.78rem; color:var(--soft); display:block; }
input { width:100%; margin-top:3px; padding:8px 10px; font:inherit; color:var(--ink); background:var(--bg); border:1px solid var(--line); border-radius:9px; }
.note { color:var(--soft); font-size:.85rem; margin:8px 0 0; }
.ticket { border-top:1px solid var(--line); margin-top:12px; padding-top:10px; }
.tk-when { margin:0 0 8px; font-size:.92rem; } .tk-row { margin-bottom:8px; }
.tk-sum { font-size:1.2rem; font-weight:700; margin:0 0 6px; } .tk-sum small { display:block; font-size:.95rem; font-weight:600; }
.tk-two { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-bottom:8px; } .tk-how { margin:0 0 8px; font-size:.9rem; color:var(--soft); }

.seg { display:grid; grid-template-columns:1fr 1fr; gap:6px; margin-top:3px; }
button { font:inherit; padding:8px 10px; border-radius:9px; border:1px solid var(--line); background:var(--bg); color:var(--ink); cursor:pointer; }
.seg button[aria-pressed="true"] { background:var(--ink); color:var(--bg); border-color:var(--ink); font-weight:600; }
button:disabled { opacity:.35; cursor:default; }
.tk-out { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin:4px 0 10px; }
.tk-out span { display:block; font-size:.75rem; color:var(--soft); text-transform:uppercase; letter-spacing:.06em; } .tk-out b { font-variant-numeric: tabular-nums; }
.tk-copy { width:100%; } .tk-copied { display:block; font-size:.8rem; color:var(--soft); min-height:1.1em; margin-top:4px; }
.curve { margin-top:22px; } .curve .chart { max-width: 660px; }
.acct input { border:1.5px solid var(--soft); background:var(--card); font-weight:600; } .acct input:focus { outline:2px solid var(--accent); outline-offset:1px; }
.when { margin:0 0 8px; display:flex; align-items:baseline; flex-wrap:wrap; gap:4px 8px; } .when b { font-size:2rem; font-weight:800; line-height:1; letter-spacing:.01em; }
.when span { color:var(--soft); font-size:.85rem; }
.sched { margin-top:18px; background:var(--card); border:1px solid var(--line); border-radius:14px; padding:14px 18px 8px; }
.sched h3 { font-size:.8rem; text-transform:uppercase; letter-spacing:.07em; color:var(--soft); margin:0 0 6px; }
.sched ol { list-style:none; margin:0; padding:0; } .sched li { border-top:1px solid var(--line); } .sched li:first-child { border-top:0; }
.sched a, .sched .row { display:grid; grid-template-columns:minmax(74px, auto) minmax(84px, auto) 1fr; gap:4px 14px; align-items:baseline; padding:9px 0; color:var(--ink); text-decoration:none; }
.sched b { font-size:1.35rem; font-weight:800; font-variant-numeric:tabular-nums; white-space:nowrap; } .sched span { color:var(--soft); } .sched em { font-style:normal; font-weight:600; }
.sched a em { color:var(--accent); }
.sched li { display:flex; align-items:flex-start; gap:12px; } .sched li > a, .sched li > .row { flex:1 1 auto; min-width:0; }
.sched input.done { flex:0 0 auto; width:26px; height:26px; margin:11px 0 0; padding:0; accent-color:var(--accent); cursor:pointer; }
.nb { margin-top:16px; }
.sched li.is-done > a, .sched li.is-done > .row { opacity:.45; } .sched li.is-done em { text-decoration:line-through; } .card.is-done { opacity:.5; align-self:start; padding-bottom:12px; } .card.is-done > *:not(.when):not(h2):not(.play):not(.ticket) { display:none; } .card.is-done > .ticket { border-top:0; margin-top:8px; padding-top:0; } .card.is-done .ticket > *:not(.tk-row-fill) { display:none; } .card.is-done .play { margin:0; text-decoration:line-through; } .card.is-done::after { content:'Done. Untick it in the list above to open it again.'; display:block; margin-top:6px; color:var(--soft); font-size:.85rem; }
.ledger-conn { margin-top:12px; background:var(--card); border:1px solid var(--line); border-radius:14px; padding:12px 18px; }
.ledger-conn summary { cursor:pointer; font-weight:700; } .ledger-conn summary span { font-weight:400; color:var(--soft); }
.ledger-conn label { font-size:.78rem; color:var(--soft); display:block; margin-top:10px; } .lg-row { display:flex; gap:8px; } .lg-row input { flex:1 1 auto; margin-top:0; }
#lg-forget { margin-top:10px; }
.ledger-panel { margin-top:18px; } .ledger-panel h3 { font-size:.8rem; text-transform:uppercase; letter-spacing:.07em; color:var(--soft); margin:0 0 6px; }
.win-back { position:fixed; inset:0; z-index:900; background:rgba(10,10,8,.55); display:flex; align-items:center; justify-content:center; padding:18px; }
.win-box { background:var(--card); color:var(--ink); border-radius:18px; padding:20px 20px 16px; max-width:420px; width:100%; max-height:85vh; overflow:auto; box-shadow:0 12px 40px rgba(0,0,0,.35); border-top:6px solid #2f6b3a; }
.win-box h2 { margin:0 0 8px; font-size:1.5rem; } .win-box ul { list-style:none; margin:0; padding:0; } .win-box li { border-top:1px solid var(--line); padding:8px 0; } .win-box li span, .win-box li strong { display:block; }
.win-box li strong { color:#2f6b3a; font-size:1.25rem; } .win-sum { color:var(--soft); margin:8px 0 12px; } .win-ok { width:100%; min-height:46px; background:var(--accent); color:var(--bg); border:0; font-weight:700; border-radius:12px; }
.md-box { border-top-color:var(--accent); } .md-form { margin-top:4px; } .md-f { display:block; font-size:.8rem; color:var(--soft); margin-top:10px; }
.md-f input, .md-f select { display:block; width:100%; margin-top:3px; padding:9px 10px; font:inherit; font-size:1rem; color:var(--ink); background:var(--bg); border:1.5px solid var(--soft); border-radius:9px; }
.md-sub { font-weight:700; margin:14px 0 0; border-top:1px solid var(--line); padding-top:10px; } .md-msg { color:var(--warn); min-height:1.2em; margin:8px 0; }
.md-btns { display:grid; grid-template-columns:1fr 2fr; gap:10px; } .md-cancel { min-height:46px; border-radius:12px; } .md-skip { width:100%; margin-top:10px; background:none; border:0; color:var(--soft); text-decoration:underline; }
.win-fx { position:fixed; inset:0; width:100vw; height:100vh; z-index:1000; pointer-events:none; }
@media (prefers-color-scheme: dark) { .win-box li strong { color:#7fbf86; } }
.lg-head { display:flex; justify-content:space-between; align-items:baseline; } .lg-open { font-weight:700; }
.lg-tiles { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin:4px 0 8px; } .lg-tiles div { border:1px solid var(--line); border-radius:10px; padding:8px 10px; }
.lg-tiles span { display:block; font-size:.72rem; text-transform:uppercase; letter-spacing:.06em; color:var(--soft); } .lg-tiles b { display:block; font-size:1.3rem; font-variant-numeric:tabular-nums; } .lg-tiles small { color:var(--soft); font-size:.8rem; }
.pos { color:#2f6b3a; } .neg { color:var(--warn); } @media (prefers-color-scheme: dark) { .pos { color:#7fbf86; } }
.lg-prog { margin:6px 0 6px; font-size:.92rem; } .lg-bar { height:10px; border-radius:5px; background:var(--line); overflow:hidden; } .lg-bar span { display:block; height:100%; background:#2f6b3a; }
.lg-list li.loss .lg-res { color:var(--warn); } .lg-list li.win .lg-res { color:#2f6b3a; }
.lg-day { margin-top:12px; font-weight:700; margin:0 0 4px; } .lg-list { list-style:none; margin:0; padding:0; } .lg-list li { border-top:1px solid var(--line); padding:8px 0; }
.lg-list li:first-child { border-top:0; } .lg-list span { display:block; } .lg-res { font-weight:600; } 
.lg-total { font-weight:700; margin:6px 0 10px; } .lg-table { margin-top:6px; } .lg-table td, .lg-table th { font-variant-numeric:tabular-nums; white-space:nowrap; } .lg-table tbody th { font-weight:600; } .lg-table td, .lg-table th { padding:6px 4px; font-size:.86rem; } .lg-table td:nth-child(n+4) { text-align:right; } .lg-table thead th:nth-child(n+4) { text-align:right; }
.mood { display:flex; align-items:center; gap:14px; margin-top:14px; max-width:560px; } .mood svg { flex:0 0 auto; display:block; }
.mood p { margin:0; } .mood .mood-name { font-size:1.15rem; font-weight:800; color:var(--ink); } .mood-text { color:var(--ink); } .mood-note { color:var(--soft); font-size:.82rem; margin-top:3px !important; }
.about { margin-top:14px; max-width:640px; } .about summary { display:inline-flex; align-items:center; gap:8px; min-height:44px; padding:8px 16px; border:1.5px solid var(--accent); border-radius:12px; color:var(--accent); font-weight:700; cursor:pointer; list-style:none; } .about summary::-webkit-details-marker { display:none; } .about summary::after { content:'+'; font-size:1.2rem; line-height:1; } .about[open] summary::after { content:'\\2212'; } .about summary:focus-visible { outline:2px solid var(--ink); outline-offset:2px; } .about p { margin:10px 0 0; background:var(--card); border:1px solid var(--line); border-left:4px solid var(--accent); border-radius:12px; padding:12px 16px; color:var(--ink); }
[hidden] { display:none !important; }
.sched .ord { grid-column:2 / -1; font-size:1.02rem; font-weight:800; color:var(--ink); } .sched .ord:empty { display:none; } .sched .ord.skip { color:var(--soft); } .sched .ord.chk { color:var(--warn); }
.sched li.balchk { align-items:flex-start; } .sched input.bal-ok { flex:0 0 auto; width:26px; height:26px; margin:11px 0 0; padding:0; accent-color:var(--accent); cursor:pointer; }
.sched .balchk .row { cursor:pointer; display:block; padding:9px 0; } .sched .balchk b { display:block; font-size:1.05rem; } .sched .balchk .row > span, .sched .balchk em { display:block; } .sched .balchk .row > span { color:var(--ink); font-weight:700; } .sched .balchk #balchk-amt { color:var(--ink); } .sched .balchk em small { display:block; font-weight:400; color:var(--soft); font-size:.82rem; } .sched li.balchk.is-done > .row { opacity:.45; }
.tk-warn { color:var(--warn); font-weight:700; margin:0 0 8px; } .tk-sum.chk { color:var(--warn); } .tk-sum.skip { color:var(--soft); }
.tk-q { border:1.5px solid var(--accent); border-radius:10px; padding:8px 10px; margin:0 0 8px; } .tk-q p { margin:0 0 6px; font-weight:700; }
.tk-q .seg button[aria-pressed="true"] { background:var(--ink); color:var(--bg); border-color:var(--ink); font-weight:600; }
.why-fold { margin-top:10px; } .why-fold summary { cursor:pointer; color:var(--soft); font-size:.9rem; } .why-fold .why { margin-top:6px; }
.acct-more { margin-top:10px; } .acct-more summary { cursor:pointer; color:var(--soft); font-size:.9rem; } .acct-more[open] summary { margin-bottom:8px; }
.acct-confirm { margin-top:8px; border:1.5px solid var(--accent); border-radius:10px; padding:8px 10px; } .acct-confirm p { margin:0 0 6px; font-weight:700; }
.acct-confirm div { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
.more { margin-top:22px; } .links { display:flex; flex-wrap:wrap; gap:6px 18px; margin-top:12px; } .links a { font-weight:600; }
.nav { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:14px; max-width:560px; } .nav a { display:flex; align-items:center; justify-content:center; min-height:48px; padding:10px 14px; border-radius:12px; background:var(--accent); color:var(--bg); font-weight:700; text-decoration:none; text-align:center; line-height:1.25; } .nav a:hover, .nav a:focus-visible { filter:brightness(1.12); outline:2px solid var(--ink); outline-offset:2px; }
"""

LEDGER_JS = """
(function () {
  var data = JSON.parse(document.getElementById('wh-data').textContent);
  var REPO = data.ledger_repo, KEYNAME = 'wildhorse-ledger-key';
  var API = 'https://api.github.com/repos/' + REPO;
  var FIELDS = ['date', 'index', 'label', 'play', 'side', 'lots', 'fill', 'stop_points', 'dollars_per_point_1lot', 'ticked_ny',
                'status', 'fill_source', 'entry', 'exit', 'exit_reason', 'points', 'dollars', 'R', 'scored_utc', 'edited', 'note'];
  function $(id) { return document.getElementById(id); }
  var conn = $('ledger-conn'), panel = $('ledger-panel');
  if (!conn || !panel || !REPO) return;
  var stateEl = $('lg-state'), statusEl = $('lg-status'), form = $('lg-form'), keyIn = $('lg-key'), forget = $('lg-forget'), help = $('lg-help');
  var key = '';
  try { key = localStorage.getItem(KEYNAME) || ''; } catch (err) {}
  var rowsCache = null, queue = Promise.resolve(), timers = {};

  function say(t) { statusEl.textContent = t; }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function nyNow() {
    try { return new Intl.DateTimeFormat('en-GB', {timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hour12: false}).format(new Date()); }
    catch (err) { var d = new Date(); return pad(d.getHours()) + ':' + pad(d.getMinutes()); }
  }
  function clean(v) { var x = parseFloat(String(v || '').replace(/[,$ ]/g, '')); return isFinite(x) && x > 0 ? String(x) : ''; }
  function fmt(v, d) { return Number(v).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d}); }
  function money(v) { return (v < 0 ? '\\u2212$' : '$') + fmt(Math.abs(v), 2); }
  function signedR(v) { return (v < 0 ? '\\u2212' : '') + fmt(Math.abs(v), 2) + 'R'; }
  function pc(v, signed) { return (v < 0 ? '\\u2212' : (signed && v > 0 ? '+' : '')) + fmt(Math.abs(v) * 100, 2) + '%'; }

  // The results come in two views. ledger.json on this site is published: percent of the starting balance and R only.
  // summary.json in the private ledger holds the dollars, and a device with the ledger key reads that one.
  var summaryP = null;
  function getPublic() { return fetch('ledger.json', {cache: 'no-store'}).then(function (res) { return res.ok ? res.json() : null; }); }
  function getSummary() {
    if (summaryP) return summaryP;
    if (!key) { summaryP = getPublic(); return summaryP; }
    summaryP = fetch(API + '/contents/summary.json', {cache: 'no-store', headers: {'Authorization': 'Bearer ' + key, 'Accept': 'application/vnd.github.raw+json'}})
      .then(function (res) { if (!res.ok) throw new Error('no private summary'); return res.json(); })
      .then(function (L) { if (!L || L.start_balance == null) throw new Error('not a summary'); return L; })
      .catch(function () { return null; })
      .then(function (base) {
        // the balance and the last session are worked out here from the ledger itself, so a change shows at once
        if (!window.whLive) { if (base) return base; throw new Error('no summary'); }
        return window.whLive.load(key, base).then(function (live) { return Object.assign({}, base || {}, live); })
          .catch(function () { if (base) return base; throw new Error('no summary'); });
      })
      .catch(function () { return getPublic(); });
    return summaryP;
  }
  window.whSummary = getSummary;

  // CSV with quotes, enough for this ledger
  function parse(text) {
    var out = [], row = [], cell = '', q = false;
    for (var i = 0; i < text.length; i++) {
      var ch = text[i];
      if (q) { if (ch === '"') { if (text[i + 1] === '"') { cell += '"'; i++; } else q = false; } else cell += ch; }
      else if (ch === '"') q = true;
      else if (ch === ',') { row.push(cell); cell = ''; }
      else if (ch === '\\n' || ch === '\\r') { if (ch === '\\r' && text[i + 1] === '\\n') i++; row.push(cell); out.push(row); row = []; cell = ''; }
      else cell += ch;
    }
    if (cell !== '' || row.length) { row.push(cell); out.push(row); }
    out = out.filter(function (r) { return r.length > 1 || r[0] !== ''; });
    if (!out.length) return [];
    var head = out[0];
    return out.slice(1).map(function (r) { var o = {}; head.forEach(function (h, j) { o[h] = r[j] || ''; }); return o; });
  }
  function cellOut(v) { v = v == null ? '' : String(v); return /[",\\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
  function toText(rows) {
    return [FIELDS.join(',')].concat(rows.map(function (r) { return FIELDS.map(function (f) { return cellOut(r[f]); }).join(','); })).join('\\n') + '\\n';
  }
  function dec(b64) { var bin = atob(b64.replace(/\\s/g, '')), u = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return new TextDecoder().decode(u); }
  function enc(text) { var u = new TextEncoder().encode(text), bin = ''; for (var i = 0; i < u.length; i++) bin += String.fromCharCode(u[i]); return btoa(bin); }

  function call(path, method, body) {
    return fetch(API + path, {method: method || 'GET', cache: 'no-store',
      headers: {'Authorization': 'Bearer ' + key, 'Accept': 'application/vnd.github+json', 'Content-Type': 'application/json'},
      body: body ? JSON.stringify(body) : undefined});
  }
  function failWith(res) {
    var e = new Error('http ' + res.status); e.status = res.status;
    if (res.status === 401) e.words = 'GitHub did not accept the ledger key. It may have expired. Paste a new key.';
    else if (res.status === 403) e.words = 'The ledger key cannot write to the ledger. Give it Contents read and write on ' + REPO + '.';
    else if (res.status === 404) e.words = 'The ledger key cannot see ' + REPO + '. Check that the repository exists and the key has access to it.';
    else e.words = 'GitHub answered with error ' + res.status + '. Try again in a minute.';
    return e;
  }
  function load() {
    return call('/contents/trades.csv').then(function (res) {
      if (res.status === 404) {
        return call('').then(function (r2) { if (!r2.ok) throw failWith(r2); return {rows: [], sha: null}; });
      }
      if (!res.ok) throw failWith(res);
      return res.json().then(function (j) { return {rows: parse(dec(j.content || '')), sha: j.sha}; });
    });
  }
  function save(rows, sha, msg) {
    var body = {message: msg, content: enc(toText(rows))};
    if (sha) body.sha = sha;
    return call('/contents/trades.csv', 'PUT', body).then(function (res) {
      if (res.status === 409 || res.status === 422) { var e = new Error('conflict'); e.conflict = true; throw e; }
      if (!res.ok) throw failWith(res);
    });
  }
  function report(err) {
    say(err && err.words ? err.words : 'Could not reach GitHub. The tick is kept on this device only. Check the connection and tick it again.');
    if (err && (err.status === 401 || err.status === 404)) showForm(true);
  }
  function mutate(fn, msg, none) {
    function attempt(n) {
      return load().then(function (cur) {
        if (fn(cur.rows) === false) { rowsCache = cur.rows; say(none || 'Your ledger is unchanged.'); return; }   // nothing to change: no save
        return save(cur.rows, cur.sha, msg).then(function () { rowsCache = cur.rows; say('Saved to your ledger at ' + nyNow() + ' New York time.'); });
      }).catch(function (err) { if (err && err.conflict && n < 3) return attempt(n + 1); report(err); });
    }
    queue = queue.then(function () { say('Saving to your ledger.'); return attempt(0); });
    return queue;
  }
  // A step is named by its index. The noon buy is a second trade in the same index on the same day: its step is the index
  // with ":NB" after it, and its ledger row carries the index itself with the play "NB".
  function split(id) { var nb = /:NB$/.test(id); return {ix: nb ? id.slice(0, -3) : id, nb: nb}; }
  function idOf(row) { return row.index === 'CLOSE' ? 'close' : row.index + (row.play === 'NB' ? ':NB' : ''); }
  function find(rows, id, day) {
    if (id === 'shot' || id === 'mirror') return -1;           // the reader's own marks: never a ledger row
    var p = id === 'close' ? {ix: 'CLOSE', nb: false} : split(id), d = day || data.date;
    for (var i = 0; i < rows.length; i++) if (rows[i].date === d && rows[i].index === p.ix && ((rows[i].play === 'NB') === p.nb)) return i;
    return -1;
  }
  // ---- the reader's marks, kept in checks.json beside the ledger. The scorer never reads that file. ----
  var W = window.whDone || {show: function () {}, mark: function () {}, on: function () { return false; }, day: function () { return null; }, openDay: function () {}, merge: function () { return {ahead: false, days: {}}; }, onChange: function () {}};
  function loadChecks() {
    return call('/contents/checks.json').then(function (res) {
      if (res.status === 404) return {days: {}, sha: null};
      if (!res.ok) throw failWith(res);
      return res.json().then(function (j) { var d = {}; try { d = JSON.parse(dec(j.content || '')); } catch (err) {} return {days: (d && d.days) || {}, sha: j.sha}; });
    });
  }
  var checksTimer = null;
  function pushChecks() {
    function attempt(n) {
      return loadChecks().then(function (cur) {
        var before = JSON.stringify(shown()), m = W.merge(cur.days);
        if (JSON.stringify(shown()) !== before) paint();          // a mark made on another device shows at once
        if (!m.ahead) return;                                    // the file already has everything this device has
        var body = {message: 'Checklist ' + data.date, content: enc(JSON.stringify({days: m.days}, null, 1) + '\\n')};
        if (cur.sha) body.sha = cur.sha;
        return call('/contents/checks.json', 'PUT', body).then(function (res) {
          if ((res.status === 409 || res.status === 422) && n < 3) return attempt(n + 1);
          if (!res.ok) throw failWith(res);
        });
      });
    }
    // a mark that cannot be sent stays on this device and goes up with the next one, or when the page is next opened
    queue = queue.then(function () { return key ? attempt(0) : null; }).catch(function () {});
    return queue;
  }
  function pushSoon() { if (!key) return; clearTimeout(checksTimer); checksTimer = setTimeout(pushChecks, 600); }
  W.onChange(function (kind) { if (kind === 'mark') pushSoon(); });
  function rowFor(id) {
    if (id === 'close') return {date: data.date, index: 'CLOSE', label: 'All three', play: 'close', ticked_ny: nyNow()};
    var p = split(id);
    var t = document.querySelector('.ticket[data-index="' + id + '"]');
    var card = $('card-' + id);
    if (!t) return {date: data.date, index: p.ix, label: card ? (card.querySelector('h2') || {}).textContent || p.ix : p.ix, play: p.nb ? 'NB' : '', ticked_ny: nyNow()};
    var pv = $('acct-pv-' + p.ix), fill = t.querySelector('.tk-fill');
    return {date: data.date, index: p.ix, label: t.dataset.label, play: t.dataset.play || '', side: t._side || '',
            lots: (t._lots !== null && t._lots !== undefined) ? Number(t._lots).toFixed(2) : '', fill: clean(fill ? fill.value : ''),
            stop_points: t.dataset.stop || '', dollars_per_point_1lot: clean(pv ? pv.value : ''), ticked_ny: nyNow()};
  }
  function upsert(rows, row) {
    var i = find(rows, idOf(row));
    if (i < 0) { rows.push(row); return; }
    if (rows[i].status === 'scored') return;
    row.ticked_ny = rows[i].ticked_ny || row.ticked_ny;
    rows[i] = row;
  }
  function remove(rows, id) { var i = find(rows, id); if (i >= 0 && rows[i].status !== 'scored') rows.splice(i, 1); }
  // A ticket that says SKIP (a noon buy against a sale still open) or No trade (the daily cap leaves no room) is not a trade:
  // nothing is saved for it, and a row saved for it earlier is taken out.
  function noTrade(id) {
    var t = document.querySelector('.ticket[data-index="' + id + '"]');
    return !!(t && (t._skip || (t._lots !== null && t._lots !== undefined && t._lots <= 0)));
  }

  // ---- the prompt: ticking a step asks for the trade's real numbers before the step is closed out ----
  function modal(title, intro, build, onSave, extra) {
    var back = el('div', 'win-back md-back'), boxEl = el('div', 'win-box md-box');
    boxEl.setAttribute('role', 'dialog'); boxEl.setAttribute('aria-modal', 'true');
    boxEl.appendChild(el('h2', null, title));
    if (intro) boxEl.appendChild(el('p', 'note', intro));
    var form = el('div', 'md-form'); boxEl.appendChild(form);
    build(form);
    var msg = el('p', 'md-msg'); boxEl.appendChild(msg);
    var row = el('div', 'md-btns'), cancel = el('button', 'md-cancel', 'Cancel'), ok = el('button', 'win-ok', 'Save and mark done');
    cancel.type = ok.type = 'button';
    row.appendChild(cancel); row.appendChild(ok); boxEl.appendChild(row);
    if (extra) { var x = el('button', 'md-skip', extra.label); x.type = 'button'; x.addEventListener('click', function () { back.remove(); extra.run(); }); boxEl.appendChild(x); }
    function close() { back.remove(); }
    cancel.addEventListener('click', close);
    ok.addEventListener('click', function () { var err = onSave(); if (err) { msg.textContent = err; return; } close(); });
    back.appendChild(boxEl); document.body.appendChild(back);
    var first = form.querySelector('input, select'); if (first) first.focus();
  }
  function input(form, label, value, kind, options) {
    var w = el('label', 'md-f', label), inp;
    if (options) { inp = document.createElement('select'); options.forEach(function (o) { var op = document.createElement('option'); op.value = o[0]; op.textContent = o[1]; if (o[0] === value) op.selected = true; inp.appendChild(op); }); }
    else { inp = document.createElement('input'); inp.value = value == null ? '' : value; inp.autocomplete = 'off'; inp.inputMode = 'decimal'; if (kind) inp.placeholder = kind; }
    w.appendChild(inp); form.appendChild(w); return inp;
  }
  function n(v) { var x = parseFloat(String(v || '').replace(/[,$ ]/g, '')); return isFinite(x) ? x : null; }
  function promptTrade(id, done) {
    if (noTrade(id)) {
      W.mark(id, true);                                          // the reader's mark: it stays through a reload
      mutate(function (rows) { var i = find(rows, id); if (i < 0 || rows[i].status === 'scored') return false; remove(rows, id); }, 'Untick ' + id + ' ' + data.date + ', no trade',
             'Marked done. The ticket says no trade, so nothing was saved to your ledger.');
      if (done) done();
      return;
    }
    var r = rowFor(id), t = document.querySelector('.ticket[data-index="' + id + '"]');
    var side, lots, fill, stop;
    modal((r.label || id) + ': ' + (data.play_names[r.play] || 'trade'), 'Record the trade as your platform shows it. These numbers go to your ledger.', function (f) {
      side = input(f, 'Side', r.side || '', null, [['', 'Choose the side'], ['buy', 'Buy'], ['sell', 'Sell']]);
      lots = input(f, 'Lots', r.lots);
      fill = input(f, 'Fill price', r.fill, 'the price you were filled at');
      stop = input(f, 'Stop, points from the fill', r.stop_points);
    }, function () {
      if (!side.value) return 'Choose the side.';
      if (!n(lots.value) || n(lots.value) <= 0) return 'Type the lots.';
      if (!n(fill.value)) return 'Type the fill price.';
      r.side = side.value; r.lots = String(n(lots.value)); r.fill = String(n(fill.value)); r.stop_points = n(stop.value) ? String(n(stop.value)) : r.stop_points;
      if (t) { var fi = t.querySelector('.tk-fill'); if (fi) fi.value = r.fill; }
      W.show(id, true);                                          // a trade taken is ticked by its row in the ledger, not by a mark
      mutate(function (rows) { upsert(rows, r); }, 'Tick ' + id + ' ' + data.date);
      if (done) done();
    }, {label: 'I did not take this trade. Mark it done', run: function () { W.mark(id, true); say('Marked done. No trade was saved.'); }});
  }
  // the close is marked done; the exits come from the TX3 screenshot
  function closeDay() {
    W.mark('close', true);
    mutate(function (rows) { var i = find(rows, 'close'); if (i >= 0) return false; upsert(rows, rowFor('close')); }, 'Tick close ' + data.date, 'Marked done.');
    afterClose();
  }
  // the screenshot reader opens once the close and the personal account step are both ticked, so that step is not scrolled past
  function afterClose() {
    var c = boxOf('close'), m = boxOf('mirror'), s = boxOf('shot'), mLi = m ? m.closest('li') : null;
    if (c && c.checked && (!m || (mLi && mLi.hidden) || m.checked) && s && !s.checked) openShot(data.date);
  }
  var shotFor = data.date;
  function openShot(day) {
    shotFor = day || data.date;
    if (window.whShotOpen) window.whShotOpen();
    var box = $('shot'); if (!box || $('sh-none')) return;
    var b = el('button', 'sh-none', 'No screenshot to upload. Mark it done'); b.type = 'button'; b.id = 'sh-none';
    b.addEventListener('click', function () { W.mark('shot', true, shotFor); if (window.whShotClose) window.whShotClose(); say('Marked done. Nothing was saved to your ledger.'); });
    box.appendChild(b);
  }
  // for the screenshot reader on this page
  window.whLedger = {
    PLAYS: data.play_names,
    hasKey: function () { return !!key; },
    has: function (day, id) { return inLedger(day, id); },                                         // does the ledger show this step done
    any: function (day) { return (rowsCache || []).some(function (r) { return r.date === day && r.index !== 'CLOSE' && r.play !== 'close'; }); },
    openShot: openShot,
    rows: function () { return load().then(function (cur) { rowsCache = cur.rows; return cur.rows; }); },
    saveRows: function (fn, msg) {
      function attempt(n) {
        return load().then(function (cur) {
          fn(cur.rows);
          return save(cur.rows, cur.sha, msg).then(function () { rowsCache = cur.rows; });
        }).catch(function (err) { if (err && err.conflict && n < 3) return attempt(n + 1); throw new Error(err && err.words ? err.words : 'Could not save to the ledger. Check the connection and try again.'); });
      }
      return attempt(0).then(function () {
        summaryP = null; render(); syncAccount(); paint();
        return 'Saved. Your balance and the last session are updated.';
      });
    }
  };
  window.whShotSaved = function (dates) {
    dates.forEach(function (d) { W.mark('shot', true, d); });    // the screenshot step of each day the picture holds
    if (window.whShotClose) setTimeout(window.whShotClose, 4000);
  };

  var lis = Array.prototype.slice.call(document.querySelectorAll('.sched li[data-step]'));
  function boxOf(id) { for (var i = 0; i < lis.length; i++) if (lis[i].getAttribute('data-step') === id) return lis[i].querySelector('input.done'); return null; }
  lis.forEach(function (li) {
    var id = li.getAttribute('data-step'), box = li.querySelector('input.done');
    box.addEventListener('change', function () {
      if (!key) return;
      if (box.checked) {
        W.show(id, false);                                        // held until the step is dealt with below
        if (id === 'shot') openShot(data.date);                   // ticked when a screenshot is saved, or by its "no screenshot" button
        else if (id === 'close') closeDay();
        else if (id === 'mirror') { W.mark(id, true); afterClose(); }
        else promptTrade(id);
      } else {
        W.mark(id, false);
        // a trade not yet scored leaves the ledger with its tick; a step that was only a mark has nothing there
        if (id !== 'shot' && id !== 'mirror') mutate(function (rows) { var i = find(rows, id); if (i < 0 || rows[i].status === 'scored') return false; remove(rows, id); }, 'Untick ' + id + ' ' + data.date, 'Unticked.');
      }
    });
  });
  // a ticked trade follows later changes to its ticket: the fill, the side, the account numbers
  function later(id) {
    if (!key) return;
    var box = boxOf(id);
    if (!box || !box.checked) return;
    clearTimeout(timers[id]);
    // only a trade already saved follows its ticket. A step marked done with "I did not take this trade" has no row and gets none
    timers[id] = setTimeout(function () {
      var r = rowFor(id), skip = noTrade(id);
      mutate(function (rows) {
        var i = find(rows, id);
        if (i < 0 || rows[i].status === 'scored') return false;
        if (skip) remove(rows, id); else upsert(rows, r);
      }, (skip ? 'Remove ' : 'Update ') + id + ' ' + data.date);
    }, 1500);
  }
  Array.prototype.forEach.call(document.querySelectorAll('.ticket'), function (t) {
    var id = t.dataset.index;
    Array.prototype.forEach.call(t.querySelectorAll('.tk-fill, .tk-a, .tk-b'), function (el) { el.addEventListener('input', function () { later(id); }); });
    Array.prototype.forEach.call(t.querySelectorAll('.seg button'), function (b) { b.addEventListener('click', function () { later(id); }); });
  });
  Array.prototype.forEach.call(document.querySelectorAll('.acct input'), function (el) {
    el.addEventListener('input', function () { Array.prototype.forEach.call(document.querySelectorAll('.ticket'), function (t) { later(t.dataset.index); }); });
  });

  function dayWords(iso) {
    var p = iso.split('-'), d = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2]));
    return d.toLocaleDateString('en-US', {weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC'});
  }
  function weekStart(iso) {
    var p = iso.split('-'), d = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])), wd = (d.getUTCDay() + 6) % 7;
    d.setUTCDate(d.getUTCDate() - wd);
    return d.toISOString().slice(0, 10);
  }
  function el(tag, cls, text) { var x = document.createElement(tag); if (cls) x.className = cls; if (text != null) x.textContent = text; return x; }
  function patch(L, d) {
    // a starting balance saved on a connected device shows at once, before the next run republishes the results
    var sb = d && parseFloat(d.start_balance), adj = d ? (parseFloat(d.adjustment) || 0) : 0;
    if (!sb || !(sb > 0) || (Math.abs(sb - L.start_balance) < 0.005 && Math.abs(adj - (L.adjustment || 0)) < 0.005)) return L;
    var tt = L.trades_dollars != null ? L.trades_dollars : (L.total_dollars || 0);
    L.start_balance = sb; L.adjustment = adj; L.balance = Math.round((sb + adj + tt) * 100) / 100; L.total_dollars = Math.round((L.balance - sb) * 100) / 100;
    L.target.dollars = Math.round(sb * L.target.pct * 100) / 100; L.target.reached_pct = L.target.dollars ? L.total_dollars / L.target.dollars : 0;
    L.overall.floor = Math.round(sb * (1 - L.overall.pct) * 100) / 100; L.overall.room = Math.round((L.balance - L.overall.floor) * 100) / 100;
    var bal = sb + adj; (L.days || []).forEach(function (x) { bal = Math.round((bal + x.dollars) * 100) / 100; x.balance = bal; });
    L.patched = true;
    return L;
  }
  function render() {
    getSummary().then(function (L) {
      if (L && !L.public && key) return getSettings().then(function (cur) { return patch(L, cur.data); }, function () { return L; });
      return L;
    }).then(function (L) {
      panel.textContent = '';
      if (!L) { panel.hidden = true; return; }
      panel.hidden = false;
      var pub = !!L.public;                      // the published view: percent of the starting balance and R, no dollars
      var head = el('div', 'lg-head');
      head.appendChild(el('h3', null, 'My results'));
      var open = el('a', 'lg-open', 'Full ledger'); open.href = 'ledger.html'; head.appendChild(open);
      panel.appendChild(head);
      var tiles = el('div', 'lg-tiles');
      function tile(name, value, cls, small) { var d = el('div'); d.appendChild(el('span', null, name)); d.appendChild(el('b', cls, value)); if (small) d.appendChild(el('small', null, small)); tiles.appendChild(d); }
      var words = L.trades + (L.trades === 1 ? ' trade' : ' trades');
      if (pub) {
        tile('Profit', pc(L.total_pct, true), L.total_pct >= 0 ? 'pos' : 'neg', 'of the starting balance');
        tile('From the trades', signedR(L.total_R), null, 'in ' + words);
      } else {
        tile('Balance', money(L.balance), null, 'started at ' + money(L.start_balance));
        tile('Profit', (L.total_dollars > 0 ? '+' : '') + money(L.total_dollars), L.total_dollars >= 0 ? 'pos' : 'neg',
             (L.adjustment ? money(L.adjustment) + ' before the ledger, ' : '') + signedR(L.total_R) + ' in ' + words);
      }
      panel.appendChild(tiles);
      var t = L.target, frac = Math.max(0, Math.min(1, t.reached_pct || 0)), way = Math.round(Math.max(0, t.reached_pct) * 100) + '% of the way.';
      panel.appendChild(el('p', 'lg-prog', pub ? 'Profit target: ' + way + ' Room to the loss limit: ' + pc(L.overall.room_pct) + ' of the starting balance.'
        : 'Profit target: ' + money(Math.max(0, L.total_dollars)) + ' of ' + money(t.dollars) + ', ' + way + ' Room to the loss limit: ' + money(L.overall.room) + '.'));
      var bar = el('div', 'lg-bar'), fill = el('span'); fill.style.width = (frac * 100).toFixed(1) + '%'; bar.appendChild(fill); panel.appendChild(bar);
      if (L.days && L.days.length) {
        var d = L.days[L.days.length - 1];
        panel.appendChild(el('p', 'lg-day', 'Last session, ' + dayWords(d.date)));
        var ul = el('ul', 'lg-list');
        L.trades_list.filter(function (x) { return x.date === d.date; }).forEach(function (x) {
          var li = el('li', (pub ? x.R : x.dollars) >= 0 ? 'win' : 'loss');
          li.appendChild(el('b', null, x.label + ': ' + x.play_name));
          li.appendChild(el('span', null, (x.side === 'buy' ? 'Bought ' : 'Sold ') + (pub ? '' : fmt(x.lots, 2) + ' lots ') + 'at ' + fmt(x.entry, 1) + (x.fill_source === 'model' ? ', the page price' : '') + '. ' + (x.exit_reason === 'stop' ? 'Stopped out at ' : 'Closed at 16:00 at ') + fmt(x.exit, 1) + '.'));
          li.appendChild(el('span', 'lg-res', (pub ? pc(x.pct, true) : (x.dollars > 0 ? '+' : '') + money(x.dollars)) + ', ' + signedR(x.R)));
          ul.appendChild(li);
        });
        panel.appendChild(ul);
        panel.appendChild(el('p', 'lg-total', 'Day total: ' + (pub ? pc(d.pct, true) : (d.dollars > 0 ? '+' : '') + money(d.dollars)) + ', ' + signedR(d.R) + '.'
          + (L.streak && L.streak.days > 1 ? ' ' + L.streak.days + ' ' + L.streak.kind + ' days in a row.' : '')));
      } else {
        panel.appendChild(el('p', 'note', 'No scored trades yet. Tick a step after you place the trade. It is scored after the 16:00 close.'));
      }
      if (L.pending && L.pending.length) panel.appendChild(el('p', 'note', L.pending.length + (L.pending.length === 1 ? ' trade is' : ' trades are') + ' waiting to be scored after the close.'));
      if (L.no_fill && L.no_fill.length) panel.appendChild(el('p', 'note', L.no_fill.length + (L.no_fill.length === 1 ? ' trade has' : ' trades have') + ' no fill price and ' + (L.no_fill.length === 1 ? 'is' : 'are') + ' not scored. Type the entry and exit on the ledger page, or delete the trade if you did not take it.'));
      panel.appendChild(el('p', 'note', 'Updated ' + L.updated_new_york + ' New York time.' + (L.patched ? ' The account numbers saved from this device are shown. The ledger page catches up at the next run.' : '')
        + (pub ? (key ? ' Percent and R are shown. The dollar view is written to your private ledger at the next run.' : ' Percent and R are shown. Dollars show on a device that has the ledger key.') : '')));
    }).catch(function () { panel.hidden = true; });
  }


  // ---- the account numbers are linked to the ledger ----
  var acctLink = $('acct-link'), syncing = false, ledgerSummary = null, acctTimer = null;
  function acctInputs() { return Array.prototype.slice.call(document.querySelectorAll('.acct input')); }
  function setAcct(id, v) { var x = $(id); if (x && v != null && v !== '') { x.value = v; } }
  function applyAccount(bal, acc) {
    syncing = true;
    if (bal) { setAcct('acct-bal', Math.round(bal * 100) / 100); var be = $('acct-bal'); if (be) be.dataset.src = 'from your ledger' + (ledgerSummary && ledgerSummary.updated_new_york ? ', updated ' + ledgerSummary.updated_new_york + ' New York' : ''); }
    if (acc && acc.risk_pct) setAcct('acct-risk', acc.risk_pct);
    if (acc && acc.pv) Object.keys(acc.pv).forEach(function (k) { setAcct('acct-pv-' + k, acc.pv[k]); });
    var b = $('acct-bal'); if (b) b.dispatchEvent(new Event('input'));
    syncing = false;
  }
  function getSettings() {
    return call('/contents/settings.json').then(function (res) {
      if (res.status === 404) return {data: {}, sha: null};
      if (!res.ok) throw failWith(res);
      return res.json().then(function (j) { var d = {}; try { d = JSON.parse(dec(j.content || '')); } catch (err) {} return {data: d, sha: j.sha}; });
    });
  }
  function saveAccount() {
    var b = num2($('acct-bal')), r = num2($('acct-risk')), pv = {};
    Array.prototype.forEach.call(document.querySelectorAll('.acct input[id^="acct-pv-"]'), function (x) { var v = num2(x); if (v) pv[x.id.slice(8)] = v; });
    acctLink.textContent = ' Saving to your ledger.';
    function attempt(n) {
      return getSettings().then(function (cur) {
        var d = cur.data || {};
        if (r) d.risk_pct = r;
        d.pv = Object.assign({}, d.pv || {}, pv);
        if (b) {
          var S = ledgerSummary && !ledgerSummary.public ? ledgerSummary : null;        // dollars are in the private view only
          var start = parseFloat(d.start_balance) || (S ? S.start_balance : b);
          var tradesTotal = S ? (S.trades_dollars != null ? S.trades_dollars : (S.total_dollars || 0)) : 0;
          d.start_balance = start;
          d.adjustment = Math.round((b - start - tradesTotal) * 100) / 100;   // the balance typed here, less the start and the ledger's trades
        }
        var body = {message: 'Update the account numbers', content: enc(JSON.stringify(d, null, 1) + '\\n')};
        if (cur.sha) body.sha = cur.sha;
        return call('/contents/settings.json', 'PUT', body).then(function (res) {
          if ((res.status === 409 || res.status === 422) && n < 2) return attempt(n + 1);
          if (!res.ok) throw failWith(res);
          if (S && b) { S.start_balance = d.start_balance; S.adjustment = d.adjustment; S.balance = b; }
          render();
          summaryP = null;
          acctLink.textContent = ' Saved to your ledger at ' + nyNow() + ' New York time. The ledger page and your other devices show it when they are reloaded.';
        });
      });
    }
    return attempt(0).catch(function (err) { acctLink.textContent = ' ' + (err && err.words ? err.words : 'Could not save to the ledger. The numbers are kept on this device.'); });
  }
  function num2(el) { if (!el) return null; var v = parseFloat(String(el.value).replace(/[,$ ]/g, '')); return isFinite(v) && v > 0 ? v : null; }
  // a change is saved to the ledger only when it is confirmed, after the box is left
  function confirmSave() {
    var bar = $('acct-confirm'); if (!bar) { saveAccount(); return; }
    var b = num2($('acct-bal')), r = num2($('acct-risk'));
    bar.innerHTML = ''; bar.hidden = false;
    bar.appendChild(el('p', null, 'Save to your ledger: balance $' + (b ? b.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}) : '') + (r ? ', risk ' + r + '% a trade' : '') + '?'));
    var row = el('div'), yes = el('button', 'win-ok', 'Save'), no = el('button', 'md-cancel', 'Not now');
    yes.type = no.type = 'button';
    yes.addEventListener('click', function () { bar.hidden = true; saveAccount(); });
    no.addEventListener('click', function () { bar.hidden = true; acctLink.textContent = ' Not saved to the ledger. This device uses the numbers above.'; });
    row.appendChild(no); row.appendChild(yes); bar.appendChild(row);
  }
  acctInputs().forEach(function (x) {
    x.addEventListener('change', function (ev) {
      if (syncing || !ev.isTrusted) return;
      if (!key) { acctLink.textContent = ' Connect the ledger below to save these to your ledger.'; return; }
      confirmSave();
    });
  });
  function syncAccount() {
    getSummary().then(function (L) {
      if (!L) return;
      ledgerSummary = L;
      if (L.public) {
        // no dollars are published: the balance stays the one saved on this device, the risk and the contract sizes follow the ledger
        applyAccount(null, L.account || {});
        acctLink.textContent = key ? ' The dollar view of your ledger is written at the next run. Until then the balance here is the one saved on this device.'
                                   : ' The balance here is the one saved on this device. On a device with the ledger key it follows your ledger.';
        return;
      }
      applyAccount(L.balance, L.account || {});
      acctLink.textContent = ' Balance from your ledger, updated ' + L.updated_new_york + ' New York time.';
      getSettings().then(function (cur) {
        var d = cur.data || {};
        var tt = L.trades_dollars != null ? L.trades_dollars : (L.total_dollars || 0);
        var bal = d.start_balance ? parseFloat(d.start_balance) + (parseFloat(d.adjustment) || 0) + tt : L.balance;
        applyAccount(bal, d);
      }).catch(function () {});
    }).catch(function () {});
  }
  syncAccount();

  // the screenshot of a day is done in the ledger when every trade of that day carries a result read from a screenshot,
  // on this page or on the ledger page
  function shotIn(day) {
    var rs = (rowsCache || []).filter(function (r) { return r.date === day && r.index !== 'CLOSE' && r.play !== 'close'; });
    return rs.length > 0 && rs.every(function (r) { return r.status === 'scored' && /From the TX3 screenshot/.test(r.note || ''); });
  }
  function inLedger(day, id) { return id === 'shot' ? shotIn(day) : find(rowsCache || [], id, day) >= 0; }
  function shown() { return lis.map(function (li) { var id = li.getAttribute('data-step'); return W.on(id) || inLedger(data.date, id); }); }
  // a step is ticked when the reader marked it done or the ledger shows it done
  function paint() {
    lis.forEach(function (li) { var id = li.getAttribute('data-step'); W.show(id, W.on(id) || inLedger(data.date, id)); });
    if (window.whDay && window.whDay.refresh) window.whDay.refresh();
  }
  function showForm(on) {
    W.owned = !on;
    var own = document.querySelector('.sched li[data-step="mirror"]');
    if (own) own.hidden = on;                                    // the personal account step is the key holder's own reminder
    if (window.whDay && window.whDay.refresh) window.whDay.refresh();
    form.hidden = !on; forget.hidden = on;
    stateEl.textContent = on ? 'not connected on this device' : 'connected';
    help.textContent = on ? 'Paste your ledger key once and this device remembers it. Ticks are then saved to your private ledger, and your results show at the top of this page.'
                          : 'This device saves your ticks to your private ledger. Type your fill price in the order ticket when you are filled, then tick the step. A ticked card keeps its fill box, so you can still correct the fill.';
  }
  function start() {
    showForm(false);
    say('Reading your ledger.');
    return load().then(function (cur) {
      rowsCache = cur.rows;
      // the marks file is read with it. If it cannot be read, the marks on this device stand.
      return loadChecks().then(function (c) { if (W.merge(c.days).ahead) pushSoon(); }, function () {});
    }).then(function () {
      paint();
      say('Ledger read at ' + nyNow() + ' New York time.');
    }).catch(function (err) { report(err); });
  }
  $('lg-save').addEventListener('click', function () {
    var v = (keyIn.value || '').trim();
    if (!v) { say('Paste the key first.'); return; }
    key = v; keyIn.value = '';
    try { localStorage.setItem(KEYNAME, key); } catch (err) {}
    summaryP = null;                             // with the key, the dollar view can be read
    start(); render(); syncAccount();
  });
  forget.addEventListener('click', function () {
    key = ''; rowsCache = null;
    try { localStorage.removeItem(KEYNAME); } catch (err) {}
    summaryP = null;                             // without the key, back to percent and R
    showForm(true); paint(); say('The key was removed from this device.'); render(); syncAccount();
  });
  render();
  if (key) start(); else showForm(true);
})();
"""

CELEBRATE_JS = """
(function () {
  var SEEN = 'wildhorse-celebrated';
  function fmt(v) { return Math.abs(v).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}); }
  function words(iso) { var p = iso.split('-'), d = new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])); return d.toLocaleDateString('en-US', {weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC'}); }
  // the dollar view on a device with the ledger key, otherwise the published view in percent and R
  (window.whSummary ? window.whSummary() : fetch('ledger.json', {cache: 'no-store'}).then(function (r) { return r.ok ? r.json() : null; })).then(function (L) {
    if (!L || !L.trades_list) return;
    var wins = L.trades_list.filter(function (t) { return L.public ? t.R > 0 : t.dollars > 0; });
    function winId(t) { return t.date + '|' + t.index + (t.play === 'NB' ? '|NB' : ''); }    // a noon buy is a second trade in an index
    var ids = wins.map(winId);
    var seen = null;
    try { seen = JSON.parse(localStorage.getItem(SEEN)); } catch (err) {}
    if (!Array.isArray(seen)) {
      // first visit on this device: celebrate only the last session's wins, not the whole history
      var last = L.days && L.days.length ? L.days[L.days.length - 1].date : '';
      seen = ids.filter(function (id) { return id.split('|')[0] !== last; });
    }
    var fresh = wins.filter(function (t) { return seen.indexOf(winId(t)) < 0; });
    try { localStorage.setItem(SEEN, JSON.stringify(ids)); } catch (err) {}
    if (!fresh.length) return;
    popup(fresh, L);
    if (!window.matchMedia || !window.matchMedia('(prefers-reduced-motion: reduce)').matches) fireworks();
  }).catch(function () {});

  function popup(fresh, L) {
    var back = document.createElement('div'); back.className = 'win-back';
    var box = document.createElement('div'); box.className = 'win-box'; box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-labelledby', 'win-title');
    var h = document.createElement('h2'); h.id = 'win-title'; h.textContent = fresh.length === 1 ? 'Winning trade!' : fresh.length + ' winning trades!';
    box.appendChild(h);
    var total = 0, totalR = 0, pub = !!L.public, ul = document.createElement('ul');
    fresh.forEach(function (t) {
      total += pub ? 0 : t.dollars; totalR += t.R;
      var li = document.createElement('li'), b = document.createElement('b'), s = document.createElement('span'), r = document.createElement('strong');
      b.textContent = t.label + ': ' + t.play_name;
      s.textContent = words(t.date) + '. ' + (t.side === 'buy' ? 'Bought' : 'Sold') + (pub ? '' : ' ' + t.lots.toFixed(2) + ' lots') + ' at ' + t.entry.toLocaleString('en-US') + ', out at ' + t.exit.toLocaleString('en-US') + '.';
      r.textContent = pub ? '+' + t.R.toFixed(2) + 'R, +' + fmt(t.pct * 100) + '%' : '+$' + fmt(t.dollars) + ', ' + t.R.toFixed(2) + 'R';
      li.appendChild(b); li.appendChild(s); li.appendChild(r); ul.appendChild(li);
    });
    box.appendChild(ul);
    var p = document.createElement('p'); p.className = 'win-sum';
    var way = Math.round(Math.max(0, L.target.reached_pct) * 100) + '% of the way to the profit target.';
    p.textContent = pub ? (fresh.length > 1 ? 'Together: +' + totalR.toFixed(2) + 'R. ' : '') + way
                        : (fresh.length > 1 ? 'Together: +$' + fmt(total) + '. ' : '') + 'Balance now $' + fmt(L.balance) + ', ' + way;
    box.appendChild(p);
    var btn = document.createElement('button'); btn.type = 'button'; btn.className = 'win-ok'; btn.textContent = 'Nice. Close';
    function close() { back.remove(); document.removeEventListener('keydown', esc); }
    function esc(ev) { if (ev.key === 'Escape') close(); }
    btn.addEventListener('click', close); back.addEventListener('click', function (ev) { if (ev.target === back) close(); });
    document.addEventListener('keydown', esc);
    box.appendChild(btn); back.appendChild(box); document.body.appendChild(back); btn.focus();
  }

  function fireworks() {
    var c = document.createElement('canvas'); c.className = 'win-fx'; document.body.appendChild(c);
    var ctx = c.getContext('2d'), dpr = Math.min(window.devicePixelRatio || 1, 2), W, H;
    function size() { W = window.innerWidth; H = window.innerHeight; c.width = W * dpr; c.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0); }
    size(); window.addEventListener('resize', size);
    var colors = ['#ffcf4a', '#ff6b4a', '#4ad7ff', '#7dff8a', '#ff7ad9', '#ffffff', '#cc8d49'];
    var rockets = [], sparks = [], start = performance.now(), launched = 0, BURSTS = 9;
    function launch() {
      var x = W * (0.15 + Math.random() * 0.7);
      rockets.push({x: x, y: H, vx: (Math.random() - 0.5) * 1.5, vy: -(H * 0.012 + Math.random() * H * 0.004), ty: H * (0.15 + Math.random() * 0.35), col: colors[Math.floor(Math.random() * colors.length)]});
    }
    function burst(x, y, col) {
      var n = 70 + Math.floor(Math.random() * 40), col2 = colors[Math.floor(Math.random() * colors.length)];
      for (var i = 0; i < n; i++) {
        var a = Math.PI * 2 * i / n, sp = 2 + Math.random() * 4.5;
        sparks.push({x: x, y: y, vx: Math.cos(a) * sp, vy: Math.sin(a) * sp, life: 1, decay: 0.012 + Math.random() * 0.012, col: i % 3 ? col : col2});
      }
    }
    function frame(now) {
      var t = now - start;
      if (launched < BURSTS && t > launched * 380) { launch(); launched++; }
      ctx.clearRect(0, 0, W, H);
      ctx.globalCompositeOperation = 'lighter';
      rockets = rockets.filter(function (r) {
        r.x += r.vx; r.y += r.vy; r.vy += 0.12;
        ctx.fillStyle = r.col; ctx.beginPath(); ctx.arc(r.x, r.y, 2.5, 0, Math.PI * 2); ctx.fill();
        if (r.y <= r.ty || r.vy >= 0) { burst(r.x, r.y, r.col); return false; }
        return true;
      });
      sparks = sparks.filter(function (s) {
        s.x += s.vx; s.y += s.vy; s.vx *= 0.985; s.vy = s.vy * 0.985 + 0.06; s.life -= s.decay;
        if (s.life <= 0) return false;
        ctx.globalAlpha = Math.max(0, s.life); ctx.fillStyle = s.col; ctx.beginPath(); ctx.arc(s.x, s.y, 2.2, 0, Math.PI * 2); ctx.fill();
        return true;
      });
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over';
      if (launched < BURSTS || rockets.length || sparks.length) requestAnimationFrame(frame);
      else { c.remove(); window.removeEventListener('resize', size); }
    }
    requestAnimationFrame(frame);
  }
})();
"""

# The ticks in "Today in order" are the reader's own marks (at the user's word, 2026-12-16): a tick needs no ledger row and
# the ledger never clears one. A step shows ticked when the reader marked it done or its trade is in the ledger. The marks
# are kept on the device by day. A device with the ledger key also keeps them in checks.json in the private ledger, a file
# the scorer never reads, so every device with the key shows the same ticks.
DONE_JS = """
(function () {
  var data = JSON.parse(document.getElementById('wh-data').textContent);
  var STORE = 'wildhorse-marks', KEEP = 14, KEYNAME = 'wildhorse-ledger-key';
  function read() { try { var v = JSON.parse(localStorage.getItem(STORE)); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; } catch (err) { return {}; } }
  function write() { try { localStorage.setItem(STORE, JSON.stringify(days)); } catch (err) {} }
  function hasKey() { try { return !!localStorage.getItem(KEYNAME); } catch (err) { return false; } }
  var days = read(), steps = {}, listeners = [];
  function day(d, make) {
    if (!days[d] && make) days[d] = {};
    var r = days[d]; if (!r) return null;
    if (!r.done || typeof r.done !== 'object') r.done = {};
    if (!r.seen || typeof r.seen !== 'object') r.seen = {};
    return r;
  }
  function prune() { var ks = Object.keys(days).sort(); while (ks.length > KEEP) delete days[ks.shift()]; }
  function on(id, d) { var r = day(d || data.date), m = r && r.done[id]; return !!(m && m.on); }
  function fire(kind) { listeners.forEach(function (fn) { try { fn(kind); } catch (err) {} }); }
  function paint(id, v) { var s = steps[id]; if (!s) return; s.box.checked = !!v; s.li.classList.toggle('is-done', !!v); if (s.card) s.card.classList.toggle('is-done', !!v); }
  // the page before 2026-12-16 kept one day of ticks under its own name. Every tick it showed for this day is carried
  // over once as the reader's mark, with or without the key, so no tick is lost when this build first loads
  // (the user's word, 2026-12-16: "don't lose the check boxes that have already been recorded today").
  try {
    var oldKey = 'wildhorse-done-' + data.date, old = JSON.parse(localStorage.getItem(oldKey) || 'null');
    if (old && !days[data.date]) { var r0 = day(data.date, true); Object.keys(old).forEach(function (id) { if (old[id]) r0.done[id] = {on: true, t: Date.now()}; }); write(); }
    for (var i = localStorage.length - 1; i >= 0; i--) { var k = localStorage.key(i); if (k && k.indexOf('wildhorse-done-') === 0) localStorage.removeItem(k); }
  } catch (err) {}
  var api = {
    owned: false,                                  // true on a device with the ledger key: the ledger script decides what a tick does
    on: on,
    day: function (d) { return day(d, false); },
    // what a box shows: a mark of the reader's or a trade in the ledger. Nothing is marked by this.
    show: function (id, v) { paint(id, v); var r = day(data.date, true); if (v) r.seen[id] = 1; else delete r.seen[id]; write(); fire('show'); },
    // the reader's own mark for a step of a day
    mark: function (id, v, d) {
      d = d || data.date;
      var r = day(d, true), was = r.done[id];
      r.done[id] = {on: !!v, t: Math.max(Date.now(), was && was.t ? was.t + 1 : 0)};
      if (d === data.date) { paint(id, v); if (!v) delete r.seen[id]; }
      prune(); write(); fire('mark');
    },
    // the steps of the page's own day are kept with its marks, so the evening page can show what is left of the day
    openDay: function () {
      var order = [], words = {};
      Object.keys(steps).forEach(function (id) { if (!steps[id].li.hidden) order.push(id); });
      order.forEach(function (id) { words[id] = (data.steps && data.steps[id]) || id; });
      var r = day(data.date, true);
      if (JSON.stringify(r.order || []) === JSON.stringify(order) && JSON.stringify(r.steps || {}) === JSON.stringify(words)) return;
      if (r.order && String(r.stamp || '') > String(data.stamp || '')) return;      // a later build's steps are already kept
      r.order = order; r.steps = words; r.stamp = String(data.stamp || '');   // the build the steps came from: a later build's steps stand
      prune(); write(); fire('mark');
    },
    // marks from the private ledger are joined with this device's: for each step the later change stands.
    // Returns what belongs in the file, and whether this device has something the file lacks.
    merge: function (remote) {
      remote = remote && typeof remote === 'object' ? remote : {};
      // which list of steps stands for a day: the later build's; on the same build the two are the same, and a fixed rule settles a difference
      function later(a, b) { var sa = String(a.stamp || ''), sb = String(b.stamp || ''); return sa > sb || (sa === sb && JSON.stringify(a.order) > JSON.stringify(b.order)); }
      Object.keys(remote).forEach(function (d) {
        var R = remote[d]; if (!R || typeof R !== 'object' || !/^\\d{4}-\\d{2}-\\d{2}$/.test(d)) return;
        var L = day(d, true);
        Object.keys(R.done || {}).forEach(function (id) { var x = R.done[id], l = L.done[id]; if (x && typeof x.t === 'number' && (!l || x.t > l.t)) L.done[id] = {on: !!x.on, t: x.t}; });
        if (Array.isArray(R.order) && (!L.order || later(R, L))) { L.order = R.order; L.steps = R.steps || {}; L.stamp = R.stamp || ''; }
      });
      prune(); write();
      var ahead = false, out = {};
      Object.keys(days).sort().forEach(function (d) {
        var L = day(d), R = remote[d] || {}, rd = R.done || {};
        Object.keys(L.done).forEach(function (id) { if (!rd[id] || L.done[id].t > rd[id].t) ahead = true; });
        if (L.order && (!Array.isArray(R.order) || later(L, R))) ahead = true;
        out[d] = {done: L.done}; if (L.order) { out[d].order = L.order; out[d].steps = L.steps || {}; out[d].stamp = L.stamp || ''; }
      });
      return {ahead: ahead, days: out};
    },
    onChange: function (fn) { listeners.push(fn); }
  };
  Array.prototype.forEach.call(document.querySelectorAll('.sched li[data-step]'), function (li) {
    var box = li.querySelector('input.done'), id = li.getAttribute('data-step');
    steps[id] = {li: li, box: box, card: document.getElementById('card-' + id)};
    if (li.classList.contains('own')) li.hidden = !hasKey();   // the key holder's own reminder: not shown on other devices
    var r = day(data.date);
    paint(id, on(id) || !!(r && r.seen[id]));      // the first paint, before the ledger is read
    // without the ledger script in charge, a tick is simply the reader's mark
    box.addEventListener('change', function () { if (api.owned) paint(id, box.checked); else api.mark(id, box.checked); });
  });
  window.whDone = api;
})();
"""

TICKET_JS = """
(function () {
  var KEY = 'wildhorse-account';
  var data = JSON.parse(document.getElementById('wh-data').textContent);
  var TK = 'wildhorse-tickets-' + data.date;                     // what was typed into the tickets today, kept through a reload
  function load(k) { try { return JSON.parse(localStorage.getItem(k || KEY)) || {}; } catch (err) { return {}; } }
  function save(v, k) { try { localStorage.setItem(k || KEY, JSON.stringify(v)); } catch (err) {} }
  try { for (var q = localStorage.length - 1; q >= 0; q--) { var kk = localStorage.key(q); if (kk && kk.indexOf('wildhorse-tickets-') === 0 && kk !== TK) localStorage.removeItem(kk); } } catch (err) {}
  function num(el) { var v = parseFloat(String(el.value).replace(/[,$ ]/g, '')); return isFinite(v) && v > 0 ? v : null; }
  function fmt(v, d) { return v.toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d}); }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  var bal = document.getElementById('acct-bal'), risk = document.getElementById('acct-risk');
  if (!bal || !risk) return;
  var st = load(), typed = load(TK);
  if (st.bal) { bal.value = st.bal; bal.dataset.src = 'saved on this device'; } else { bal.dataset.src = 'the page default. Type your TX3 balance'; }
  if (st.risk) risk.value = st.risk;
  var tickets = Array.prototype.slice.call(document.querySelectorAll('.ticket'));
  var byId = {}; tickets.forEach(function (t) { byId[t.dataset.index] = t; });
  function nyTime(hh, mm) {
    try {
      var f = new Intl.DateTimeFormat('en-GB', {timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hour12: false});
      for (var off = 4; off <= 5; off++) {
        var d = new Date(data.date + 'T' + pad(hh + off) + ':' + pad(mm) + ':00Z');
        if (f.format(d) === pad(hh) + ':' + pad(mm)) return d;
      }
    } catch (err) {}
    return null;
  }
  function fixedSide(t) { return t.dataset.side || ''; }
  function fromPrices(t) { var p = t.dataset.play; return p === 'P3' || p === 'P4' || p === 'P5' || p === 'P6'; }
  tickets.forEach(function (t) {
    var pvKey = t.dataset.pv || t.dataset.index, pvEl = document.getElementById('acct-pv-' + pvKey);
    if (pvEl && st.pv && st.pv[pvKey]) pvEl.value = st.pv[pvKey];
    var k = typed[t.dataset.index] || {};
    [['tk-a', 'a'], ['tk-b', 'b'], ['tk-fill', 'fill']].forEach(function (x) { var el = t.querySelector('.' + x[0]); if (el && k[x[1]]) el.value = k[x[1]]; });
    t._side = fixedSide(t) || (t.dataset.play === 'P7' && k.side ? k.side : '');
    t._ans = k.ans || '';
    if (t.dataset.time) {
      var p = t.dataset.time.split(':'), d = nyTime(Number(p[0]), Number(p[1]));
      if (d) {
        var local = pad(d.getHours()) + ':' + pad(d.getMinutes());
        if (local !== t.dataset.time) t.querySelector('.tk-local').textContent = ', which is ' + local + ' on this device';
      }
    }
  });
  var balOk = document.getElementById('bal-ok'), balLi = balOk ? balOk.closest('li') : null, BK = 'wildhorse-balcheck-' + data.date;
  if (balOk) {
    balOk.checked = !!load(BK).ok; if (balLi) balLi.classList.toggle('is-done', balOk.checked);
    balOk.addEventListener('change', function () { save({ok: balOk.checked}, BK); if (balLi) balLi.classList.toggle('is-done', balOk.checked); });
  }
  function flip(x) { return x === 'buy' ? 'sell' : x === 'sell' ? 'buy' : x; }
  Array.prototype.forEach.call(document.querySelectorAll('.when-local'), function (el) {
    if (!el.dataset.nytime) return;
    var p = el.dataset.nytime.split(':'), d = nyTime(Number(p[0]), Number(p[1]));
    if (d) { var local = pad(d.getHours()) + ':' + pad(d.getMinutes()); if (local !== el.dataset.nytime) el.textContent = local + ' on this device'; }
  });
  // the daily cap on stop risk (approved 2026-12-13), the same arithmetic as engine.day_cap
  function dayCap(b, rf, nm, nn) {
    var C = data.cap || {floor: 45000, room: 0.9, max: 0.04, noon: 0.5};
    if (!b || b <= 0 || !rf) return [0, 0, 0];
    var cap = Math.max(0, Math.min(C.room * (b - C.floor), C.max * b)), unit = b * rf, m = nm * unit, n = nn * unit * C.noon;
    if (m > cap) return [cap, cap / m, 0];
    if (m + n > cap) return [cap, 1, n ? C.noon * (cap - m) / n : 0];
    return [cap, 1, C.noon];
  }
  function lotsFor(b, r, share, stop, pv) { return (b && r && pv && stop) ? Math.floor(b * r * share / 100 / (stop * pv) * 100) / 100 : null; }
  function setOrd(id, text, cls) { var o = document.querySelector('.ord[data-ord="' + id + '"]'); if (o) { o.textContent = text; o.className = 'ord' + (cls ? ' ' + cls : ''); } }
  function calc() {
    var b = num(bal), r = num(risk), keep = {bal: bal.value, risk: risk.value, pv: {}}, typedNow = {};
    var nM = tickets.filter(function (t) { return t.dataset.play !== 'NB'; }).length, nN = tickets.length - nM;
    var dc = dayCap(b, r ? r / 100 : 0, nM, nN), capLine = document.getElementById('cap-line');
    if (capLine) capLine.textContent = (b && r) ? 'Daily cap today: $' + fmt(dc[0], 0) + ' of stop risk in all, ' + Math.round((data.cap ? data.cap.room : 0.9) * 100) + '% of the $' + fmt(Math.max(0, b - (data.cap ? data.cap.floor : 45000)), 0)
      + ' room above $' + fmt(data.cap ? data.cap.floor : 45000, 0) + ' and at most ' + Math.round((data.cap ? data.cap.max : 0.04) * 100) + '% of the balance. '
      + (nM ? nM + (nM === 1 ? ' trade at $' : ' trades at $') + fmt(b * r / 100 * dc[1], 0) + ' each' + (dc[1] < 1 ? ' (cut to fit the cap)' : '') : 'No trade before noon')
      + (nN ? (dc[2] > 0 ? ', and ' + nN + (nN === 1 ? ' noon buy at $' : ' noon buys at $') + fmt(b * r / 100 * dc[2], 0) + ' each.' : ', and no noon buy today: the cap leaves no room for it.') : '.')
      + (b && dc[0] < 0.005 * b ? ' The cap is under 0.5% of the balance, and a position this small may be below the minimum size on your platform.' : '') : '';
    var amt = document.getElementById('balchk-amt'), src = document.getElementById('balchk-src');
    if (amt) amt.textContent = b ? '$' + fmt(b, 2) : 'type it under Your account';
    if (src) src.textContent = 'Source: ' + (bal.dataset.src || 'saved on this device') + '.';
    Array.prototype.forEach.call(document.querySelectorAll('.nums'), function (nm) {
      var stp = parseFloat(nm.dataset.stop), sz = nm.querySelector('.n-size'), rk = nm.querySelector('.n-risk');
      var pvEl = document.getElementById('acct-pv-' + nm.dataset.pv), lots = lotsFor(b, r, dc[1], stp, pvEl ? num(pvEl) : null);
      if (sz) sz.textContent = lots !== null ? (lots > 0 ? fmt(lots, 2) + ' lots' : 'no trade') : 'fill in your account';
      if (b && r && rk) rk.textContent = '$' + fmt(b * r / 100 * dc[1], 0);
    });
    tickets.forEach(function (t) {
      var id = t.dataset.index, pvKey = t.dataset.pv || id, pvEl = document.getElementById('acct-pv-' + pvKey), pv = pvEl ? num(pvEl) : null, stop = parseFloat(t.dataset.stop);
      var share = t.dataset.play === 'NB' ? dc[2] : dc[1];        // the share of full risk under the daily cap
      if (pvEl) keep.pv[pvKey] = pvEl.value;
      var play = t.dataset.play, ref = parseFloat(t.dataset.ref), aEl = t.querySelector('.tk-a'), bEl = t.querySelector('.tk-b'), fEl = t.querySelector('.tk-fill');
      var a = aEl ? num(aEl) : null, b2 = bEl ? num(bEl) : null, fill = fEl ? num(fEl) : null, auto = '', est = null, from = '';
      typedNow[id] = {a: aEl ? aEl.value : '', b: bEl ? bEl.value : '', fill: fEl ? fEl.value : '', side: play === 'P7' ? t._side : '', ans: t._ans};
      // a price far from the index's last close is likely the wrong box or a missing digit
      var bad = null;
      [[aEl, a], [bEl, b2], [fEl, fill]].forEach(function (x) { if (!bad && x[1] && isFinite(ref) && ref > 0 && Math.abs(x[1] / ref - 1) > 0.10) bad = x[1]; });
      var warn = t.querySelector('.tk-warn');
      if (warn) { warn.hidden = !bad; warn.textContent = bad ? fmt(bad, 1) + ' is far from the ' + t.dataset.label + "'s last close of " + fmt(ref, 1) + '. Check the index and the digits.' : ''; }
      if (fromPrices(t)) {
        if ((play === 'P3' || play === 'P4') && a && b2) { auto = b2 > a ? 'buy' : b2 < a ? 'sell' : 'none'; if (play === 'P4') auto = flip(auto); est = b2; from = '10:00'; }
        if ((play === 'P5' || play === 'P6') && a && isFinite(ref)) { auto = a > ref ? 'buy' : a < ref ? 'sell' : 'none'; if (play === 'P6') auto = flip(auto); est = a; from = '09:30'; }
        t._side = (auto === 'buy' || auto === 'sell') && !bad ? auto : '';     // the prices set the side; it cannot be tapped against them
      }
      var locked = fixedSide(t) || fromPrices(t);
      Array.prototype.forEach.call(t.querySelectorAll('.seg button[data-side]'), function (bt) {
        bt.disabled = locked ? bt.dataset.side !== t._side : false;
        bt.setAttribute('aria-pressed', bt.dataset.side === t._side ? 'true' : 'false');
      });
      // the noon buy is skipped against a morning sale that is still open: the ticket asks
      var qBox = t.querySelector('.tk-q'), question = '', skip = false, second = false;
      if (play === 'NB') {
        var m = byId[pvKey], ms = m ? m._side : 'none';
        if (!m) ms = 'none';
        if (ms === 'sell') question = 'Is your ' + t.dataset.label + ' sale still open?';
        else if (ms === 'buy') second = true;
        else if (ms !== 'none') question = 'Do you have a sale open in ' + t.dataset.label + ' right now?';
        if (qBox) {
          qBox.hidden = !question;
          qBox.querySelector('.tk-qtext').textContent = question;
          Array.prototype.forEach.call(qBox.querySelectorAll('button'), function (bt) { bt.setAttribute('aria-pressed', bt.dataset.ans === t._ans ? 'true' : 'false'); });
        }
        if (question) skip = t._ans === 'open';
      }
      var price = fill || est;
      t._lots = lotsFor(b, r, share, stop, pv);
      t._skip = skip; t._bad = bad; t._question = question && !t._ans;
      var out = t.querySelector('.tk-out'), sum = t.querySelector('.tk-sum'), zero = t._lots !== null && t._lots <= 0;
      t.querySelector('.tk-size').textContent = t._lots !== null ? fmt(t._lots, 2) + ' lots' : 'fill in your account';
      t._stopPrice = (price && t._side && !bad) ? (t._side === 'buy' ? price - stop : price + stop) : null;
      t._stopNote = (t._stopPrice !== null && !fill) ? ' from the ' + from + ' price' : '';
      t.querySelector('.tk-stop').textContent = t._stopPrice !== null ? fmt(t._stopPrice, 1) + t._stopNote
        : (t._side ? fmt(stop, 1) + ' points ' + (t._side === 'buy' ? 'below' : 'above') + ' the fill' : 'set by the side');
      var lots = t._lots !== null ? ' ' + fmt(t._lots, 2) + ' lots' : '';
      sum.textContent = ''; sum.className = 'tk-sum';
      var hide = false;
      if (bad) { sum.textContent = 'Check the price below before you trade.'; sum.className = 'tk-sum chk'; hide = true; setOrd(id, 'check the price', 'chk'); }
      else if (zero) { sum.textContent = 'No trade: the daily cap leaves no room.'; sum.className = 'tk-sum skip'; hide = true; setOrd(id, 'no trade, the cap leaves no room', 'skip'); }
      else if (t._question) { sum.textContent = 'Answer the question below first.'; sum.className = 'tk-sum chk'; hide = true; setOrd(id, 'noon buy' + lots + ', skip if your sale is open'); }
      else if (skip) { sum.textContent = 'SKIP. No noon buy in ' + t.dataset.label + '.'; sum.className = 'tk-sum skip'; hide = true; setOrd(id, 'skip: your sale is still open', 'skip'); }
      else if (auto === 'none') { sum.textContent = 'No move, so no trade.'; sum.className = 'tk-sum skip'; hide = true; setOrd(id, 'no move, no trade', 'skip'); }
      else if (t._side) {
        sum.appendChild(document.createTextNode(t._side.toUpperCase() + lots + (second ? ', a second buy' : '')));
        var sm = document.createElement('small');
        var how = t._side === 'buy' ? 'your Buy price minus ' + fmt(stop, 1) : 'your Sell price plus ' + fmt(stop, 1);
        sm.textContent = t._stopPrice !== null ? 'Stop loss ' + fmt(t._stopPrice, 1) + t._stopNote + ' (' + how + ')' : 'Stop loss price: ' + how;
        sum.appendChild(sm);
        setOrd(id, t._side.toUpperCase() + lots);
      } else {
        sum.textContent = play === 'P7' ? 'Choose the side when the stretch comes.' : 'Type the prices to get the side.';
        setOrd(id, (play === 'P7' ? 'side at the first stretch' : 'side from the ' + (play === 'P3' || play === 'P4' ? '10:00' : '09:30') + ' price') + ',' + lots);
      }
      if (out) out.hidden = hide;
      var fr = t.querySelector('.tk-row-fill'); if (fr) fr.hidden = (zero || skip || !!t._question);
    });
    save(keep); save(typedNow, TK);
  }
  function text(t) {
    if (t._skip) return t.dataset.label + ', ' + data.day + ': no noon buy. The sale is still open.';
    if (t._bad) return t.dataset.label + ', ' + data.day + ': check the prices typed in the ticket before trading.';
    if (t._lots !== null && t._lots <= 0) return t.dataset.label + ', ' + data.day + ': no trade. The daily cap leaves no room.';
    var stop = parseFloat(t.dataset.stop), when = t.dataset.win ? t.dataset.win : t.dataset.time ? 'at ' + t.dataset.time + ' New York' : 'at the first stretch, 09:45 to 15:00 New York';
    var s = t.dataset.label + ', ' + data.day + ': ' + (t._side ? t._side.toUpperCase() : 'side by the rule') + ' ' + (t._lots !== null ? fmt(t._lots, 2) + ' lots ' : '') + when + ', market order. ';
    var how = !t._side ? 'if you buy, your Buy price minus ' + fmt(stop, 1) + '; if you sell, your Sell price plus ' + fmt(stop, 1) : t._side === 'buy' ? 'your Buy price minus ' + fmt(stop, 1) : 'your Sell price plus ' + fmt(stop, 1);
    s += t._stopPrice !== null ? 'Stop loss ' + fmt(t._stopPrice, 1) + (t._stopNote || '') + ' (' + how + '). ' : 'Stop loss price: ' + how + '. ';
    return tw(s + 'Close at 4:00pm New York.');
  }
  Array.prototype.forEach.call(document.querySelectorAll('.acct input, .tk-fill, .tk-a, .tk-b'), function (el) { el.addEventListener('input', calc); });
  bal.addEventListener('input', function (ev) { if (ev.isTrusted) bal.dataset.src = 'typed on this device'; });
  tickets.forEach(function (t) {
    Array.prototype.forEach.call(t.querySelectorAll('.seg button[data-side]'), function (bt) {
      bt.addEventListener('click', function () { if (!bt.disabled) { t._side = bt.dataset.side; calc(); } });
    });
    Array.prototype.forEach.call(t.querySelectorAll('.tk-q button'), function (bt) {
      bt.addEventListener('click', function () { t._ans = bt.dataset.ans; calc(); });
    });
    t.querySelector('.tk-copy').addEventListener('click', function () {
      var s = text(t), note = t.querySelector('.tk-copied');
      function done(ok) { note.textContent = ok ? 'Copied: ' + s : s; }
      try { navigator.clipboard.writeText(s).then(function () { done(true); }, function () { done(false); }); } catch (err) { done(false); }
    });
  });
  window.whCalc = calc;
  calc();
})();
"""


DAY_CSS = """
.daybar { margin-top:16px; border-radius:14px; padding:12px 18px 10px; background:var(--card); border:1px solid var(--line); border-left:6px solid var(--accent); }
.daybar h2 { font-size:1.1rem; margin:0 0 4px; } .daybar p { margin:0 0 6px; }
.daybar.stale { border-color:var(--warn); border-left-color:var(--warn); } .daybar.stale h2 { color:var(--warn); }
.db-act { display:flex; flex-wrap:wrap; gap:10px 14px; align-items:center; margin:8px 0 4px; }
.db-build { min-height:44px; background:var(--accent); color:var(--bg); border:0; font-weight:700; border-radius:12px; padding:8px 16px; }
.db-newer { margin-top:12px; border:1px solid var(--line); border-left:6px solid var(--accent); border-radius:14px; padding:10px 18px; background:var(--card); display:flex; flex-wrap:wrap; gap:8px 14px; align-items:center; }
.db-newer p { margin:0; flex:1 1 220px; }
.sched input.done:disabled { opacity:.3; cursor:not-allowed; }
.sched li[hidden] { display:none; }
.shot button.sh-none { display:block; width:100%; margin-top:10px; min-height:44px; background:none; border:1px solid var(--line); color:var(--soft); font-weight:600; }
.sched-prog { margin:8px 0 6px; padding-top:8px; border-top:1px solid var(--line); color:var(--soft); font-size:.95rem; font-weight:600; } .sched-prog.all { color:var(--accent); font-weight:800; }
.carry { margin-top:16px; background:var(--card); border:1px solid var(--line); border-left:6px solid var(--accent); border-radius:14px; padding:12px 18px 8px; }
.carry h3 { font-size:1rem; margin:0 0 4px; } .carry ol { list-style:none; margin:0; padding:0; } .carry li { border-top:1px solid var(--line); } .carry li:first-child { border-top:0; }
.carry label { display:flex; gap:12px; align-items:flex-start; padding:9px 0; cursor:pointer; } .carry label span { font-weight:600; }
.carry input { flex:0 0 auto; width:26px; height:26px; margin:0; accent-color:var(--accent); cursor:pointer; } .carry input:disabled { cursor:not-allowed; }
.carry .note { color:var(--soft); font-size:.88rem; margin:6px 0 4px; }
.carry-done { margin:0 0 4px; font-weight:800; color:var(--accent); }
.lock-note { color:var(--soft); font-size:.88rem; margin:0 0 6px; }
.fold { margin-top:18px; background:var(--card); border:1px solid var(--line); border-radius:14px; padding:12px 18px; }
.fold > summary { cursor:pointer; font-weight:700; } .fold > summary span { font-weight:400; color:var(--soft); } .fold[open] > summary { margin-bottom:10px; }
.fold .chart { max-width:660px; } .fold table { margin-top:6px; } .fold-line { margin-top:14px; color:var(--soft); font-size:.92rem; }
"""

# The day the plays belong to, against today's date in New York: a live page, a preview or a page that was not rebuilt.
# Steps can be ticked on the plays' own trading day only. It also asks before a tick is removed, and before a tick on a
# device without the ledger key, and it loads a newer build of the page when one exists.
DAY_JS = """
(function () {
  var data = JSON.parse(document.getElementById('wh-data').textContent);
  var bar = document.getElementById('daybar'), KEYNAME = 'wildhorse-ledger-key', mode = 'live', built = null, shownNewer = false, fast = 0;
  var boxes = Array.prototype.slice.call(document.querySelectorAll('.sched input.done'));
  var schedH = document.getElementById('sched-h'), schedHText = schedH ? schedH.textContent : '';
  function el(tag, cls, text) { var x = document.createElement(tag); if (cls) x.className = cls; if (text != null) x.textContent = text; return x; }
  function key() { try { return localStorage.getItem(KEYNAME) || ''; } catch (err) { return ''; } }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function nyNow() {
    try {
      var o = {};
      new Intl.DateTimeFormat('en-US', {timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23'})
        .formatToParts(new Date()).forEach(function (p) { o[p.type] = p.value; });
      return {date: o.year + '-' + o.month + '-' + o.day, mins: (Number(o.hour) % 24) * 60 + Number(o.minute)};
    } catch (err) { var d = new Date(); return {date: d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()), mins: d.getHours() * 60 + d.getMinutes()}; }
  }
  function utc(iso) { var p = iso.split('-'); return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])); }
  function words(iso) { return utc(iso).toLocaleDateString('en-GB', {weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC'}).replace(',', ''); }
  function kind(iso) {
    var wd = utc(iso).getUTCDay(), c = data.calendar || {};
    if (wd === 0 || wd === 6) return 'weekend';
    if (c.holidays && c.holidays[iso]) return 'holiday';
    if (c.short && c.short[iso]) return 'short';
    return 'full';
  }
  function todayWords(now) {
    var k = kind(now.date), c = data.calendar || {};
    if (k === 'weekend') return 'The market is closed today.';
    if (k === 'holiday') return 'Market closed today: ' + c.holidays[now.date] + '.';
    if (k === 'short') return 'Short session today: no trade. The exchange closes at 13:00 New York, and the rule skips short sessions.';
    return now.mins >= 960 ? "Today's session is over." : '';
  }
  function lock(on, note) {
    // after the evening build the page is for the next session; what is left of the day just closed is in its own block above the list
    boxes.forEach(function (b) { b.disabled = on; });
    var old = document.getElementById('lock-note'); if (old) old.remove();
    if (schedH) schedH.textContent = on ? words(data.date) + ' in order. New York time' : schedHText;
    if (on && schedH && note) { var p = el('p', 'lock-note', note); p.id = 'lock-note'; schedH.parentNode.insertBefore(p, schedH.nextSibling); }
  }
  function work() {
    var now = nyNow(), was = mode;
    mode = now.date === data.date ? 'live' : now.date < data.date ? 'preview' : 'stale';
    if (mode === was && built === mode + now.date + (now.mins >= 960)) return;
    built = mode + now.date + (now.mins >= 960);
    bar.textContent = ''; bar.className = 'daybar' + (mode === 'stale' ? ' stale' : '');
    if (mode === 'live') { bar.hidden = true; lock(false); refresh(); return; }
    setTimeout(refresh, 0);
    bar.hidden = false;
    var t = todayWords(now);
    if (mode === 'preview') {
      bar.appendChild(el('h2', null, 'Preview for ' + words(data.date)));
      bar.appendChild(el('p', null, (t ? t + ' ' : '') + 'These plays are for ' + words(data.date) + '. The page is rebuilt that morning, and the plays can change.'));
      bar.appendChild(el('p', 'note', 'The steps cannot be marked done until that day, New York time.'));
      lock(true, 'Preview. The steps unlock on ' + words(data.date) + '.');
      return;
    }
    bar.appendChild(el('h2', null, 'These plays were for ' + words(data.date)));
    bar.appendChild(el('p', null, kind(now.date) === 'full' ? "Today's page has not been built. Do not trade from these numbers." : (t ? t + ' ' : '') + 'The next page has not been built yet.'));
    var act = el('div', 'db-act'), out = el('p', 'note');
    out.setAttribute('role', 'status');
    var a = el('a', null, 'Open the job on GitHub'); a.href = 'https://github.com/' + data.site_repo + '/actions'; a.target = '_blank'; a.rel = 'noopener'; act.appendChild(a);
    bar.appendChild(act);
    out.textContent = 'On GitHub, open "Wild Horse daily" and use the Run workflow button. The page loads the new build by itself once it is ready.';
    bar.appendChild(out);
    lock(true, 'These steps are locked. They belong to ' + words(data.date) + '.');
  }

  // ---- a newer build of the page ----
  function digits(s) { return String(s).replace(/[^0-9]/g, ''); }
  function load(b) { location.replace(location.pathname + '?b=' + digits(b.stamp) + '&t=' + Date.now()); }
  function busy() {
    var a = document.activeElement;
    if (document.querySelector('.win-back')) return true;
    if (a && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName) && a.type !== 'checkbox') return true;
    if (mode !== 'live') return false;
    return Array.prototype.some.call(document.querySelectorAll('.tk-a, .tk-b, .tk-fill'), function (x) { return x.value !== ''; });
  }
  function offer(b) {
    if (shownNewer) return; shownNewer = true;
    var box = el('div', 'db-newer'), btn = el('button', 'db-build', 'Load it');
    box.appendChild(el('p', null, b.date > data.date ? 'A newer page is ready: the plays for ' + words(b.date) + '. Load it when you have finished the steps on this page.' : 'A newer build of this page is ready. Prices you typed into the tickets are cleared when it loads.'));
    btn.type = 'button'; btn.addEventListener('click', function () { load(b); }); box.appendChild(btn);
    bar.parentNode.insertBefore(box, bar.nextSibling);
  }
  function check() {
    fetch('build.json', {cache: 'no-store'}).then(function (r) { return r.ok ? r.json() : null; }).then(function (b) {
      if (!b || !b.stamp || !b.date || b.stamp <= data.stamp) return;
      var tried = location.search.indexOf('b=' + digits(b.stamp)) >= 0;       // this load already asked for that build: do not loop
      var hold = mode === 'live' && b.date > data.date;                       // today's steps are still on this page
      if (tried || hold || busy()) offer(b); else load(b);
    }).catch(function () {});
  }

  // ---- questions before a tick changes ----
  function ask(title, body, yes, no, onYes) {
    var back = el('div', 'win-back'), box = el('div', 'win-box md-box');
    box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true');
    box.appendChild(el('h2', null, title)); box.appendChild(el('p', null, body));
    var row = el('div', 'md-btns'), n = el('button', 'md-cancel', no), y = el('button', 'win-ok', yes);
    n.type = y.type = 'button';
    function close() { back.remove(); document.removeEventListener('keydown', esc); }
    function esc(ev) { if (ev.key === 'Escape') close(); }
    n.addEventListener('click', close);
    y.addEventListener('click', function () { close(); onYes(); });
    back.addEventListener('click', function (ev) { if (ev.target === back) close(); });
    document.addEventListener('keydown', esc);
    row.appendChild(n); row.appendChild(y); box.appendChild(row); back.appendChild(box); document.body.appendChild(back);
    n.focus();
  }
  document.addEventListener('change', function (ev) {
    var box = ev.target;
    if (!box || !box.classList || !box.classList.contains('done') || !box.closest('.sched')) return;
    if (box._ok) { box._ok = false; return; }                     // confirmed: the page's own handlers take it from here
    var li = box.closest('li'), id = li ? li.getAttribute('data-step') : '', want = box.checked, k = !!key();
    var step = (data.steps && data.steps[id]) || 'This step';
    if (mode !== 'live') { box.checked = !want; ev.stopImmediatePropagation(); return; }
    if (want && k) return;                                         // with the ledger key, the trade box that opens is the confirmation
    box.checked = !want; ev.stopImmediatePropagation();           // hold the change until the reader answers
    function go() { box.checked = want; box._ok = true; box.dispatchEvent(new Event('change', {bubbles: true})); }
    if (want) ask('Mark this step done?', step + ', for ' + words(data.date) + '. This device has no ledger key, so the tick is kept on this device only.', 'Mark it done', 'Not yet', go);
    else if (!k) ask('Untick this step?', step + '. The tick is kept on this device only.', 'Untick it', 'Keep it', go);
    else if (id === 'shot' || id === 'mirror' || !(window.whLedger && window.whLedger.has && window.whLedger.has(data.date, id))) go();   // the reader's own mark: nothing in the ledger to remove
    else if (id === 'close') ask('Untick the close?', 'The close of the day is marked as not done. Trades that are already scored stay in your ledger.', 'Untick it', 'Keep it', go);
    else ask('Remove this trade from the ledger?', step + '. Unticking deletes the row of this trade from your ledger. A trade that is already scored stays in the ledger.', 'Remove it', 'Keep it', go);
  }, true);

  // ---- the checklist: how much of today is done, and what is left of the day just closed ----
  var prog = document.getElementById('sched-prog'), carry = document.getElementById('carry');
  function lastSession() {
    var d = utc(data.date);
    for (var i = 0; i < 12; i++) { d.setUTCDate(d.getUTCDate() - 1); var iso = d.toISOString().slice(0, 10); if (kind(iso) === 'full') return iso; }
    return '';
  }
  function progress() {
    if (!prog) return;
    var all = Array.prototype.filter.call(document.querySelectorAll('.sched ol > li > input[type="checkbox"]'), function (b) { return !b.closest('li').hidden; });
    var done = all.filter(function (b) { return b.checked; }).length;
    prog.hidden = mode !== 'live' || !all.length;
    prog.className = 'sched-prog' + (done === all.length ? ' all' : '');
    prog.textContent = done === all.length ? '\\u2713 Every step for today is done.' : done + ' of ' + all.length + ' steps done.';
  }
  function carryOver() {
    if (!carry) return;
    var D = window.whDone, L = window.whLedger, day = mode === 'preview' ? lastSession() : '';
    carry.textContent = ''; carry.hidden = true;
    if (!D || !day || day > nyNow().date) return;
    var rec = D.day(day), order = rec && Array.isArray(rec.order) ? rec.order.slice() : [], names = (rec && rec.steps) || {};
    function inLedger(id) { return !!(L && L.has && L.has(day, id)); }
    // a day this page was never opened on, with trades in the ledger: its screenshot is still asked for
    if (!order.length && L && L.any && L.any(day)) { order = ['shot']; names = {shot: '4:00pm, upload the TX3 screenshot of the Closed tab'}; }
    if (!order.length) return;
    var open = order.filter(function (id) { return !(D.on(id, day) || inLedger(id)); });
    carry.hidden = false;
    if (!open.length) { carry.appendChild(el('p', 'carry-done', '\\u2713 ' + words(day) + ': every step is done.')); return; }
    carry.appendChild(el('h3', null, words(day) + ': ' + open.length + (open.length === 1 ? ' step' : ' steps') + ' still open'));
    var ol = el('ol');
    open.forEach(function (id) {                                 // only what is left: a step done is not listed
      var li = el('li'), lab = el('label'), box = document.createElement('input');
      box.type = 'checkbox';
      lab.appendChild(box); lab.appendChild(el('span', null, names[id] || id)); li.appendChild(lab); ol.appendChild(li);
      box.addEventListener('change', function () {
        // the screenshot is ticked when it is saved, or by the "no screenshot" button of the reader
        if (id === 'shot' && box.checked && L && L.hasKey && L.hasKey() && L.openShot) { box.checked = false; L.openShot(day); return; }
        D.mark(id, box.checked, day);
      });
    });
    carry.appendChild(ol);
    carry.appendChild(el('p', 'note', 'These ticks are your own marks. They save nothing to the ledger. A trade you took and did not record is added on the ledger page.'));
  }
  function refresh() {
    if (mode === 'live' && window.whDone) window.whDone.openDay();
    progress(); carryOver();
  }
  if (window.whDone) window.whDone.onChange(function () { progress(); carryOver(); });
  document.addEventListener('change', function (ev) { if (ev.target && ev.target.closest && ev.target.closest('.sched')) setTimeout(progress, 0); });

  work();
  setTimeout(check, 1500);
  var n = 0;
  setInterval(function () { n++; work(); if (fast > 0) fast--; if (n % (mode !== 'live' ? 2 : 10) === 0) check(); }, 30000);
  setInterval(function () { if (fast > 0) check(); }, 10000);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) { work(); check(); } });
  window.addEventListener('pageshow', function (ev) { if (ev.persisted) { work(); check(); } });
  window.whDay = { mode: function () { return mode; }, refresh: refresh };
})();
"""


def write_page(o, path):
    e = html.escape
    d = datetime.fromisoformat(o["date"])
    cards = []
    for c in in_order(o["calls"]):
        has = bool(c.get("play"))
        nums = ""
        if has and c.get("stop_points"):
            nums = (f"<div class='nums' data-stop='{c['stop_points']}' data-pv='{e(c['index'])}'><div><span>Stop</span><b>{c['stop_points']:,.1f} points</b></div>"
                    f"<div><span>Size</span><b class='n-size'>{math.floor(c['dollars_per_point'] * 100) / 100:,.2f} lots</b></div>"
                    f"<div><span>Risk</span><b class='n-risk'>${c['risk_dollars']:,.0f}</b></div></div>"
                    f"<p class='stop-how'><b>{e(stop_how(c['stop_points'], 'P1' if c.get('december_gap') else c['play']))}</b></p>")
        ticket = ""
        if has and c.get("stop_points"):
            side = {"P1": "buy", "P2": "sell", E.SALE: "sell"}.get(c["play"], "")
            when = {"P1": "09:30", "P2": "09:30", "P3": "10:00", "P4": "10:00", "P5": "09:30", "P6": "09:30", E.SALE: "12:00"}.get(c["play"], "")
            tm = f"at {when} New York" if when else "at the first stretch, between 09:45 and 15:00 New York"
            ix = e(c["index"])
            ref = c.get("yesterday_close")
            if c["play"] in ("P3", "P4"):
                ask = (f"<div class='tk-two'><div><label for='a-{ix}'>{e(c['label'])} price at 09:30</label><input id='a-{ix}' class='tk-a' inputmode='decimal' autocomplete='off'></div>"
                       f"<div><label for='b-{ix}'>{e(c['label'])} price at 10:00</label><input id='b-{ix}' class='tk-b' inputmode='decimal' autocomplete='off'></div></div>")
            elif c["play"] in ("P5", "P6") and ref is not None:
                ask = (f"<div class='tk-row'><label for='a-{ix}'>{e(c['label'])} price at 09:30. Yesterday's 16:00 close was {ref:,.1f}</label>"
                       f"<input id='a-{ix}' class='tk-a' inputmode='decimal' autocomplete='off'></div>")
            elif c["play"] == "P7":
                ask = ("<p class='tk-how'>On a 15 minute chart, draw the 20 bar average with a band 2 ATR(14) above it and below it. "
                       "Sell at the first close above the upper band. Buy at the first close below the lower band.</p>")
            else:
                ask = ""
            ticket = (f"<div class='ticket' data-index='{ix}' data-label='{e(c['label'])}' data-stop='{c['stop_points']}' data-side='{side}' data-time='{when}' "
                      f"data-play='{e(c['play'])}' data-ref='{ref if ref is not None else ''}'>"
                      f"<h3>Order ticket</h3><p class='tk-sum' aria-live='polite'></p><p class='tk-when'>Enter {tm}<span class='tk-local'></span>. Market order.</p>{ask}<p class='tk-warn' role='alert' hidden></p>"
                      f"<div class='tk-row'><span>Side</span><div class='seg'><button type='button' data-side='buy'>Buy</button><button type='button' data-side='sell'>Sell</button></div></div>"
                      f"<div class='tk-row tk-row-fill'><label for='fill-{ix}'>{e(c['label'])} fill price</label><input id='fill-{ix}' class='tk-fill' inputmode='decimal' autocomplete='off' placeholder='type it after you are filled'></div>"
                      f"<div class='tk-out'><div><span>Size</span><b class='tk-size'></b></div><div><span>Stop loss price</span><b class='tk-stop'></b></div></div>"
                      f"<button type='button' class='tk-copy'>Copy the ticket</button><span class='tk-copied' aria-live='polite'></span></div>")
        after = ""
        lp, yc, lb = c.get("last_price"), c.get("yesterday_close"), c.get("last_bar_new_york")
        if lp is not None and yc is not None and lb and c.get("previous_session") and lb > c["previous_session"] + " 16:00":
            diff = lp - yc
            where = "level with" if abs(diff) < 0.05 else f"{abs(diff):,.1f} points {'above' if diff > 0 else 'below'}"
            after = f" After hours: the last price in the data is {lp:,.1f} at {e(lb[11:])} New York on {e(lb[:10])}, {where} yesterday's 16:00 close of {yc:,.1f}."
        why = (f"<p class='why'>Yesterday the fade {e(c['fade'])} and the follow {e(c['follow'])}. State: {e(c['state_name'])}.{after}</p>" if "state" in c else "")
        if c.get("play") == E.SALE:
            why = (f"<p class='why'>From the 16th of the month to the third Friday the plan sells all three indexes at noon. "
                   f"The table's play for today, {e(c.get('table_play_name', 'No trade'))}, is not traded.{after}</p>")
        if c.get("sits_out"):
            why = (f"<p class='why'>After the third Friday of the month the plan has no trade. In the tests the table's plays showed no edge on these days. "
                   f"The table's play for today would have been {e(c.get('table_play_name', 'No trade'))}. "
                   f"The month end trade is looked at on the last three sessions of the month.{after}</p>")
        if c.get("december_gap"):
            why = (f"<p class='why'>December gap day buy. In December the plan buys all three indexes at 09:30 on the sessions after the third Friday "
                   f"that come before the month end trade's last three sessions. Tax loss selling ends by mid December, and holiday trading, "
                   f"year end bonuses and retirement money tend to lift prices in the last weeks of the year. Over 2018 to 2025 this buy made 16.83R "
                   f"on 90 trades and won 69% of them.{after}</p>")
        me = c.get("month_end")
        if me and me.get("gap") is not None:
            led = "stocks have led" if me["gap"] > 0 else "bonds have led"
            sp_w = f"{'up' if me['stocks'] >= 0 else 'down'} {abs(me['stocks']):.1f}%"
            bd_w = f"{'up' if me['bonds'] >= 0 else 'down'} {abs(me['bonds']):.1f}%"
            base = (f"Month end trade. Over the month so far the S&amp;P 500 is {sp_w} and a 10 year bond is {bd_w} "
                    f"(yield {me['yield_now']:.2f}% on {e(me['yield_date'])}, {me['yield_month_end']:.2f}% at the last month end). "
                    f"The gap is {abs(me['gap']):.1f} points and {led}.")
            if me.get("play"):
                does = ("Funds that hold both have stocks to sell, so the plan sells at 09:30." if me["gap"] > 0
                        else "Funds that hold both have stocks to buy, so the plan buys at 09:30.")
                why = f"<p class='why'>{base} {does}{after}</p>"
            else:
                why = f"<p class='why'>{base} That is under the {E.BIG_GAP:g} points the month end trade needs, so there is no trade.{after}</p>"
        elif me:
            why = f"<p class='why'>Month end trade. It needs {e(me.get('missing') or 'figures')} and the app does not have it, so there is no trade.{after}</p>"
        wt = when_words(c.get("play")) if has else ""
        badge = (f"<p class='when'><b>{wt}</b><span>New York{', at the first stretch' if c.get('play') == 'P7' else ''}</span>"
                 f"<span class='when-local' data-nytime='{WHEN.get(c.get('play'), '')}'></span></p>" if wt else "")
        if why:
            why = f"<details class='why-fold'><summary>Why this play</summary>{why}</details>"
        cards.append(f"<section class='card{'' if has else ' none'}' id='card-{e(c['index'])}'>{badge}<h2>{e(c['label'])}</h2><p class='play'>{e(c['play_name'])}</p>"
                     f"<p class='do'>{e(c['instruction'])}</p>{nums}{ticket}{why}</section>")
    warn = ""
    if o["problems"]:
        warn = "<section class='warn'><h2>Check the data before trading</h2><ol>" + "".join(f"<li>{e(p)}</li>" for p in o["problems"]) + "</ol></section>"
    # the data check: green when every index has its last session through the 16:15 close and nothing is missing.
    # The page's script compares the page's date with today in New York and shows the result at the top.
    gaps = []
    for c in o.get("calls", []):
        lb, ps = c.get("last_bar_new_york"), c.get("previous_session")
        if not lb or not ps or lb < ps + " 16:15":
            gaps.append(f"{c.get('label', c.get('index'))}: prices end at {lb or 'no price'}, before the 16:15 close of {ps or 'the last session'}")
        me = c.get("month_end")
        if me and me.get("missing"):
            gaps.append(f"{c.get('label', c.get('index'))}: the month end trade is missing {me['missing']}")
    gaps += list(o["problems"])
    checkbox = (f"<section class='datacheck' id='datacheck' data-date='{e(o['date'])}' data-built='{e(o['generated_new_york'])}' "
                f"data-ok='{'1' if not gaps else '0'}' aria-live='polite'><p class='dc-line'></p>"
                + ("<ul>" + "".join(f"<li>{e(g)}</li>" for g in gaps) + "</ul>" if gaps else "") + "</section>")
    pv = "".join(f"<label>$ a point for 1 lot, {e(c['label'])}<input id='acct-pv-{e(c['index'])}' inputmode='decimal' autocomplete='off' value='1'></label>" for c in o["calls"])
    acct = (f"<section class='acct' id='acct'><h3>Your account</h3><div class='acct-grid'>"
            f"<label>Balance, $<input id='acct-bal' inputmode='decimal' autocomplete='off' value='{o['balance']:.2f}'></label></div>"
            "<p class='note cap-line' id='cap-line' role='status'></p><div class='acct-confirm' id='acct-confirm' hidden></div><p class='note acct-link' id='acct-link' role='status'></p>"
            f"<details class='acct-more'><summary>Change risk and contract sizes</summary><div class='acct-grid'>"
            f"<label>Risk a trade, %<input id='acct-risk' inputmode='decimal' autocomplete='off' value='{o['risk'] * 100:g}'></label>{pv}</div>"
            "<p class='note'>The order tickets use these numbers at once. On a device with the ledger key, a change is saved to your ledger when you confirm it, and every device with the key uses it. Typing the balance from your platform sets the ledger to it, as an adjustment; the starting balance stays as it is. Without the key the numbers are kept on this device only, because dollar amounts are not published. \"$ a point for 1 lot\" is in the contract details of each index on your platform. "
            "Size is rounded down, so the risk stays inside your number.</p></details></section>")
    rows_s = ""
    for c in in_order(o["calls"]):
        if c.get("play"):
            rows_s += (f"<li data-step='{e(c['index'])}'><input type='checkbox' class='done' aria-label='Mark {when_words(c['play'])} {e(c['label'])} done'><a href='#card-{e(c['index'])}'><b>{when_words(c['play'])}</b><span>{e(c['label'])}</span><em>{e(c['play_name'])}</em><strong class='ord' data-ord='{e(c['index'])}'></strong></a></li>")
    quiet = [c["label"] for c in o["calls"] if not c.get("play")]
    noon_calls = [c for c in o["calls"] if c.get("noon_buy")]
    noon_row = "".join(
        f"<li data-step='{e(c['index'])}:NB'><input type='checkbox' class='done' aria-label='Mark 12:00 {e(c['label'])} noon buy done'>"
        f"<a href='#noon-buy'><b>12:00</b><span>{e(c['label'])}</span><em>{e(E.PLAY_NAME[E.NOON_BUY])}</em><strong class='ord' data-ord='{e(c['index'])}:NB'></strong></a></li>" for c in noon_calls)
    noon = ""
    if noon_calls:
        def nb_ticket(c):
            ix, nb = e(c["index"]), c["noon_buy"]
            ref = c.get("yesterday_close")
            return (f"<div class='ticket' data-index='{ix}:NB' data-pv='{ix}' data-label='{e(c['label'])}' data-stop='{nb['stop_points']}' data-side='buy' data-time='12:00' "
                    f"data-play='{E.NOON_BUY}' data-ref='{ref if ref is not None else ''}' data-share='{nb['risk_share']:g}'>"
                    f"<h3>{e(c['label'])}: order ticket</h3><p class='tk-sum' aria-live='polite'></p>"
                    f"<div class='tk-q' hidden><p class='tk-qtext'></p><div class='seg'><button type='button' data-ans='open'>Yes, still open</button><button type='button' data-ans='closed'>No</button></div></div>"
                    f"<p class='tk-when'>Enter at 12:00 New York<span class='tk-local'></span>. Market order.</p><p class='stop-how'><b>{e(stop_how(nb['stop_points'], E.NOON_BUY))}</b></p><p class='tk-warn' role='alert' hidden></p>"
                    f"<div class='tk-row'><span>Side</span><div class='seg'><button type='button' data-side='buy'>Buy</button><button type='button' data-side='sell'>Sell</button></div></div>"
                    f"<div class='tk-row tk-row-fill'><label for='fill-{ix}-NB'>{e(c['label'])} fill price</label><input id='fill-{ix}-NB' class='tk-fill' inputmode='decimal' autocomplete='off' placeholder='type it after you are filled'></div>"
                    f"<div class='tk-out'><div><span>Size, under the daily cap</span><b class='tk-size'></b></div><div><span>Stop loss price</span><b class='tk-stop'></b></div></div>"
                    f"<button type='button' class='tk-copy'>Copy the ticket</button><span class='tk-copied' aria-live='polite'></span></div>")
        noon = ("<section class='card nb' id='noon-buy'><p class='when'><b>12:00</b><span>New York</span><span class='when-local' data-nytime='12:00'></span></p>"
                "<h2>All three indexes</h2><p class='play'>Noon buy</p>"
                "<p class='do'>At 12:00 buy each index below, unless your Wild Horse trade in that index today is a sale that is still open. "
                "Where your morning trade is a sale, the ticket asks whether it is still open. Close at 4:00pm with the rest.</p>"
                + "".join(nb_ticket(c) for c in noon_calls) +
                "<details class='why-fold'><summary>Why this buy</summary><p class='why'>On days 1 to 15 the plan adds this buy at half the risk of its other trades, or less under the daily cap; the ticket's size already includes it. In the tests the buy at noon paid where the table's "
                "trade was a buy or had no position, and lost against an open sale, so it is left out there.</p></details></section>")
    balchk = ("<li class='balchk'><input type='checkbox' class='bal-ok' id='bal-ok' aria-label='The balance matches TX3'><label for='bal-ok' class='row'><b>Before 09:30</b>"
              "<span>Check the balance: <span id='balchk-amt'></span></span><em>Does it match TX3? <small id='balchk-src'></small></em></label></li>")
    sched = ("<section class='sched'><h3 id='sched-h'>Today in order. New York time</h3><ol>" + balchk + rows_s + noon_row
             + "<li class='close' data-step='close'><input type='checkbox' class='done' aria-label='Mark 4:00pm close done'><span class='row'><b>4:00pm</b><span>All three</span><em>Close every open trade</em></span></li>"
             # the user's own reminder (2026-12-16): the trades are mirrored on a personal account. Shown on a device with the ledger key only.
             + "<li class='own' data-step='mirror' hidden><input type='checkbox' class='done' aria-label='Mark the personal account close done'><span class='row'><b>4:00pm</b><span>Personal account</span><em>Close the mirrored positions</em></span></li>"
             + "<li class='shotstep' data-step='shot'><input type='checkbox' class='done' aria-label='Mark the TX3 screenshot done'><span class='row'><b>4:00pm</b><span>TX3</span><em>Upload the screenshot of the Closed tab</em></span></li></ol>"
             + "<p class='sched-prog' id='sched-prog' role='status' hidden></p>"
             + (f"<p class='note'>No trade today: {e(', '.join(quiet))}.</p>" if quiet else "") + "</section>") if (rows_s or noon_row) else ""
    # what is left of the day just closed, filled in by the page's script on the evening page
    carry = "<section class='carry' id='carry' aria-live='polite' hidden></section>"
    # the reader is on every daily page, so the screenshot of the day just closed can be read on a page with no trade of its own
    shot_panel = shot_reader.SHOT_HTML.replace("<section class='shot' id='shot' hidden>", "<section class='shot' id='shot' data-mode='step' hidden>")
    curve, scripts = "", ""
    cv = o.get("curve")
    if cv:
        d0, d1 = date.fromisoformat(cv["first"]), date.fromisoformat(cv["last"])
        span = f"the past {round((d1 - d0).days / 30.44)} months"
        dates = f"{d0.day} {d0.strftime('%b %Y')} to {d1.day} {d1.strftime('%b %Y')}"
        svg, pts = charts.line_svg(cv["points"], "c1", f"Backtest balance of this rule over {span}, {dates}, from ${cv['start']:,.0f} to ${cv['end']:,.0f}")
        tr = total_words(cv["total_R"])
        curve = (f"<details class='fold curve' id='backtest'><summary>Backtest: {span} of this rule <span>{dates}, ${cv['start']:,.0f} to ${cv['end']:,.0f}</span></summary>"
                 f"<div class='chart'>{svg}<div id='c1-tip' class='c-tip'></div></div>"
                 f"<p class='note'>This chart is a backtest. It shows what the tables in force each month would have called on all three indexes, each trade at {o['risk'] * 100:g}% risk, "
                 f"with the spread taken out: {cv['trades']} trades, {tr}. The calls this page has published are under \"The page's own record\". "
                 f"<a href='strategy.html'>Every year from 2015 is on the strategy page.</a></p></details>")
        scripts += "<script>" + charts.JS + "whChart('c1', " + json.dumps(pts, separators=(",", ":")) + ");</script>"
    # what the monthly refit changed: one collapsed line
    tc, tabchg = o.get("table_changes"), ""
    if tc:
        if tc["changes"]:
            n = len(tc["changes"])
            body = "".join(f"<tr><td>{e(x['label'])}</td><td>{e(x['state_name'])}</td><td>{e(x['was'])}</td><td>{e(x['now'])}</td></tr>" for x in tc["changes"])
            tabchg = (f"<details class='fold tabchg' id='tabchg'><summary>Tables changed this month: {n} {'play' if n == 1 else 'plays'} <span>{e(tc['month'])} against {e(tc['previous_month'])}</span></summary>"
                      f"<table><thead><tr><th>Index</th><th>Yesterday</th><th>Was</th><th>Now</th></tr></thead><tbody>{body}</tbody></table>"
                      "<p class='note'>The tables are refitted on the first of each month from all earlier days. \"Yesterday\" is the state the play follows.</p></details>")
        else:
            tabchg = f"<p class='fold-line' id='tabchg'>Tables for {e(tc['month'])}: no play changed from {e(tc['previous_month'])}.</p>"
    # the page's own record: the calls published before their session
    fw, fchart = o.get("forward"), ""
    if fw and fw["calls"] >= FORWARD_CHART_FROM and len(fw["points"]) >= 3:
        fsvg, fpts = charts.line_svg(fw["points"], "f1", f"Running total of the calls this page published, in R, from {fw['first']} to {fw['last']}", unit="R", refs=[(0.0, "", "below")])
        fchart = f"<div class='chart'>{fsvg}<div id='f1-tip' class='c-tip'></div></div>"
        scripts += ("" if cv else "<script>" + charts.JS + "</script>") + "<script>whChart('f1', " + json.dumps(fpts, separators=(",", ":")) + ");</script>"
    md = o.get("mood")
    mood_html = ""
    if md:
        mood_html = (f"<div class='mood'>{mood.svg(md['level'], 84)}<div><p class='mood-name'>Mood: {e(md['name'])}</p><p class='mood-text'>{e(md['text'])}</p>"
                     "</div></div>")
    day_words = f"{d.strftime('%A')} {d.day} {d.strftime('%B %Y')}"
    steps = {c["index"]: f"{when_words(c['play'])} {c['label']}, {c['play_name']}" for c in o["calls"] if c.get("play")}
    for c in o["calls"]:
        if c.get("noon_buy"):
            steps[f"{c['index']}:NB"] = f"12:00 {c['label']}, {E.PLAY_NAME[E.NOON_BUY]}"
    steps["close"] = "4:00pm, close every open trade"
    steps["mirror"] = "4:00pm, personal account, close the mirrored positions"
    steps["shot"] = "4:00pm, upload the TX3 screenshot of the Closed tab"
    page_data = dict(cap=dict(floor=(o.get('day_cap') or {}).get('floor', E.EVAL_FLOOR), room=E.CAP_ROOM_SHARE, max=E.CAP_MAX, noon=E.NOON_BUY_RISK), day=day_words, date=o["date"], stamp=o["generated_utc"], ledger_repo=LEDGER_REPO, site_repo=SITE_REPO, play_names=E.PLAY_NAME,
                     steps=steps, calendar=cal.for_page(d.date()))
    scripts += ("<script id='wh-data' type='application/json'>" + json.dumps(page_data).replace("</", "<\\/") + "</script><script>" + TICKET_JS + "</script><script>" + DONE_JS
                + "</script><script>" + DAY_JS + "</script><script>" + live_summary.LIVE_JS + "</script><script>" + LEDGER_JS + "</script>" + "<script>" + shot_reader.SHOT_CORE_JS + "</script><script>" + shot_reader.SHOT_JS + "</script>" + "<script>" + CELEBRATE_JS + "</script>")
    rows = "".join(f"<tr><td>{e(r['date'])}</td><td>{e(r['index'])}</td><td>{e(E.PLAY_NAME.get(r['play'], 'No trade'))}</td><td>{e(fmt_result(r['result']))}</td></tr>" for r in reversed(o["recent"]))
    r = o["record"]
    rec = (f"{r['calls_scored']} calls scored, {total_words(r['total_R'])}, {r['wins']} with a gain." if r["calls_scored"] else "No calls scored yet.")
    rec_short = f"{r['calls_scored']} calls scored, {total_words(r['total_R'])}" if r["calls_scored"] else "no calls scored yet"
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
.stop-how {{ margin:8px 0 0; font-size:.95rem; }}
.warn {{ margin-top:18px; border:1px solid var(--warn); border-radius:14px; padding:12px 18px; }} .warn h2 {{ color:var(--warn); font-size:1rem; margin:0 0 6px; }}
.rules, .log {{ margin-top:26px; }} h3 {{ font-size:1rem; margin:0 0 8px; }}
table {{ width:100%; border-collapse:collapse; font-size:.92rem; }} td, th {{ text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); }}
footer {{ margin-top:28px; color:var(--soft); font-size:.85rem; }}
{charts.CSS}{TICKET_CSS}{DAY_CSS}{job_button.CHECK_CSS}{shot_reader.SHOT_CSS}</style></head><body><main>
<header><h1>Wild Horse: {e(d.strftime('%A'))} {d.day} {e(d.strftime('%B %Y'))}</h1>
<p>Updated {e(o['generated_new_york'])} New York time. Tables in force: {e(o['tables_month'])}.</p></header>
{checkbox}
<section class='daybar' id='daybar' aria-live='polite' hidden></section>
{warn}
{carry}{sched}{shot_panel}
{acct}
<section class='ledger-panel card' id='ledger-panel' aria-live='polite' hidden></section>
<details class='ledger-conn' id='ledger-conn'><summary>Trade ledger: <span id='lg-state'>not connected on this device</span></summary>
<p class='note' id='lg-help'></p>
<div id='lg-form'><label for='lg-key'>Ledger key</label><div class='lg-row'><input id='lg-key' type='password' autocomplete='off' autocapitalize='off' spellcheck='false'><button type='button' id='lg-save'>Connect</button></div></div>
<button type='button' id='lg-forget' hidden>Remove the key from this device</button>
<p class='note' id='lg-status' role='status'></p></details>
<div class="grid">{''.join(cards)}</div>
{noon}
<section class='more'><details class="about"><summary>The strategy in plain words</summary><p>Wild Horse is a set of fixed rules for day trading three big US stock indexes: the S&amp;P 500, the Nasdaq 100 and the Dow. Each morning it checks how two simple test trades did in each index yesterday, then picks the play that has done best after days like that in the past. Some plays go with the market's early move and some go against it, and on some days the answer is no trade. Every trade has a stop that caps the loss, risks the same small share of the account, and closes by 16:00 New York time, so nothing is held overnight. The rules come from a backtest on past prices. They had losing years in that test, and past results do not promise future ones.</p></details>
{mood_html}
<nav class="links" aria-label="More pages"><a href="guide.html">How to use this page</a><a href="strategy.html">The strategy</a><a href="eval.html">Prop firm test</a><a href="ledger.html">My ledger</a><a href="{ASK_URL}" target="_blank" rel="noopener">Ask a question</a></nav></section>
{tabchg}
<section class="rules"><h3>Every day</h3>
<p>Every trade closes at 4:00pm New York. The stop is 1 day ATR from the fill, and 0.75 day ATR for the month end trade. One play in each index at most, and on days 1 to 15 a noon buy beside it, at half risk or less under the daily cap. The daily cap: a day's total stop risk is at most 90% of the room above $45,000 and at most 4% of the balance. The noon buys are cut first; if the morning trades alone are over the cap, every trade of the day is cut by the same share and there is no noon buy. A play with no signal has no trade.</p></section>
<details class="fold log" id="record" open><summary>The page's own record <span>{e(rec_short)}</span></summary>
<p>{e(rec)} These are the calls this page published before their session.</p>{fchart}
<table><thead><tr><th>Date</th><th>Index</th><th>Play</th><th>Result</th></tr></thead><tbody>{rows}</tbody></table></details>
{curve}
<footer>This page reports the rules of the Wild Horse playbook from the latest price files. It places no trades. It is not investment advice.</footer>
</main>{scripts}<script>{job_button.CHECK_JS}</script><script>/*CLOCK12*/</script></body></html>
"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(clock12.html(page).replace("<script>/*CLOCK12*/</script>", "<script>" + clock12.JS + "</script>"))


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
        cfg = json.load(open(os.path.join(a.root, "config.json")))
        series = add_derived(o, a.root, cfg)
        write_pages(o, json.load(open(os.path.join(a.root, "tables", "tables.json"))), a.root, series)
        print(md_block(o))
        return 0
    if not a.data:
        ap.error("--data is needed unless --render-only is given")
    o = run(a.data, a.root, date.fromisoformat(a.date) if a.date else None)
    print(md_block(o))
    return 0


if __name__ == "__main__":
    sys.exit(main())
