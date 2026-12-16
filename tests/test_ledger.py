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

    def page_fill(self, day, side):
        """The engine's own 09:30 price: the ask for a buy, the bid for a sell."""
        c, sp = self.ix.grid[day][E.S0930][0], self.ix.grid[day][E.S0930][3]
        return f"{c + sp if side == 'buy' else c:.6f}"

    def test_no_fill_is_not_scored(self):
        day = self.days[-1]
        r = self.row(day, "NB", "buy")
        self.assertFalse(L.score(self.ix, day, r))
        self.assertEqual(r["status"], "no fill")
        self.assertNotIn("dollars", r)
        rows = [r]
        counts = L.score_ledger(rows, {"TEST": self.ix}, day + timedelta(days=1))
        self.assertEqual(counts["no_fill"], 1)
        self.assertEqual(counts["scored"], 0)
        r["fill"] = self.page_fill(day, "buy")
        counts = L.score_ledger(rows, {"TEST": self.ix}, day + timedelta(days=1))
        self.assertEqual(counts["scored"], 1)

    def test_engine_fill_matches_the_engine(self):
        checked = 0
        for day in self.days:
            for play, side, j in (("P1", "buy", 0), ("P2", "sell", 1)):
                r = self.row(day, play, side, fill=self.page_fill(day, side))
                self.assertTrue(L.score(self.ix, day, r))
                self.assertAlmostEqual(float(r["R"]), self.ix.res[day][j], places=3)
                self.assertEqual(r["fill_source"], "typed")
                self.assertAlmostEqual(float(r["dollars"]), float(r["points"]) * 1.5 * 2, places=1)
                checked += 1
        self.assertGreater(checked, 10)

    def test_typed_fill_moves_the_result_by_the_difference(self):
        day = self.days[-1]
        base = self.row(day, "P1", "buy", fill=self.page_fill(day, "buy"))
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
                r = self.row(day, play, side, fill=self.page_fill(day, side))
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
        rows = [self.row(today, "P1", "buy", fill=self.page_fill(today, "buy")), dict(date=today.isoformat(), index="CLOSE", play="close"),
                self.row(self.days[-2], "P1", "buy", fill=self.page_fill(self.days[-2], "buy")),
                dict(self.row(today, "P1", "buy", fill=self.page_fill(today, "buy")), date=later.isoformat())]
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
        r = self.row(day, "P1", "buy", fill=self.page_fill(day, "buy"))
        r.update(status="scored", R="9.9")
        L.score_ledger([r], {"TEST": self.ix}, self.days[-1])
        self.assertEqual(r["R"], "9.9")


def scored(date_, index, play, side, R, dollars, entry="100", exit_="110", lots="2", stop="50", pv="1", src="typed"):
    return dict(date=date_, index=index, label=index, play=play, side=side, status="scored", R=str(R), dollars=str(dollars), lots=lots,
                entry=entry, exit=exit_, exit_reason="16:00 close", stop_points=stop, dollars_per_point_1lot=pv, fill_source=src, note="my own note")


class TwoViews(unittest.TestCase):
    """What is published holds percent and R only. The dollars stay in the private view."""

    def setUp(self):
        from wildhorse_daily import ledger_page as P
        from datetime import datetime
        self.P = P
        self.rows = [scored("2026-12-14", "NAS100", "P2", "sell", 0.5, 617.35), scored("2026-12-14", "US500", "P3", "buy", -1.0, -1234.56),
                     scored("2026-12-15", "US30", "P6", "buy", 2.0, 2469.12), dict(date="2026-12-15", index="CLOSE", play="close", status="step")]
        self.s = P.summarize(self.rows, 123456.78, {"NAS100": "Nasdaq 100", "US500": "S&P 500", "US30": "Dow 30"}, datetime(2026, 12, 16, 8, 0), adjustment=-333.33)

    def test_public_view_has_no_dollars(self):
        import json
        pub = self.P.public_view(self.s)

        def keys(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    yield k
                    yield from keys(v)
            elif isinstance(x, list):
                for v in x:
                    yield from keys(v)
        self.assertFalse(set(keys(pub)) & self.P.PRIVATE_KEYS)
        text = json.dumps(pub)
        for secret in ("123456", "123,456", "1234.5", "617.35", "2469", "333.33", "my own note", "125,", "125309"):
            self.assertNotIn(secret, text, secret)
        self.assertTrue(pub["public"])
        self.assertAlmostEqual(pub["total_pct"], (617.35 - 1234.56 + 2469.12 - 333.33) / 123456.78, places=5)
        self.assertAlmostEqual(pub["days"][0]["pct"], (617.35 - 1234.56) / 123456.78, places=5)
        self.assertAlmostEqual(pub["trades_list"][0]["pct"], 617.35 / 123456.78, places=5)
        self.assertEqual(pub["total_R"], 1.5)

    def test_published_page_has_no_dollars_and_the_private_view_does(self):
        import os, re, tempfile
        with tempfile.TemporaryDirectory() as d:
            self.P.write_ledger_page(self.s, os.path.join(d, "ledger.html"))          # given the full summary, it must still publish the public view
            page = open(os.path.join(d, "ledger.html")).read()
        main = page[page.index('<div id="lg-main">'):page.index('<details class="card edit"')]
        self.assertNotIn("$", main)
        for secret in ("123,456", "123456", "1,234.56", "617.35", "2,469", "333.33", "my own note", "lots"):
            self.assertNotIn(secret, main, secret)
        self.assertIn("of the starting balance", main)
        self.assertNotIn("data-start", page)
        frag = self.P.private_fragment(self.s)
        self.assertTrue(frag.startswith(self.P.VIEW_MARK))
        for shown in ("$123,456.78", "$1,234.56", "2.00 lots", "data-start='123456.78'"):
            self.assertIn(shown, frag, shown)

    def test_publish_writes_both_views(self):
        import json, os, tempfile
        from wildhorse_daily import ledger as Lg
        cfg = dict(balance=100000, risk=0.01, indexes={"NAS100": dict(label="Nasdaq 100"), "US500": dict(label="S&P 500"), "US30": dict(label="Dow 30")})
        with tempfile.TemporaryDirectory() as pub_dir, tempfile.TemporaryDirectory() as priv:
            json.dump(dict(start_balance=123456.78, adjustment=-333.33, risk_pct=1), open(os.path.join(priv, "settings.json"), "w"))
            Lg.publish(self.rows, cfg, pub_dir, settings_path=os.path.join(priv, "settings.json"), private_dir=priv, calls=[])
            public = open(os.path.join(pub_dir, "ledger.json")).read() + open(os.path.join(pub_dir, "ledger.html")).read().split('<details class="card edit"')[0]
            private = json.load(open(os.path.join(priv, "summary.json")))
            self.assertTrue(os.path.exists(os.path.join(priv, "ledger_view.html")))
        self.assertNotIn("123456", public)
        self.assertNotIn("123,456", public)
        self.assertEqual(private["start_balance"], 123456.78)
        self.assertEqual(private["balance"], round(123456.78 - 333.33 + 617.35 - 1234.56 + 2469.12, 2))

    def test_the_marks_file_changes_no_number(self):
        # checks.json holds the reader's own ticks (2026-12-16). It sits beside trades.csv and nothing that scores or sums reads it.
        import copy, json, os, tempfile
        from datetime import datetime, timezone
        from wildhorse_daily import ledger as Lg
        cfg = dict(balance=100000, risk=0.01, indexes={"NAS100": dict(label="Nasdaq 100"), "US500": dict(label="S&P 500"), "US30": dict(label="Dow 30")})
        now = datetime(2026, 12, 16, 22, 0, tzinfo=timezone.utc)
        out = []
        for marks in (False, True):
            with tempfile.TemporaryDirectory() as pub_dir, tempfile.TemporaryDirectory() as priv:
                json.dump(dict(start_balance=50000, adjustment=0, risk_pct=1), open(os.path.join(priv, "settings.json"), "w"))
                if marks:
                    day = {"done": {k: {"on": True, "t": 1797440000000} for k in ("US500", "US500:NB", "NAS100", "US30", "close", "mirror", "shot")},
                           "order": ["US500", "NAS100", "US30", "close", "mirror", "shot"], "steps": {}, "stamp": "2026-12-16T17:00:00.000Z"}
                    json.dump({"days": {"2026-12-15": day, "2026-12-16": day}}, open(os.path.join(priv, "checks.json"), "w"))
                Lg.publish(copy.deepcopy(self.rows), cfg, pub_dir, now_utc=now, settings_path=os.path.join(priv, "settings.json"), private_dir=priv, calls=[])
                out.append((open(os.path.join(priv, "summary.json")).read(), open(os.path.join(priv, "ledger_view.html")).read(),
                            open(os.path.join(pub_dir, "ledger.json")).read(), open(os.path.join(pub_dir, "ledger.html")).read()))
        self.assertEqual(out[0], out[1])


class RuleAndYou(unittest.TestCase):
    """The reader's trades against the page's calls. The parts must add up to the difference."""

    @classmethod
    def setUpClass(cls):
        bid = bars(datetime(2026, 1, 5, tzinfo=timezone.utc), 120)
        ask = {t: (o + 0.5, h + 0.5, l + 0.5, c + 0.5) for t, (o, h, l, c) in bid.items()}
        cls.ix = E.Index("TEST", bid, ask)
        cls.days = [d for d in cls.ix.dates if cls.ix.valid[d]][-8:]

    def test_entry_of_matches_the_scored_plays(self):
        seen = 0
        for day in self.days:
            for j, play in enumerate(E.PLAYS):
                ent = self.ix.entry_of(day, play)
                self.assertEqual(ent is None, self.ix.res[day][j] is None, (day, play))
                if ent is not None:
                    d, px = ent
                    slot = self.ix.stretch[day] if play == "P7" else E.S1000 if play in ("P3", "P4") else E.S0930
                    self.assertAlmostEqual(self.ix.trade(day, slot, d, self.ix.atr_prev[day]), self.ix.res[day][j], places=9)
                    seen += 1
        self.assertGreater(seen, 20)

    def test_parts_add_up(self):
        from wildhorse_daily import ledger_page as P
        d = [x.isoformat() for x in self.days]
        A = {x.isoformat(): self.ix.atr_prev[x] for x in self.days}
        calls = [dict(date=d[0], index="TEST", play="P1", stop_points=str(A[d[0]]), result=f"{self.ix.res[self.days[0]][0]:.4f}"),      # taken, same side, typed fill
                 dict(date=d[1], index="TEST", play="P1", stop_points=str(A[d[1]]), result=f"{self.ix.res[self.days[1]][0]:.4f}"),      # taken on the opposite side
                 dict(date=d[2], index="TEST", play="P2", stop_points=str(A[d[2]]), result=f"{self.ix.res[self.days[2]][1]:.4f}"),      # missed
                 dict(date=d[3], index="TEST", play="P1", stop_points=str(A[d[3]]), result="no trade"),                               # the rule had no trade, the reader traded
                 dict(date=d[4], index="TEST", play="P1", stop_points=str(A[d[4]]), result="")]                                       # not scored yet
        _, px0 = self.ix.entry_of(self.days[0], "P1")
        rows = [scored(d[0], "TEST", "P1", "buy", 0.30, 300, entry=f"{px0 - 2.0:.2f}", stop=str(A[d[0]])),                               # filled 2 points better than the rule
                scored(d[1], "TEST", "P1", "sell", -0.40, -400, stop=str(A[d[1]])),
                scored(d[3], "TEST", "P1", "buy", 0.25, 250, stop=str(A[d[3]])),
                scored(d[4], "TEST", "P1", "buy", 0.10, 100, stop=str(A[d[4]])),
                dict(date=d[0], index="CLOSE", play="close", status="step")]
        v = P.compare(rows, calls, {"TEST": self.ix}, {d[0]: 100000.0, d[1]: 100300.0, d[3]: 99900.0}, 1.0)
        self.assertTrue(v["ready"])
        self.assertEqual((v["called"], v["taken"], v["missed"], v["extra"], v["opposite"], v["typed_fills"], v["waiting"]), (3, 2, 1, 1, 1, 1, 1))
        self.assertAlmostEqual(v["diff"], v["your_R"] - v["rule_R"], places=3)
        self.assertAlmostEqual(sum(v["parts"].values()), v["diff"], places=3)
        self.assertAlmostEqual(v["parts"]["fill"], 2.0 / A[d[0]], places=3)
        self.assertAlmostEqual(v["parts"]["missed"], -self.ix.res[self.days[2]][1], places=3)
        self.assertAlmostEqual(v["parts"]["extra"], 0.25, places=4)
        self.assertEqual(v["fill_by_index"][0]["average_points"], 2.0)
        self.assertGreater(v["risk"]["yours_pct"], 0)
        html_ = P.versus_html(v, {"TEST": "Test index"})
        self.assertIn("Calls you did not take: 1.", html_)
        self.assertNotIn("$", html_)
        self.assertFalse(P.compare([], calls)["ready"])
        self.assertIn("No scored trades yet", P.versus_html(P.compare([], calls), {}))


if __name__ == "__main__":
    unittest.main()
