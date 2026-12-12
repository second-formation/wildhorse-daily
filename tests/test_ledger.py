"""Checks of the ledger scorer. Run: python -m unittest discover -s tests"""
import unittest
from datetime import datetime, timedelta, timezone

from wildhorse_daily import engine as E
from wildhorse_daily import ledger as L


def bars(start, days):
    """Made-up 15 minute bars with a slow drift and a wiggle, so trades both stop out and run to the close."""
    bid, t, n = {}, start, 0
    while t < start + timedelta(days=days):
        if E.to_ny(t).weekday() < 5:
            c = 1000.0 + 40.0 * ((n // 37) % 5 - 2) + 12.0 * ((n % 9) - 4) / 4.0
            bid[t] = (c, c + 3.0, c - 3.0, c)
            n += 1
        t += timedelta(minutes=15)
    return bid


class LedgerScoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bid = bars(datetime(2026, 1, 5, tzinfo=timezone.utc), 120)
        ask = {t: (o + 0.5, h + 0.5, l + 0.5, c + 0.5) for t, (o, h, l, c) in bid.items()}
        cls.ix = E.Index("TEST", bid, ask)
        cls.days = [d for d in cls.ix.dates if cls.ix.valid[d]][-20:]

    def row(self, day, play, side, fill="", lots="2", pv="1.5"):
        return dict(date=day.isoformat(), index="TEST", play=play, side=side, lots=lots, fill=fill,
                    stop_points=f"{self.ix.atr_prev[day]}", dollars_per_point_1lot=pv, ticked_ny="")

    def test_model_fill_matches_the_engine(self):
        checked = 0
        for day in self.days:
            for play, side, j in (("P1", "buy", 0), ("P2", "sell", 1)):
                r = self.row(day, play, side)
                self.assertTrue(L.score(self.ix, day, r))
                self.assertAlmostEqual(float(r["R"]), self.ix.res[day][j], places=3)
                self.assertEqual(r["fill_source"], "model")
                self.assertAlmostEqual(float(r["dollars"]), float(r["points"]) * 1.5 * 2, places=1)
                checked += 1
        self.assertGreater(checked, 10)

    def test_typed_fill_moves_the_result_by_the_difference(self):
        day = self.days[-1]
        base = self.row(day, "P1", "buy")
        L.score(self.ix, day, base)
        if base["exit_reason"] != "16:00 close":
            self.skipTest("the made-up day stopped out")
        typed = self.row(day, "P1", "buy", fill=f"{float(base['entry']) - 2.0:.2f}")
        L.score(self.ix, day, typed)
        self.assertEqual(typed["fill_source"], "typed")
        self.assertAlmostEqual(float(typed["points"]), float(base["points"]) + 2.0, places=2)

    def test_stop_exit_loses_one_stop(self):
        for side, play in (("buy", "P1"), ("sell", "P2")):
            stopped = 0
            for day in self.days:
                r = self.row(day, play, side)
                r["stop_points"] = "2.0"
                L.score(self.ix, day, r)
                if r["exit_reason"] == "stop":
                    stopped += 1
                    self.assertAlmostEqual(float(r["R"]), -1.0, places=4)
                    self.assertAlmostEqual(float(r["dollars"]), -2.0 * 1.5 * 2, places=2)
            self.assertGreater(stopped, 0, side)

    def test_waiting_and_close_rows(self):
        today = self.days[-1]
        later = today + timedelta(days=1)
        rows = [self.row(today, "P1", "buy"), dict(date=today.isoformat(), index="CLOSE", play="close"),
                self.row(self.days[-2], "P1", "buy"), dict(self.row(today, "P1", "buy"), date=later.isoformat())]
        counts = L.score_ledger(rows, {"TEST": self.ix}, today)
        self.assertEqual(counts["scored"], 2)          # yesterday, and today because its 16:00 close is in the prices
        self.assertEqual(counts["waiting"], 1)
        by = {(r["date"], r["index"]): r for r in rows}
        self.assertEqual(by[(today.isoformat(), "CLOSE")]["status"], "step")
        self.assertEqual(by[(later.isoformat(), "TEST")].get("status", ""), "")

    def test_summary_tracks_the_balance_and_the_rules(self):
        from wildhorse_daily import ledger_page as P
        from datetime import datetime
        rows = [dict(date="2026-12-14", index="NAS100", label="Nasdaq 100", play="P2", side="sell", status="scored", dollars="500", R="0.5", lots="1", entry="100", exit="90", exit_reason="16:00 close"),
                dict(date="2026-12-14", index="US500", label="S&P 500", play="P3", side="buy", status="scored", dollars="-1000", R="-1", lots="1", entry="100", exit="90", exit_reason="stop"),
                dict(date="2026-12-15", index="US30", label="Dow 30", play="P6", side="buy", status="scored", dollars="2000", R="2", lots="1", entry="100", exit="120", exit_reason="16:00 close"),
                dict(date="2026-12-16", index="US30", label="Dow 30", play="P6", side="buy", status="", lots="1"),
                dict(date="2026-12-16", index="CLOSE", play="close", status="step")]
        s = P.summarize(rows, 100000.0, {}, datetime(2026, 12, 16, 8, 0))
        self.assertEqual(s["trades"], 3)
        self.assertEqual(s["balance"], 101500.0)
        self.assertEqual(s["total_dollars"], 1500.0)
        self.assertAlmostEqual(s["target"]["reached_pct"], 0.15)
        self.assertEqual(s["overall"]["room"], 11500.0)
        self.assertAlmostEqual(s["daily"]["worst_day_pct"], 0.005)
        self.assertEqual(s["max_drawdown"], 500.0)
        self.assertEqual(s["streak"], dict(days=1, kind="green"))
        self.assertEqual(len(s["pending"]), 1)
        self.assertEqual([d["balance"] for d in s["days"]], [99500.0, 101500.0])

    def test_results_before_the_ledger(self):
        from wildhorse_daily import ledger_page as P
        from datetime import datetime
        rows = [dict(date="2026-12-14", index="NAS100", play="P2", side="sell", status="scored", dollars="500", R="0.5", lots="1", entry="1", exit="1")]
        s = P.summarize(rows, 50000.0, {}, datetime(2026, 12, 15, 8, 0), adjustment=-3176.20)
        self.assertEqual(s["start_balance"], 50000.0)
        self.assertEqual(s["balance"], 47323.80)
        self.assertEqual(s["total_dollars"], -2676.20)
        self.assertEqual(s["trades_dollars"], 500.0)
        self.assertEqual(s["target"]["dollars"], 5000.0)
        self.assertEqual(s["overall"]["floor"], 45000.0)
        self.assertAlmostEqual(s["overall"]["room"], 2323.80, places=2)
        self.assertEqual(s["days"][0]["balance"], 47323.80)

    def test_scored_rows_are_left_alone(self):
        day = self.days[-3]
        r = self.row(day, "P1", "buy")
        r.update(status="scored", R="9.9")
        L.score_ledger([r], {"TEST": self.ix}, self.days[-1])
        self.assertEqual(r["R"], "9.9")


if __name__ == "__main__":
    unittest.main()
