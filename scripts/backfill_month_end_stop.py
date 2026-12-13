"""One-off, run on 2026-12-13 when the month end trade's stop became 0.75 day ATR. Kept here as the record of how the MX column was filled.

It writes the MX column of the three history files: the month end trade's result at its own stop (engine.MONTH_END_STOP day ATR) on
every session whose ME column holds a play. Every other column is left as it is.

    python scripts/backfill_month_end_stop.py --prices DIR       (DIR holds US500_M15_bid.csv, US500_M15_ask.csv and the same for NAS100 and US30)
"""
import argparse, os, sys
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from wildhorse_daily import engine as E, run as RUN   # noqa: E402


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--prices", required=True); a = ap.parse_args()
    cfg = RUN.load_config(HERE) if hasattr(RUN, "load_config") else None
    spreads = {"US500": 0.4, "NAS100": None, "US30": None}
    for n, sp in spreads.items():
        ix = E.Index(n, E.read_bars(os.path.join(a.prices, f"{n}_M15_bid.csv")), E.read_bars(os.path.join(a.prices, f"{n}_M15_ask.csv")), sp)
        path = os.path.join(HERE, "history", f"{n}.csv"); h = RUN.load_history(path); k = 0
        for r in h:
            r["mx"] = ix.month_end_trade(r["date"], r["me"]) if r["me"] else None
            k += r["mx"] is not None
        RUN.save_history(path, h)
        print(n, "month end sessions scored at", E.MONTH_END_STOP, "ATR:", k)


if __name__ == "__main__":
    main()
