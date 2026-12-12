"""Checks of the Wild Horse daily engine. Standard library only. Run: python -m unittest discover -s tests"""
import csv
import os
import unittest
from datetime import datetime, timedelta, timezone, date

from wildhorse_daily import engine as E

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The tables in force for December 2026, from the backtest. The history in this repository must reproduce them.
DECEMBER_2026 = {
    "US500": ["P6", "P7", "P4", "P3", "P3", "P6"],
    "NAS100": ["P2", "P4", "P1", "P4", "P3", "P3"],
    "US30": ["P7", "P1", "P4", "P7", "P3", "P6"],
}


def history(name):
    rows = []
    with open(os.path.join(ROOT, "history", f"{name}.csv"), newline="") as f:
        for r in csv.DictReader(f):
            rows.append((date.fromisoformat(r["date"]), int(r["state"]), [float(r[p]) for p in E.PLAYS]))
    return rows


def flat_bars(start, days, price=1000.0, wiggle=10.0):
    """Made-up 15 minute bars around the clock on weekdays: a gentle zigzag, so that every day has a range."""
    bid, t = {}, start
    end = start + timedelta(days=days)
    n = 0
    while t < end:
        if E.to_ny(t).weekday() < 5:
            c = price + wiggle * ((n % 8) - 4) / 4.0
            bid[t] = (c, c + 1.0, c - 1.0, c)
            n += 1
        t += timedelta(minutes=15)
    return bid


class Clock(unittest.TestCase):
    def test_new_york_offset(self):
        u = lambda *a: datetime(*a, tzinfo=timezone.utc)
        self.assertEqual(E.ny_offset_hours(u(2026, 3, 8, 6, 59)), -5)
        self.assertEqual(E.ny_offset_hours(u(2026, 3, 8, 7, 0)), -4)
        self.assertEqual(E.ny_offset_hours(u(2026, 11, 1, 5, 59)), -4)
        self.assertEqual(E.ny_offset_hours(u(2026, 11, 1, 6, 0)), -5)
        self.assertEqual(E.ny_offset_hours(u(2025, 3, 9, 7, 0)), -4)
        self.assertEqual(E.ny_offset_hours(u(2025, 11, 2, 6, 0)), -5)
        self.assertEqual(E.to_ny(u(2026, 12, 11, 14, 30)), datetime(2026, 12, 11, 9, 30))


class Trades(unittest.TestCase):
    def setUp(self):
        self.bid = flat_bars(datetime(2026, 1, 5, tzinfo=timezone.utc), 90)
        self.ask = {t: (o + 0.5, h + 0.5, l + 0.5, c + 0.5) for t, (o, h, l, c) in self.bid.items()}
        self.ix = E.Index("TEST", self.bid, self.ask)
        self.day = [d for d in self.ix.dates if self.ix.valid[d]][-1]
        self.A = self.ix.atr_prev[self.day]

    def test_buy_held_to_the_close(self):
        g = self.ix.grid[self.day]
        want = (g[32][0] - (g[6][0] + 0.5)) / self.A
        self.assertAlmostEqual(self.ix.trade(self.day, 6, 1, self.A), want, places=12)
        self.assertAlmostEqual(self.ix.res[self.day][0], want, places=12)

    def test_sell_pays_the_spread_at_the_exit(self):
        g = self.ix.grid[self.day]
        want = -((g[32][0] + 0.5) - g[6][0]) / self.A
        self.assertAlmostEqual(self.ix.trade(self.day, 6, -1, self.A), want, places=12)

    def test_stop_loses_one_r(self):
        g = self.ix.grid[self.day]
        self.assertAlmostEqual(self.ix.trade(self.day, 6, 1, 0.25), -1.0, places=9)      # a stop a quarter point away is hit on the next bar
        self.assertAlmostEqual(self.ix.trade(self.day, 6, -1, 0.25), -1.0, places=9)

    def test_fixed_spread(self):
        ix = E.Index("TEST", self.bid, self.ask, fixed_spread=0.4)
        g = ix.grid[self.day]
        self.assertEqual(g[6][3], 0.4)

    def test_state_from_the_day_before(self):
        ix = self.ix
        d = self.day
        saved = list(ix.res[d])
        for fade, follow, want in ((-0.5, -1.0, 0), (-0.5, 0.3, 1), (None, -0.2, 2), (None, 0.4, 3), (0.7, -1.0, 4), (0.7, 0.2, 5)):
            ix.res[d][6], ix.res[d][2] = fade, follow
            self.assertEqual(ix.state_after(d), want)
        ix.res[d] = saved


class Tables(unittest.TestCase):
    def test_history_reproduces_the_december_2026_tables(self):
        for name, want in DECEMBER_2026.items():
            table, _ = E.fit_tables(history(name), date(2026, 12, 1))
            self.assertEqual([table[s] for s in range(6)], want, name)

    def test_a_state_with_no_gain_has_no_trade(self):
        rows = [(date(2020, 1, 1) + timedelta(days=i), 0, [-0.1] * 7) for i in range(20)]
        table, _ = E.fit_tables(rows, date(2021, 1, 1))
        self.assertIsNone(table[0])
        self.assertIsNone(table[1])                      # fewer than 15 days in the state

class StrategyPage(unittest.TestCase):
    def test_page_builds_from_the_saved_files(self):
        import json, os, tempfile
        from wildhorse_daily import strategy_page
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        o = json.load(open(os.path.join(root, "today.json")))
        tabs = json.load(open(os.path.join(root, "tables", "tables.json")))
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "strategy.html")
            strategy_page.write_strategy(o, tabs, out)
            page = open(out).read()
        self.assertNotIn("@@", page)
        self.assertIn("$37,629 gain", page)
        self.assertIn("not investment advice", page)
        bt = json.load(open(strategy_page.BACKTEST))
        self.assertEqual(bt["curve"][0][1], 100000)
        self.assertEqual(bt["curve"][-1][1], bt["end_balance"])
        self.assertEqual([y["year"] for y in bt["years_all"]], list(range(2015, 2027)))
        self.assertIn("$29,600 loss", page)

class DailyPage(unittest.TestCase):
    def test_curve_and_tickets(self):
        import json, os, tempfile
        from wildhorse_daily import run as R
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        o = json.load(open(os.path.join(root, "today.json")))
        cv = R.recent_curve(root, ["US500", "NAS100", "US30"])
        self.assertEqual(cv["sessions"], 250)
        self.assertEqual(cv["points"][0][1], 100000)
        self.assertEqual(cv["points"][-1][1], cv["end"])
        o["curve"] = cv
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            page = open(out).read()
        self.assertEqual(page.count("class='ticket'"), sum(1 for c in o["calls"] if c.get("play") and c.get("stop_points")))
        self.assertIn("This chart is a backtest", page)
        self.assertIn('href="guide.html"', page)
        self.assertIn('href="strategy.html"', page)
        from wildhorse_daily import guide_page
        with tempfile.TemporaryDirectory() as d2:
            g = os.path.join(d2, "docs", "guide.html")
            guide_page.write_guide(g)
            self.assertIn("how to use the daily page", open(g).read())



if __name__ == "__main__":
    unittest.main()
