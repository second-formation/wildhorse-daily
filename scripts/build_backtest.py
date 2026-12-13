"""Builds wildhorse_daily/backtest_2025_2026.json, the fixed record behind the results block of the strategy page.

It reads the history files in this repository and scores the plan as the daily page trades it: the play of the table in force that month on days 1 to 15, the noon sale on sessions from
the 16th of the month to the third Friday, and no trade after the third Friday except the month end trade on the last three sessions (the history's ME column) and the December gap day buy.
On days 1 to 15 the noon buy is added at half risk (the history's NB column), so its result counts as half of its R.
Each table is fitted on the days before its month. Dollars: each trade risks 1% of that morning's balance, a noon buy 0.5%.

    python scripts/build_backtest.py                      writes the file
    python scripts/build_backtest.py --tables-only OLD    scores the tables alone and compares with an earlier file (a check)
"""
import argparse, json, os, sys
from datetime import date

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from wildhorse_daily import engine as E, run as RUN   # noqa: E402

THROUGH = date(2026, 12, 10)
NAMES = ["US500", "NAS100", "US30"]


def plan_trades(with_sale=True):
    """[(date, index, R)] for every trade of the plan, and the sorted list of all sessions."""
    trades, sessions = [], set()
    for name in NAMES:
        h = [r for r in RUN.load_history(os.path.join(HERE, "history", f"{name}.csv")) if r["date"] <= THROUGH]
        rows = [(r["date"], r["state"], r["R"]) for r in h]
        dgap = E.december_gap_set([r["date"] for r in h])
        table, cur = None, None
        for r in h:
            d = r["date"]
            sessions.add(d)
            if (d.year, d.month) != cur:
                cur = (d.year, d.month)
                table, _ = E.fit_tables(rows, date(d.year, d.month, 1))
            if with_sale and E.sale_window(d):
                if r.get("sale") is not None:
                    trades.append((d, name, r["sale"]))
                continue
            if with_sale and r.get("me"):
                j = E.PLAYS.index(r["me"])
                if r["traded"][j] == "1":
                    trades.append((d, name, r["mx"] if r.get("mx") is not None else r["R"][j]))   # at its own stop, MONTH_END_STOP day ATR
                continue
            if with_sale and d in dgap:
                if r["traded"][0] == "1":
                    trades.append((d, name, r["R"][0]))                            # the December gap day buy: the open bought, 1 day ATR
                continue
            if with_sale and E.sits_out(d):
                continue
            play = table.get(r["state"])
            if play and r["traded"][E.PLAYS.index(play)] == "1":
                trades.append((d, name, r["R"][E.PLAYS.index(play)]))
            if with_sale and isinstance(r.get("nb"), float) and E.noon_buy_window(d):
                trades.append((d, name, E.NOON_BUY_RISK * r["nb"]))             # at half risk, in the units of the other trades
    return trades, sorted(sessions)


def run_balance(days, by_day, start=100000.0):
    """Balance after each day, and the largest fall from a peak in percent."""
    bal, peak, dd, out = start, start, 0.0, []
    for d in days:
        bal += bal * 0.01 * by_day.get(d, 0.0)
        peak = max(peak, bal)
        dd = max(dd, (peak - bal) / peak * 100)
        out.append((d, bal))
    return out, dd


def build(with_sale=True):
    trades, sessions = plan_trades(with_sale)
    by_day, count = {}, {}
    for d, _, r in trades:
        by_day[d] = by_day.get(d, 0.0) + r
        count[d] = count.get(d, 0) + 1
    first = min(by_day)
    sessions = [d for d in sessions if d >= first]
    years_all = []
    for y in range(first.year, THROUGH.year + 1):
        days = [d for d in sessions if d.year == y]
        path, dd = run_balance(days, by_day)
        years_all.append(dict(year=y, profit=round(path[-1][1] - 100000), trades=sum(count.get(d, 0) for d in days),
                              R=round(sum(by_day.get(d, 0.0) for d in days), 2), drawdown=round(dd, 1), label=str(y)))
    two = [d for d in sessions if d.year >= THROUGH.year - 1]
    path, dd = run_balance(two, by_day)
    tr2 = [r for d, _, r in trades if d.year >= THROUGH.year - 1]
    months = {}
    for d in two:
        months[(d.year, d.month)] = months.get((d.year, d.month), 0.0) + by_day.get(d, 0.0)
    quarters = {}
    for d in two:
        k = f"{d.year} Q{(d.month - 1) // 3 + 1}"
        quarters[k] = quarters.get(k, 0.0) + by_day.get(d, 0.0)
    worst = max(0.0, -min(by_day.get(d, 0.0) for d in two))
    y1, y2 = years_all[-2], years_all[-1]
    curve = [[f"{THROUGH.year - 1}-01-01", 100000.0]] + [[d.isoformat(), float(round(b))] for d, b in path]
    end = round(path[-1][1])
    curve[-1][1] = end
    what = ("Backtest of the Wild Horse plan as the daily page trades it: the noon sale (sell at 12:00) on sessions from the 16th of the month "
            "to the third Friday, the monthly table on days 1 to 15 with a buy at 12:00 at half risk beside it (left out where the table's trade is a sale still open), "
            "and no trade after the third Friday except the month end trade on the last three sessions "
            "(sell the open when stocks lead bonds by 3 points or more over the month, buy it when bonds lead) and, in December, a buy at 09:30 on the other sessions after the third Friday, on the S&P 500, the Nasdaq 100 and the Dow 30. Stop 1 day ATR, "
            "1% risk a trade and 0.5% on a noon buy, every trade closed at 16:00 New York. Results in R are in units of the 1% risk, so a noon buy counts half. Spread only: 0.4 points on the S&P 500, the price file spread on the other two. "
            "Built by scripts/build_backtest.py from the history files in this repository. The noon sale, the month end trade and the noon buy joined the plan on 2026-12-12 and the other days after the third Friday left it the same day; the December gap day buy joined on 2026-12-13, "
            "so every figure here is a backtest of the plan as it stands now. The year by year list runs the same plan on every year from 2015, "
            "each year from $100,000.") if with_sale else "The monthly table alone, for a check."
    return dict(what=what, through=THROUGH.isoformat(), first_published_session="2026-12-14", end_balance=end,
                years=[dict(label=str(y1["year"]), profit=y1["profit"], trades=y1["trades"], R=y1["R"]),
                       dict(label=f"{y2['year']} through {THROUGH.day} {THROUGH.strftime('%B')}", profit=y2["profit"], trades=y2["trades"], R=y2["R"])],
                quarters=[[k, round(v, 1)] for k, v in quarters.items()], trades=len(tr2), avg_R=round(sum(tr2) / len(tr2), 3),
                wins=round(100 * sum(1 for r in tr2 if r > 0) / len(tr2)), drawdown=round(dd, 1),
                worst_day_R=int(round(worst)) if abs(worst - round(worst)) < 0.005 else round(worst, 2),
                months_gained=sum(1 for v in months.values() if v > 0), months=len(months), noon_sale_added="2026-12-12" if with_sale else None,
                curve=curve, years_all=years_all)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tables-only", metavar="OLD", help="score the tables alone and compare with this earlier file")
    a = ap.parse_args()
    if a.tables_only:
        new, old = build(False), json.load(open(a.tables_only))
        same = True
        for k in ("end_balance", "years", "quarters", "trades", "avg_R", "wins", "drawdown", "worst_day_R", "months_gained", "months", "years_all"):
            ok = new[k] == old[k]
            same = same and ok
            print(("same     " if ok else "DIFFERENT"), k, "" if ok else f"{str(new[k])[:150]} | {str(old[k])[:150]}")
        worst = max(abs(x[1] - y[1]) for x, y in zip(new["curve"], old["curve"])) if len(new["curve"]) == len(old["curve"]) else None
        print("curve points", len(new["curve"]), len(old["curve"]), "largest difference in dollars", worst)
        print("THE TABLES ALONE REPRODUCE THE EARLIER FILE" if same and worst is not None and worst <= 2 else "NOT THE SAME")
        return
    out = build(True)
    json.dump(out, open(os.path.join(HERE, "wildhorse_daily", "backtest_2025_2026.json"), "w"), separators=(",", ":"))
    for y in out["years"]:
        print(y)
    print("end balance", out["end_balance"], "| drawdown", out["drawdown"], "| trades", out["trades"], "| average", out["avg_R"], "| wins", out["wins"],
          "| worst day", out["worst_day_R"], "| months", out["months_gained"], "of", out["months"])
    print("years:", ", ".join(f"{r['year']} {r['R']}R" for r in out["years_all"]))


if __name__ == "__main__":
    main()
