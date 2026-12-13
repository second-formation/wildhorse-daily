"""One-off, run on 2026-12-12 when the month end trade joined the plan. Kept here as the record of how the history was filled.

It writes history/DGS10.csv (the 10 year Treasury yield by day) and the ME column of the three history files: the month end
trade's play on each session where it traded, "P2" (sell the open) or "P1" (buy the open), and nothing on every other session.

The last three sessions of a month: for the years the exchange calendar in the app covers (2026 on), by the calendar; for earlier
years, the last three sessions the three history files share in that month, which is how the research scored them.

    python scripts/backfill_month_end.py --sp-bid US500_M15_bid.csv --sp-ask US500_M15_ask.csv --yields DGS10.csv

--yields is the DGS10 file of the Federal Reserve Bank of St. Louis (columns observation_date, DGS10).
"""
import argparse, csv, os, sys
from datetime import date

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from wildhorse_daily import engine as E, run as RUN, market_calendar as cal   # noqa: E402

NAMES = ["US500", "NAS100", "US30"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sp-bid", required=True)
    ap.add_argument("--sp-ask", required=True)
    ap.add_argument("--yields", required=True)
    a = ap.parse_args()
    ys = []
    for r in csv.DictReader(open(a.yields, newline="")):
        try:
            d, v = date.fromisoformat(r["observation_date"]), float(r["DGS10"])
        except (KeyError, ValueError):
            continue
        if d >= date(2014, 12, 1):
            ys.append((d, v))
    ys.sort()
    with open(os.path.join(HERE, "history", "DGS10.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "yield"])
        for d, v in ys:
            w.writerow([d.isoformat(), f"{v:g}"])
    hist = {n: RUN.load_history(os.path.join(HERE, "history", f"{n}.csv")) for n in NAMES}
    shared = sorted(set.intersection(*(set(r["date"] for r in h) for h in hist.values())))
    ix = E.Index("US500", E.read_bars(a.sp_bid), E.read_bars(a.sp_ask), 0.4)
    sp = [(r["date"], ix.grid[r["date"]][E.S1600][0]) for r in hist["US500"] if E.S1600 in ix.grid.get(r["date"], {})]
    by_month = {}
    for d in shared:
        by_month.setdefault((d.year, d.month), []).append(d)
    plays = {}
    for d in shared:
        in_window = E.month_end_window(d) if cal.covered(d) else d in by_month[(d.year, d.month)][-3:]
        if not in_window:
            continue
        m = RUN.month_end_reading(d, sp, ys)
        if m["missing"] is None and m["play"]:
            plays[d] = m["play"]
    for n in NAMES:
        for r in hist[n]:
            r["me"] = plays.get(r["date"], "")
        RUN.save_history(os.path.join(HERE, "history", f"{n}.csv"), hist[n])
    for label, lo, hi in (("2015 to 2017", date(2015, 1, 1), date(2017, 12, 31)), ("2018 to 2025", date(2018, 1, 1), date(2025, 12, 31)), ("2026", date(2026, 1, 1), date(2026, 12, 31))):
        tot, k = 0.0, 0
        for n in NAMES:
            for r in hist[n]:
                if r["me"] and lo <= r["date"] <= hi and r["traded"][E.PLAYS.index(r["me"])] == "1":
                    tot += r["R"][E.PLAYS.index(r["me"])]
                    k += 1
        print(f"{label}: {k} month end trades, {tot:.2f}R, on {len([d for d in plays if lo <= d <= hi])} sessions")
    print("yield rows written:", len(ys), ys[0][0], "to", ys[-1][0])


if __name__ == "__main__":
    main()
