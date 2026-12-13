"""One-off, run on 2026-12-12 when the noon buy joined the plan. Kept here as the record of how the history was filled.

It writes the NB column of the three history files. On a session on days 1 to 15 of the month the column holds the noon buy's
result as a full unit of risk (the plan takes half of it), or "no" when the buy was not taken because the table's trade was a
sale still open at 12:00. On every other session it is empty.

The table's play of a day is the play of the table fitted on all days before that month, which is how the daily series fits it.

    python scripts/backfill_noon_buy.py --prices FOLDER --last 2026-12-10

FOLDER holds US500_M15_bid.csv, US500_M15_ask.csv and the same for NAS100 and US30. Sessions after --last are left for the daily run.
"""
import argparse, os, sys
from datetime import date

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from wildhorse_daily import engine as E, run as RUN   # noqa: E402

FIXED = {"US500": 0.4, "NAS100": None, "US30": None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prices", required=True)
    ap.add_argument("--last", required=True)
    a = ap.parse_args()
    last = date.fromisoformat(a.last)
    tally = {}
    for n, fixed in FIXED.items():
        ix = E.Index(n, E.read_bars(os.path.join(a.prices, f"{n}_M15_bid.csv")), E.read_bars(os.path.join(a.prices, f"{n}_M15_ask.csv")), fixed)
        path = os.path.join(HERE, "history", f"{n}.csv")
        h = RUN.load_history(path)
        rows, fits = [(r["date"], r["state"], r["R"]) for r in h], {}
        for r in h:
            d = r["date"]
            r["nb"] = None
            if not E.noon_buy_window(d) or d > last or d not in ix.grid:
                continue
            if (d.year, d.month) not in fits:
                fits[(d.year, d.month)] = E.fit_tables(rows, date(d.year, d.month, 1))[0]
            play = fits[(d.year, d.month)].get(r["state"])
            r["nb"] = ix.noon_buy(d, play)
            span = "2015 to 2017" if d.year <= 2017 else "2018 to 2025" if d.year <= 2025 else "2026"
            c = tally.setdefault(span, dict(taken=0, total=0.0, not_taken=0, unscored=0, states={}))
            st = ix.noon_state(d, play)
            c["states"][st] = c["states"].get(st, 0) + 1
            if isinstance(r["nb"], float):
                c["taken"] += 1
                c["total"] += r["nb"]
            elif r["nb"] == "no":
                c["not_taken"] += 1
            else:
                c["unscored"] += 1
        RUN.save_history(path, h)
    for span in ("2015 to 2017", "2018 to 2025", "2026"):
        c = tally.get(span)
        if c:
            print(f"{span}: {c['taken']} noon buys taken, {c['total']:.2f}R as full units, {E.NOON_BUY_RISK * c['total']:.2f}R at half risk; "
                  f"not taken {c['not_taken']}; not scored {c['unscored']}; states at 12:00 {dict(sorted((str(k), v) for k, v in c['states'].items()))}")


if __name__ == "__main__":
    main()
