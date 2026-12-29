"""Checks of the Wild Horse daily engine. Standard library only. Run: python -m unittest discover -s tests"""
import csv
import json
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
        self.assertIn("$73,982 gain", page)                # 2025, with the month end trade at 0.75 ATR and the December gap day buy
        self.assertIn("In December, buy the open after the third Friday.", page)
        self.assertIn("Sell at noon", page)
        self.assertIn("From the 16th to the third Friday, sell at noon.", page)
        self.assertIn("After the third Friday, no trade.", page)
        self.assertIn("not investment advice", page)
        bt = json.load(open(strategy_page.BACKTEST))
        self.assertEqual(bt["curve"][0][1], 100000)
        self.assertEqual(bt["curve"][-1][1], bt["end_balance"])
        self.assertEqual([y["year"] for y in bt["years_all"]], list(range(2015, 2027)))
        self.assertIn("$14,959 loss", page)
        self.assertIn("On days 1 to 15, add the noon buy at half risk.", page)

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
        # one ticket for each play, and on days 1 to 15 one more for each index's noon buy
        self.assertEqual(page.count("class='ticket'"), sum(1 for c in o["calls"] if c.get("play") and c.get("stop_points")) + sum(1 for c in o["calls"] if c.get("noon_buy")))
        self.assertIn("This chart is a backtest", page)
        self.assertIn('href="guide.html"', page)
        self.assertIn('href="eval.html"', page)
        self.assertIn('Ask a question', page)

    def test_mood_on_the_page(self):
        import json, os, tempfile
        from wildhorse_daily import run as R, mood as M
        self.assertEqual([M.level(x) for x in (-3, -1.5, -1, -0.25, 0, 1.0, 2, 2.5, 9)], [0, 1, 1, 2, 2, 3, 3, 4, 4])
        self.assertEqual(len({M.svg(k) for k in range(5)}), 5)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        # a fixed day with three trades (the plays for 2026-12-28), so the steps list is on the page whatever day was built last
        o = json.load(open(os.path.join(root, "tests", "wildhorse_sample_trade_day.json")))
        cfg = json.load(open(os.path.join(root, "config.json")))
        series = R.add_derived(o, root, cfg)
        self.assertAlmostEqual(o["curve"]["last5_R"], sum(r for _, r, _ in series[-5:]), places=3)
        self.assertEqual(o["mood"]["level"], M.level(o["curve"]["last5_R"]))
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            page = open(out).read()
        self.assertIn("Mood: " + o["mood"]["name"], page)
        self.assertNotIn("It is not a forecast", page)                 # the note is in the guide, not on the daily page
        # the review of 2026-12-13: the steps come first, the checks are on the page
        self.assertLess(page.index("Today in order"), page.index("Mood: "))
        self.assertIn("Check the balance:", page)
        self.assertIn("Change risk and contract sizes", page)
        self.assertIn("Is your ' + t.dataset.label + ' sale still open?", page)
        self.assertIn("is far from the ' + t.dataset.label", page)
        self.assertIn("No trade: the daily cap leaves no room.", page)
        self.assertIn("wildhorse-tickets-", page)
        self.assertIn("Save to your ledger: balance", page)
        self.assertNotIn("acctTimer = setTimeout(saveAccount", page)


class Calendar(unittest.TestCase):
    def test_kinds(self):
        from wildhorse_daily import market_calendar as C
        self.assertEqual(C.kind(date(2026, 12, 12)), "weekend")
        self.assertEqual(C.kind(date(2026, 12, 14)), "full")
        self.assertEqual(C.kind(date(2026, 12, 24)), "short")
        self.assertEqual(C.kind(date(2026, 12, 25)), "holiday")
        self.assertEqual(C.name(date(2026, 12, 25)), "Christmas Day")
        self.assertEqual(C.kind(date(2027, 1, 1)), "holiday")
        self.assertEqual(C.kind(date(2028, 1, 3)), "full")              # no New Year holiday is observed in 2028
        self.assertEqual(C.next_full(date(2026, 12, 23)), date(2026, 12, 28))
        self.assertEqual(C.last_full_on_or_before(date(2026, 12, 27)), date(2026, 12, 23))
        for iso in list(C.HOLIDAYS) + list(C.SHORT):
            self.assertLess(date.fromisoformat(iso).weekday(), 5, iso)   # every closure in the list is a weekday
        page = C.for_page(date(2026, 12, 14))
        self.assertIn("2026-12-25", page["holidays"])
        self.assertIn("2026-11-27", page["short"])
        self.assertNotIn("2026-09-07", page["holidays"])

    def test_the_session_the_plays_are_for(self):
        from wildhorse_daily import run as R
        ny = lambda y, m, d, hh, mm: datetime(y, m, d, hh, mm, tzinfo=timezone.utc) + timedelta(hours=5)      # winter time
        self.assertEqual(R.target_day(ny(2026, 12, 14, 6, 17)), date(2026, 12, 14))      # a full session, before the close
        self.assertEqual(R.target_day(ny(2026, 12, 14, 16, 37)), date(2026, 12, 15))     # after the close
        self.assertEqual(R.target_day(ny(2026, 12, 12, 10, 0)), date(2026, 12, 14))      # a Saturday
        self.assertEqual(R.target_day(ny(2026, 12, 23, 16, 37)), date(2026, 12, 28))     # the next two days are a short session and a holiday
        self.assertEqual(R.target_day(ny(2026, 12, 24, 6, 17)), date(2026, 12, 28))      # short session: no trade today
        self.assertEqual(R.target_day(ny(2026, 12, 25, 6, 17)), date(2026, 12, 28))      # holiday
        self.assertEqual(R.target_day(ny(2026, 12, 31, 16, 37)), date(2027, 1, 4))       # New Year's Day is a Friday
        self.assertEqual(R.target_day(ny(2026, 11, 27, 6, 17)), date(2026, 11, 30))      # the day after Thanksgiving is short


class PageParts(unittest.TestCase):
    def test_table_changes_and_forward_record(self):
        import json, tempfile, shutil
        from wildhorse_daily import run as R
        cfg = json.load(open(os.path.join(ROOT, "config.json")))
        tc = R.table_changes(ROOT, cfg, date(2026, 12, 14))
        self.assertEqual((tc["month"], tc["previous_month"]), ("December 2026", "November"))
        now_t = {name: E.fit_tables(history(name), date(2026, 12, 1))[0] for name in cfg["indexes"]}
        was_t = {name: E.fit_tables(history(name), date(2026, 11, 1))[0] for name in cfg["indexes"]}
        want = sum(1 for name in cfg["indexes"] for st in range(6) if now_t[name].get(st) != was_t[name].get(st))
        self.assertEqual(len(tc["changes"]), want)
        for x in tc["changes"]:
            self.assertEqual(x["now"], E.PLAY_NAME.get(now_t[x["index"]].get(x["state"]), "No trade"))
        self.assertEqual(R.table_changes(ROOT, cfg, date(2027, 1, 4))["previous_month"], "December")
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "log"))
            with open(os.path.join(d, "log", "calls.csv"), "w") as f:
                f.write("date,index,state,play,stop_points,result\n2026-12-11,US500,0,P6,1,0.5\n2026-12-11,US30,1,P1,1,-0.2\n2026-12-14,US500,4,P3,1,no trade\n"
                        "2026-12-14,NAS100,0,P2,1,1.0\n2026-12-15,US500,4,P3,1,\n")
            fw = R.forward_record(d)
        self.assertEqual((fw["calls"], fw["wins"], fw["total_R"], fw["first"], fw["last"]), (3, 2, 1.3, "2026-12-11", "2026-12-14"))
        self.assertEqual(fw["points"], [["2026-12-10", 0.0], ["2026-12-11", 0.3], ["2026-12-14", 1.3]])

    def test_day_lock_is_on_the_page(self):
        import json, tempfile
        from wildhorse_daily import run as R
        o = json.load(open(os.path.join(ROOT, "today.json")))
        cfg = json.load(open(os.path.join(ROOT, "config.json")))
        R.add_derived(o, ROOT, cfg)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            R.write_build_stamp(o, os.path.join(d, "docs", "build.json"))
            page = open(out).read()
            stamp = json.load(open(os.path.join(d, "docs", "build.json")))
        self.assertEqual(stamp, dict(date=o["date"], stamp=o["generated_utc"]))
        for piece in ("id='daybar'", "Remove this trade from the ledger?", "Mark this step done?", "Preview for ", "has not been built", "id='backtest'", 'id="record" open', "build.json"):
            self.assertIn(piece, page, piece)
        self.assertNotIn("<details class='fold curve' id='backtest' open", page)


class Evaluation(unittest.TestCase):
    def test_one_evaluation(self):
        from datetime import date, timedelta
        from wildhorse_daily import eval_page as EV
        day = lambda k: date(2020, 1, 1) + timedelta(days=k)
        up = [(day(k), 2.0, 3, 0.0, 0) for k in range(10)]                     # 2% a day at 1% risk: past 10% on the fifth day
        self.assertEqual(EV.run_one(up, 0, 0.01, cap=False)[:3], ("passed", 5, ""))
        self.assertEqual(EV.run_one(up, 0, 0.01)[:3], ("passed", 5, ""))      # 3% at stake is inside the cap of 4%
        down = [(day(k), -3.0, 3, 0.0, 0) for k in range(10)]                  # three stops a day
        self.assertEqual(EV.run_one(down, 0, 0.01, cap=False)[:3], ("failed", 4, "overall"))
        self.assertEqual(EV.run_one(down, 0, 0.02, cap=False)[:3], ("failed", 1, "daily"))   # 6% in one day is past the 5% daily limit
        o = EV.run_one(down, 0, 0.01)                                          # with the cap the stops shrink with the room: never the floor
        self.assertEqual((o[0], o[2]), ("failed", "room"))
        flat = [(day(k), 0.0, 3, 0.0, 3) for k in range(10)]                   # three trades and three noon buys
        self.assertEqual(EV.run_one(flat, 0, 0.01, cap=False)[:3], ("open", 10, ""))
        self.assertEqual(EV.run_one(flat, 0, 0.02, worst=True, cap=False)[:3], ("failed", 1, "daily"))   # 9% could show at once
        self.assertEqual(EV.run_one(flat, 0, 0.02, worst=True)[:3], ("open", 10, ""))                   # the cap holds it to 4%
        near = [(day(0), -2.9, 3, 0.0, 0), (day(1), -2.9, 3, 0.0, 0), (day(2), -2.9, 3, 0.0, 0), (day(3), 0.0, 3, 0.0, 0)]
        self.assertEqual(EV.run_one(near, 0, 0.01, cap=False)[:3], ("open", 4, ""))
        self.assertEqual(EV.run_one(near, 0, 0.01, worst=True, cap=False)[:3], ("failed", 4, "overall"))  # three stops from 91.6% cross 90%
        # the user's evaluation: $46,823.80 on a $50,000 account
        o = EV.run_one(up, 0, 0.01, start=46823.80, size=50000.0)
        self.assertEqual(o[0], "passed")

    def test_page_builds_from_the_history(self):
        import os, tempfile, re
        from wildhorse_daily import run as R, eval_page as EV
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        parts = R.daily_parts(root, ["US500", "NAS100", "US30"])
        series = R.daily_series(root, ["US500", "NAS100", "US30"], units=True)
        self.assertEqual([p[0] for p in parts], [x[0] for x in series])
        for p, x in zip(parts, series):
            self.assertAlmostEqual(p[1] + 0.5 * p[3], x[1], places=9)
            self.assertAlmostEqual(p[2] + 0.5 * p[4], x[2], places=9)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "eval.html")
            r = EV.write_eval(parts, out, "https://example.com/ask", balance=46823.80, floor=45000.0)
            page = open(out).read()
        a = r["at_1"]
        self.assertEqual(a["passed"] + a["failed"] + a["open"], len(parts))
        self.assertEqual(sum(b["starts"] for b in r["by_year"].values()), len(parts))
        self.assertEqual(a["failed_daily"], 0)                           # the cap keeps a day's stops inside the daily limit
        self.assertEqual(r["at_1_worst"]["failed_overall"], 0)          # and above the floor
        m = r["mine"]
        self.assertEqual(m["plan"], m["plan_worst"])                      # with the cap the close and the worst moment of the day agree
        self.assertEqual(r["at_1"], r["at_1_worst"])
        self.assertEqual(m["plan"]["failed_overall"] + m["plan"]["failed_daily"], 0)
        self.assertNotIn("Without the cap", page)
        self.assertNotIn("By the risk on each trade", page)
        self.assertIn("Your evaluation from today's balance", page)
        self.assertIn("function one(i0, start, size)", page)
        self.assertNotIn("@@", page)
        self.assertIn("It is a backtest", page)
        self.assertIn("It lost in 1 of its 12 years.", page)
        self.assertIn('href="strategy.html"', page)
        from wildhorse_daily import guide_page
        with tempfile.TemporaryDirectory() as d2:
            g = os.path.join(d2, "docs", "guide.html")
            guide_page.write_guide(g)
            self.assertIn("how to use the daily page", open(g).read())



class NoonSale(unittest.TestCase):
    """The noon sale: sell at 12:00 on sessions from the 16th of the month to the third Friday, in place of the table's play."""

    def test_the_window(self):
        self.assertEqual(E.third_friday(2026, 12), date(2026, 12, 18))
        self.assertEqual(E.third_friday(2027, 1), date(2027, 1, 15))
        self.assertEqual([d for d in range(1, 32) if E.sale_window(date(2026, 12, d))], [16, 17, 18])
        self.assertEqual([d for d in range(1, 32) if E.sale_window(date(2027, 1, d))], [])
        self.assertEqual([d for d in range(1, 32) if E.sale_window(date(2027, 5, d))], [16, 17, 18, 19, 20, 21])
        self.assertEqual(E.PLAY_NAME[E.SALE], "Sell at noon")
        self.assertNotIn(E.SALE, E.PLAYS)

    def test_the_sale_is_a_sell_at_the_noon_close(self):
        bid = flat_bars(datetime(2024, 1, 1, tzinfo=timezone.utc), 420)
        ix = E.Index("X", bid, {t: (o + 0.5, h + 0.5, l + 0.5, c + 0.5) for t, (o, h, l, c) in bid.items()})
        day = [d for d in ix.dates if ix.valid.get(d)][-1]
        self.assertEqual(E.S1200, 16)
        self.assertEqual(ix.sale(day), ix.trade(day, E.S1200, -1, ix.atr_prev[day]))
        self.assertIsNotNone(ix.sale(day))

    def test_the_history_holds_the_sale_and_the_series_uses_it_on_window_days(self):
        import os
        from wildhorse_daily import run as R
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        names = ["US500", "NAS100", "US30"]
        hist = {n: {r["date"]: r for r in R.load_history(os.path.join(root, "history", f"{n}.csv"))} for n in names}
        series = {d: (v, k) for d, v, k in R.daily_series(root, names)}
        for d in (date(2026, 11, 17), date(2026, 6, 16), date(2025, 12, 19)):
            self.assertTrue(E.sale_window(d))
            want = sum(hist[n][d]["sale"] for n in names)
            self.assertAlmostEqual(series[d][0], want, places=9)
            self.assertEqual(series[d][1], 3)
        total = sum(v for d, (v, k) in series.items() if date(2018, 1, 1) <= d <= date(2025, 12, 31) and E.sale_window(d))
        self.assertAlmostEqual(total, 48.15, places=2)

    def test_the_call_on_a_window_day(self):
        from wildhorse_daily import run as R
        self.assertEqual(R.instruction(E.SALE, 7000.0), "At 12:00, sell.")
        self.assertEqual(R.WHEN[E.SALE], "12:00")
        calls = [dict(play="P3"), dict(play=E.SALE), dict(play="P1")]
        self.assertEqual([c["play"] for c in R.in_order(calls)], ["P1", "P3", E.SALE])

    def test_the_ticket_on_a_window_day(self):
        import json, os, tempfile
        from wildhorse_daily import run as R
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        o = json.load(open(os.path.join(root, "today.json")))
        for c in o["calls"]:
            c.update(play=E.SALE, play_name=E.PLAY_NAME[E.SALE], instruction=R.instruction(E.SALE, None), table_play_name="Buy the open")
            c.pop("december_gap", None)
            c.pop("month_end", None)
        o["curve"] = R.recent_curve(root, ["US500", "NAS100", "US30"])
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            page = open(out).read()
        self.assertEqual(page.count("data-play='AS'"), 3)
        self.assertEqual(page.count("data-side='sell' data-time='12:00'"), 3)
        self.assertIn("At 12:00pm, sell.", page)
        self.assertIn("the plan sells all three indexes at noon", page)
        self.assertIn("Enter at 12:00pm New York", page)

    def test_no_trade_after_the_third_friday(self):
        import json, os, tempfile
        from wildhorse_daily import run as R
        self.assertEqual([d for d in range(1, 32) if E.sits_out(date(2026, 12, d))], list(range(19, 32)))
        self.assertFalse(E.sits_out(date(2026, 12, 18)))
        self.assertFalse(any(E.sits_out(date(2027, 1, d)) for d in range(1, 16)))
        self.assertIn("after the third Friday", R.instruction("OUT", None))
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        series = {d: (v, k) for d, v, k in R.daily_series(root, ["US500", "NAS100", "US30"])}
        h500 = R.load_history(os.path.join(root, "history", "US500.csv"))
        month_end_days = {r["date"] for r in h500 if r["me"]} | E.december_gap_set([r["date"] for r in h500])
        self.assertTrue(all(k == 0 and v == 0.0 for d, (v, k) in series.items() if E.sits_out(d) and d not in month_end_days))
        total = sum(v for d, (v, k) in series.items() if date(2018, 1, 1) <= d <= date(2025, 12, 31) and d not in month_end_days)
        self.assertAlmostEqual(total, 212.12, places=1)          # 170.14 from the tables and the noon sale, 41.97 from the noon buy at half risk
        o = json.load(open(os.path.join(root, "today.json")))
        for c in o["calls"]:
            c.update(play=None, play_name="No trade", instruction=R.instruction("OUT", None), table_play_name="Buy the open", sits_out=True)
            c.pop("noon_buy", None)
            c.pop("december_gap", None)
            c.pop("month_end", None)
        o["curve"] = R.recent_curve(root, ["US500", "NAS100", "US30"])
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            page = open(out).read()
        self.assertEqual(page.count("class='ticket'"), 0)
        self.assertEqual(page.count("After the third Friday of the month the plan has no trade."), 3)

    def test_the_ledger_scores_a_sale_at_noon(self):
        from wildhorse_daily import ledger as L
        self.assertEqual(L.SLOT[E.SALE], E.S1200)


class MonthEnd(unittest.TestCase):
    """The month end trade: on the last three full sessions of the month, with stocks and bonds 3 points or more apart over the
    month so far, sell the open when stocks have led and buy it when bonds have led."""

    def test_the_window_is_the_last_three_full_sessions(self):
        self.assertEqual([d for d in range(1, 32) if E.month_end_window(date(2026, 12, d))], [29, 30, 31])     # the 24th is short, the 25th a holiday
        self.assertEqual([d for d in range(1, 31) if E.month_end_window(date(2026, 11, d))], [24, 25, 30])     # Thanksgiving and the short day after it
        self.assertEqual([d for d in range(1, 32) if E.month_end_window(date(2027, 5, d))], [26, 27, 28])      # the 31st is Memorial Day
        self.assertTrue(all(E.sits_out(date(2027, 5, d)) for d in (26, 27, 28)))
        from wildhorse_daily import market_calendar as cal
        self.assertEqual(cal.full_left_in_month(date(2026, 12, 29)), 2)
        self.assertEqual(cal.full_left_in_month(date(2026, 12, 31)), 0)
        self.assertEqual(cal.full_left_in_month(date(2026, 12, 23)), 4)                           # the 28th to the 31st

    def test_the_gap_and_the_play(self):
        self.assertAlmostEqual(E.month_end_gap(102.0, 100.0, 4.0, 4.0), 2.0, places=9)                  # stocks up 2%, the yield flat
        self.assertAlmostEqual(E.month_end_gap(100.0, 100.0, 4.25, 4.0), 2.0, places=9)                 # the yield up 0.25: a bond down 2%
        self.assertAlmostEqual(E.month_end_gap(97.0, 100.0, 3.75, 4.0), -5.0, places=9)                 # stocks down 3%, a bond up 2%
        self.assertEqual(E.month_end_play(3.0), "P2")
        self.assertEqual(E.month_end_play(-3.0), "P1")
        self.assertIsNone(E.month_end_play(2.99))
        self.assertIsNone(E.month_end_play(-2.99))
        self.assertIsNone(E.month_end_play(None))
        self.assertEqual((E.BOND_LENGTH, E.BIG_GAP), (8.0, 3.0))

    def test_the_reading_uses_only_figures_dated_before_the_session(self):
        from wildhorse_daily import run as R
        sp = [(date(2026, 10, 30), 100.0), (date(2026, 11, 20), 104.0), (date(2026, 11, 23), 105.0), (date(2026, 11, 24), 999.0)]
        ys = [(date(2026, 10, 29), 9.9), (date(2026, 10, 30), 4.00), (date(2026, 11, 23), 4.10), (date(2026, 11, 24), 9.9)]
        m = R.month_end_reading(date(2026, 11, 24), sp, ys)
        self.assertIsNone(m["missing"])
        self.assertAlmostEqual(m["stocks"], 5.0, places=9)
        self.assertAlmostEqual(m["bonds"], -0.8, places=9)
        self.assertAlmostEqual(m["gap"], 5.8, places=9)
        self.assertEqual((m["play"], m["yield_date"], m["sp_date"]), ("P2", date(2026, 11, 23), date(2026, 11, 23)))
        self.assertEqual(R.month_end_reading(date(2026, 11, 24), sp, [])["missing"], "the 10 year Treasury yield")
        self.assertEqual(R.month_end_reading(date(2026, 11, 24), [], ys)["missing"], "the S&P 500's closes")
        self.assertIsNone(R.month_end_reading(date(2026, 11, 24), sp, [])["play"])

    def test_the_history_holds_the_month_end_plays_and_the_series_trades_them(self):
        from wildhorse_daily import run as R
        names = ["US500", "NAS100", "US30"]
        hist = {n: {r["date"]: r for r in R.load_history(os.path.join(ROOT, "history", f"{n}.csv"))} for n in names}
        me = {d: r["me"] for d, r in hist["US500"].items() if r["me"]}
        self.assertTrue(all(v in ("P1", "P2") for v in me.values()))
        self.assertTrue(all(hist[n][d]["me"] == v for n in names for d, v in me.items()))
        self.assertTrue(all(E.sits_out(d) for d in me))
        def total(lo, hi):
            rs = [hist[n][d]["R"][E.PLAYS.index(v)] for n in names for d, v in me.items() if lo <= d <= hi and hist[n][d]["traded"][E.PLAYS.index(v)] == "1"]
            return len(rs), sum(rs)
        k, v = total(date(2018, 1, 1), date(2025, 12, 31))
        self.assertEqual(k, 462)
        self.assertAlmostEqual(v, 30.48, places=2)
        k, v = total(date(2026, 1, 1), date(2026, 11, 30))
        self.assertEqual(k, 48)
        self.assertAlmostEqual(v, 5.15, places=2)
        series = {d: (v, k) for d, v, k in R.daily_series(ROOT, names)}
        for d in (date(2026, 11, 30), date(2026, 9, 28)):
            j = E.PLAYS.index(me[d])
            self.assertAlmostEqual(series[d][0], sum(hist[n][d]["mx"] for n in names), places=9)     # the month end trade at its own stop
            self.assertEqual(series[d][1], 3)
        self.assertEqual((me[date(2026, 11, 30)], me[date(2026, 9, 28)]), ("P1", "P2"))
        whole = sum(v for d, (v, k) in series.items() if date(2018, 1, 1) <= d <= date(2025, 12, 31))
        self.assertAlmostEqual(whole, 273.97, places=1)          # 257.14 before the December gap day buy (16.83); 242.59 with the month end trade at 1 ATR
        mx = [hist[n][d]["mx"] for n in names for d, v in me.items() if date(2018, 1, 1) <= d <= date(2025, 12, 31) and hist[n][d]["traded"][E.PLAYS.index(v)] == "1"]
        self.assertEqual(len(mx), 462)
        self.assertAlmostEqual(sum(mx), 45.03, places=2)          # the timing test of 2026-12-13, row E0930_X1600_S0.75
        mx26 = [hist[n][d]["mx"] for n in names for d, v in me.items() if date(2026, 1, 1) <= d <= date(2026, 11, 30) and hist[n][d]["traded"][E.PLAYS.index(v)] == "1"]
        self.assertAlmostEqual(sum(mx26), 7.02, places=2)

    def test_the_december_gap_day_buy(self):
        """Added 2026-12-13: a buy at 09:30 on December's sessions after the third Friday, before the last three full sessions."""
        from wildhorse_daily import run as R
        names = ["US500", "NAS100", "US30"]
        self.assertEqual([d for d in range(1, 32) if E.december_gap_day(date(2026, 12, d))], [21, 22, 23, 28])
        self.assertFalse(E.december_gap_day(date(2026, 11, 23)))
        self.assertFalse(E.december_gap_day(date(2025, 12, 22)))                  # an earlier year needs the sessions
        hist = {n: R.load_history(os.path.join(ROOT, "history", f"{n}.csv")) for n in names}
        gaps = {n: E.december_gap_set([r["date"] for r in hist[n]]) for n in names}
        self.assertTrue(gaps["US500"] == gaps["NAS100"] == gaps["US30"])
        g = sorted(d for d in gaps["US500"] if date(2018, 1, 1) <= d <= date(2025, 12, 31))
        self.assertEqual(len(g), 30)                                               # the research test of 2026-12-13, rule D1
        self.assertEqual((g[0], g[-1]), (date(2018, 12, 26), date(2025, 12, 26)))
        series = {d: (v, k) for d, v, k in R.daily_series(ROOT, names)}
        self.assertEqual(sum(series[d][1] for d in g), 90)
        self.assertAlmostEqual(sum(series[d][0] for d in g), 16.83, places=2)
        self.assertTrue(all(E.sits_out(d) and not E.noon_buy_window(d) for d in g))

    def test_the_yield_file(self):
        from wildhorse_daily import run as R
        ys = R.load_yields(os.path.join(ROOT, "history", "DGS10.csv"))
        self.assertEqual(ys, sorted(ys))
        self.assertGreaterEqual(ys[-1][0], date(2026, 12, 10))
        self.assertLessEqual(ys[0][0], date(2015, 1, 5))
        self.assertTrue(all(0.0 < v < 25.0 for d, v in ys))
        self.assertLessEqual(max((b[0] - a[0]).days for a, b in zip(ys, ys[1:])), 6)
        self.assertEqual(dict(ys)[date(2026, 12, 10)], 4.93)

    def test_the_fetch_reads_all_three_sources(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("fetch_yield", os.path.join(ROOT, "scripts", "fetch_yield.py"))
        F = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(F)
        today = date(2026, 12, 12)
        xml = ("<feed><entry><content><m:properties><d:NEW_DATE m:type=\"Edm.DateTime\">2026-12-10T00:00:00</d:NEW_DATE>"
               "<d:BC_7YEAR m:type=\"Edm.Double\">4.70</d:BC_7YEAR><d:BC_10YEAR m:type=\"Edm.Double\">4.93</d:BC_10YEAR></m:properties></content></entry>"
               "<entry><content><m:properties><d:NEW_DATE m:type=\"Edm.DateTime\">2026-12-11T00:00:00</d:NEW_DATE>"
               "<d:BC_10YEAR m:type=\"Edm.Double\">4.88</d:BC_10YEAR></m:properties></content></entry></feed>")
        self.assertEqual(F.parse_treasury_xml(xml, today), {date(2026, 12, 10): 4.93, date(2026, 12, 11): 4.88})
        text = 'Date,"1 Mo","10 Yr","30 Yr"\n12/11/2026,4.2,4.88,5.1\n12/10/2026,4.2,4.93,5.1\n'
        self.assertEqual(F.parse_treasury_csv(text, today), {date(2026, 12, 10): 4.93, date(2026, 12, 11): 4.88})
        text = "observation_date,DGS10\n2026-12-09,4.92\n2026-12-10,.\n2026-12-11,4.88\n2027-01-05,4.5\n"
        self.assertEqual(F.parse_fred_csv(text, today), {date(2026, 12, 9): 4.92, date(2026, 12, 11): 4.88})
        self.assertEqual(F.parse_treasury_xml("not a feed", today), {})

    def test_the_card_on_a_month_end_day(self):
        import json, tempfile
        from wildhorse_daily import run as R
        o = json.load(open(os.path.join(ROOT, "today.json")))
        gap = dict(play="P2", missing=None, gap=4.6, stocks=3.0, bonds=-1.6, yield_date="2026-12-28", yield_now=5.0, yield_month_end=4.8)
        for c in o["calls"]:
            c.update(play="P2", play_name="Month end trade: sell the open", instruction=R.instruction("P2", None), table_play_name="Buy the open",
                     sits_out=False, month_end=gap)
            c.pop("noon_buy", None)
        o["curve"] = R.recent_curve(ROOT, ["US500", "NAS100", "US30"])
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            page = open(out).read()
        self.assertEqual(page.count("data-play='P2'"), 3)
        self.assertEqual(page.count("data-side='sell' data-time='09:30'"), 3)
        self.assertEqual(page.count("<p class='play'>Month end trade: sell the open</p>"), 3)
        self.assertEqual(page.count("Funds that hold both have stocks to sell, so the plan sells at 9:30am."), 3)
        self.assertIn("the S&amp;P 500 is up 3.0% and a 10 year bond is down 1.6%", page)
        self.assertIn("The gap is 4.6 points and stocks have led.", page)
        small = dict(play=None, missing=None, gap=-1.2, stocks=-0.4, bonds=0.8, yield_date="2026-12-28", yield_now=4.7, yield_month_end=4.8)
        for c in o["calls"]:
            c.update(play=None, play_name="No trade", instruction="No trade. Stocks and bonds are 1.2 points apart over the month so far. The month end trade needs 3 points.",
                     sits_out=False, month_end=small)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            page = open(out).read()
        self.assertEqual(page.count("class='ticket'"), 0)
        self.assertEqual(page.count("That is under the 3 points the month end trade needs, so there is no trade."), 3)
        self.assertIn("The gap is 1.2 points and bonds have led.", page)

    def test_the_pages_describe_it(self):
        import json, tempfile
        from wildhorse_daily import strategy_page, guide_page
        o = json.load(open(os.path.join(ROOT, "today.json")))
        tabs = json.load(open(os.path.join(ROOT, "tables", "tables.json")))
        with tempfile.TemporaryDirectory() as d:
            strategy_page.write_strategy(o, tabs, os.path.join(d, "s.html"))
            guide_page.write_guide(os.path.join(d, "g.html"))
            s, g = open(os.path.join(d, "s.html")).read(), open(os.path.join(d, "g.html")).read()
        self.assertIn("On the last three sessions of the month, the month end trade.", s)
        self.assertIn("The month end trade is the least supported part of the plan.", s)
        self.assertIn("Month end trade: sell the open, or buy the open", g)


if __name__ == "__main__":
    unittest.main()


class NoonBuy(unittest.TestCase):
    """The noon buy: on days 1 to 15 buy at 12:00 unless the table's trade is a sale still open. Half risk."""

    def setUp(self):
        self.bid = flat_bars(datetime(2026, 1, 5, tzinfo=timezone.utc), 90)
        self.ask = {t: (o + 0.5, h + 0.5, l + 0.5, c + 0.5) for t, (o, h, l, c) in self.bid.items()}
        self.ix = E.Index("TEST", self.bid, self.ask)
        self.day = [d for d in self.ix.dates if self.ix.valid[d]][-1]
        self.A = self.ix.atr_prev[self.day]

    def test_the_window(self):
        self.assertEqual([d for d in range(1, 32) if E.noon_buy_window(date(2026, 12, d))], list(range(1, 16)))
        self.assertTrue(E.noon_buy_window(date(2027, 1, 15)))            # a third Friday on the 15th is still a table day
        self.assertFalse(E.noon_buy_window(date(2027, 1, 18)))
        self.assertEqual(E.NOON_BUY_RISK, 0.5)

    def test_the_state_at_noon_and_the_buy(self):
        ix, d, A = self.ix, self.day, self.A
        buy = ix.trade(d, E.S1200, 1, A)
        self.assertEqual(ix.noon_state(d, "P1"), "LONG")                 # a wide stop is not hit by the zigzag
        self.assertAlmostEqual(ix.noon_buy(d, "P1"), buy, places=12)
        self.assertEqual(ix.noon_state(d, "P2"), "SHORT")
        self.assertEqual(ix.noon_buy(d, "P2"), "no")                     # never against the table's own open sale
        self.assertEqual(ix.noon_state(d, None), "FLAT")
        self.assertAlmostEqual(ix.noon_buy(d, None), buy, places=12)
        self.assertTrue(ix.open_at(d, E.S0930, 1, A, E.S1200))
        self.assertFalse(ix.open_at(d, E.S0930, 1, 0.25, E.S1200))       # a stop a quarter point away is hit before noon
        ix.atr_prev[d] = 0.25
        self.assertEqual(ix.noon_state(d, "P2"), "FLAT")                 # the sale was stopped out, so the buy is taken
        self.assertAlmostEqual(ix.noon_buy(d, "P2"), -1.0, places=9)
        ix.atr_prev[d] = A
        saved = ix.stretch.pop(d, None)
        self.assertEqual(ix.noon_state(d, "P7"), "WAITING")              # no stretch yet: the buy is taken
        self.assertAlmostEqual(ix.noon_buy(d, "P7"), buy, places=12)
        if saved is not None:
            ix.stretch[d] = saved

    def test_the_history_holds_it_and_the_series_takes_half(self):
        from wildhorse_daily import run as R
        names = ["US500", "NAS100", "US30"]
        rows = [r for n in names for r in R.load_history(os.path.join(ROOT, "history", f"{n}.csv"))]
        self.assertTrue(all(r["nb"] is None for r in rows if not E.noon_buy_window(r["date"])))
        def total(lo, hi):
            v = [r["nb"] for r in rows if lo <= r["date"] <= hi and isinstance(r["nb"], float)]
            return len(v), sum(v)
        k, v = total(date(2018, 1, 1), date(2025, 12, 31))
        self.assertEqual(k, 1735)                                        # the research: 83.94R on 1,735 buys at full risk
        self.assertAlmostEqual(v, 83.94, places=2)
        k, v = total(date(2026, 1, 1), date(2026, 12, 10))
        self.assertEqual(k, 221)
        self.assertAlmostEqual(v, 2.59, places=2)
        self.assertEqual(sum(1 for r in rows if date(2018, 1, 1) <= r["date"] <= date(2025, 12, 31) and r["nb"] == "no"), 1232)
        plain = {d: k for d, v, k in R.daily_series(ROOT, names)}
        units = {d: k for d, v, k in R.daily_series(ROOT, names, units=True)}
        self.assertEqual(max(units.values()), 4.5)                       # three trades and three noon buys at half risk
        self.assertEqual(max(plain.values()), 6)
        self.assertTrue(all(units[d] == plain[d] for d in plain if not E.noon_buy_window(d)))

    def test_the_page_shows_the_noon_buy(self):
        import json, tempfile
        from wildhorse_daily import run as R
        o = json.load(open(os.path.join(ROOT, "today.json")))
        o["curve"] = R.recent_curve(ROOT, ["US500", "NAS100", "US30"])
        for c in o["calls"]:
            c.pop("noon_buy", None)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            with open(out) as f:
                page = f.read()
        self.assertNotIn("id='noon-buy'", page)
        for c in o["calls"]:
            c["noon_buy"] = dict(risk_share=0.5, stop_points=60.0, risk_dollars=500.0, dollars_per_point=8.33)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            with open(out) as f:
                page = f.read()
        self.assertIn("id='noon-buy'", page)
        self.assertEqual(page.count("data-play='NB'"), 3)                # one order ticket for each index
        self.assertEqual(page.count("data-share='0.5'"), 3)
        for name in ("US500", "NAS100", "US30"):
            self.assertIn(f"<li data-step='{name}:NB'><input type='checkbox' class='done'", page)   # and one tick box
            self.assertIn(f"data-index='{name}:NB' data-pv='{name}'", page)
            self.assertIn(f'"{name}:NB": "12:00 ', page)                 # the step's name, for the page's questions
        self.assertIn("unless your Wild Horse trade in that index today is a sale that is still open", page)
        self.assertIn("b * r * share / 100", page)                       # the ticket sizes a noon buy at its share of the risk
        self.assertIn("rows[i].play === 'NB') === p.nb", page)           # the ledger tells the noon buy from the index's other trade
        self.assertIn("12:00 New York, noon buy at 50% of a full trade's risk, under the daily cap", R.md_block(o))
        self.assertIn("id='cap-line'", page)                           # the sizing line of the daily cap
        self.assertIn("function dayCap(b, rf, nm, nn)", page)            # the tickets are sized under the cap on the device
        self.assertIn("var share = t.dataset.play === 'NB' ? dc[2] : dc[1];", page)

    def test_the_ledger_scores_a_noon_buy_and_compares_it_with_its_call(self):
        from wildhorse_daily import ledger, ledger_page
        ix, d, A = self.ix, self.day, self.A
        row = dict(date=d.isoformat(), index="TEST", play="NB", side="buy", lots="2", fill="", stop_points=str(A), dollars_per_point_1lot="1")
        self.assertFalse(ledger.score(ix, d, row))                                          # no fill price typed: not scored
        self.assertEqual(row["status"], "no fill")
        g = ix.grid[d]
        row["fill"] = f"{g[E.S1200][0] + g[E.S1200][3]:.6f}"                                 # the 12:00 ask, typed
        self.assertTrue(ledger.score(ix, d, row))
        self.assertAlmostEqual(float(row["R"]), ix.trade(d, E.S1200, 1, A), places=3)       # entered at the 12:00 close
        self.assertEqual(ledger.entry_slot(ix, d, row), E.S1200)
        first = dict(date=d.isoformat(), index="TEST", play="P1", side="buy", lots="4", fill=f"{g[E.S0930][0] + g[E.S0930][3]:.6f}", stop_points=str(A), dollars_per_point_1lot="1")
        self.assertTrue(ledger.score(ix, d, first))
        full = ix.trade(d, E.S1200, 1, A)
        calls = [dict(date=d.isoformat(), index="TEST", play="P1", stop_points=str(A), result=f"{ix.res[d][0]:.4f}"),
                 dict(date=d.isoformat(), index="TEST", play="NB", stop_points=str(A), result=f"{0.5 * full:.4f}")]
        v = ledger_page.compare([first, row], calls, {"TEST": ix})
        self.assertTrue(v["ready"])
        self.assertEqual((v["called"], v["taken"], v["missed"], v["extra"]), (2, 2, 0, 0))   # two trades in one index on one day, each with its call
        self.assertAlmostEqual(v["rule_R"], ix.res[d][0] + 0.5 * full, places=3)
        self.assertAlmostEqual(v["your_R"], float(first["R"]) + 0.5 * float(row["R"]), places=3)   # the noon buy counts half on both sides
        self.assertAlmostEqual(v["diff"], 0.0, places=2)
        v = ledger_page.compare([first], calls, {"TEST": ix})
        self.assertEqual((v["taken"], v["missed"]), (1, 1))                                  # a noon buy that was called and not taken


class TestDailyCap(unittest.TestCase):
    """The daily cap on stop risk, approved 2026-12-13: at most 90% of the room above $45,000 and at most 4% of the balance."""
    def test_today(self):
        cap, m, n = E.day_cap(46823.80, 0.01, 3, 3)
        self.assertAlmostEqual(cap, 0.9 * 1823.80)
        self.assertEqual(m, 1.0)
        self.assertAlmostEqual(3 * 468.238 + 3 * 468.238 * n, cap)        # the day's stop risk is the cap exactly
        self.assertAlmostEqual(468.238 * n, (cap - 3 * 468.238) / 3)

    def test_the_four_percent_limit(self):
        cap, m, n = E.day_cap(50000, 0.01, 3, 3)
        self.assertAlmostEqual(cap, 2000.0)
        self.assertAlmostEqual(n, 500 / 3 / 500)

    def test_room_enough(self):
        self.assertEqual(E.day_cap(60000, 0.01, 1, 3), (2400.0, 1.0, 0.5))

    def test_morning_over_the_cap(self):
        cap, m, n = E.day_cap(45600, 0.01, 3, 3)
        self.assertAlmostEqual(cap, 540.0)
        self.assertAlmostEqual(m * 3 * 456, 540.0)
        self.assertEqual(n, 0.0)

    def test_at_or_below_the_floor(self):
        self.assertEqual(E.day_cap(45000, 0.01, 3, 3), (0.0, 0.0, 0.0))
        self.assertEqual(E.day_cap(44000, 0.01, 1, 0), (0.0, 0.0, 0.0))

    def test_matches_the_tested_sizing(self):
        # the same arithmetic as the sizing test's row S6 (wildhorse_eval_sizing.py), on a full day
        for bal in (45300, 46000, 46823.8, 48000, 52000):
            cap, m, n = E.day_cap(bal, 0.01, 3, 3)
            C = min(0.04, 0.9 * (bal - 45000) / bal); ms = 0.03; nb = 0.015
            fm, fn = (C / ms, 0.0) if ms > C else (1.0, (C - ms) / nb) if ms + nb > C else (1.0, 1.0)
            self.assertAlmostEqual(m, fm); self.assertAlmostEqual(n, 0.5 * fn)


class TestOwnMarks(unittest.TestCase):
    """The ticks are the reader's own marks (the user's word, 2026-12-16): a tick needs no ledger row, the ledger never clears
    one, and the personal account close is a step of the key holder's."""

    def page(self, change=None):
        import tempfile
        from wildhorse_daily import run as R
        o = json.load(open(os.path.join(ROOT, "today.json")))
        o["curve"] = R.recent_curve(ROOT, ["US500", "NAS100", "US30"])
        if change:
            change(o)
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "docs", "index.html")
            R.write_page(o, out)
            with open(out) as f:
                return f.read()

    def with_trades(self, o):
        for c in o["calls"]:
            c.setdefault("play", "P1")
            if not c.get("play"):
                c["play"], c["play_name"] = "P1", "Buy the open"

    def test_the_personal_account_step(self):
        page = self.page(self.with_trades)
        close, own, shot = page.index("data-step='close'"), page.index("data-step='mirror'"), page.index("data-step='shot'")
        self.assertTrue(close < own < shot)                               # after the close, before the screenshot
        self.assertIn("<li class='own' data-step='mirror' hidden>", page)  # shown by the script on a device with the key only
        self.assertIn("<span>Personal account</span><em>Close the mirrored positions</em>", page)
        self.assertIn('"mirror": "4:00pm, personal account, close the mirrored positions"', page)
        self.assertIn("if (li.classList.contains('own')) li.hidden = !hasKey();", page)

    def test_a_mark_is_never_a_ledger_row(self):
        page = self.page(self.with_trades)
        self.assertIn("if (id === 'shot' || id === 'mirror') return -1;", page)        # these steps have no row to find, save or remove
        self.assertIn("W.show(id, W.on(id) || inLedger(data.date, id));", page)          # ticked: marked done, or the ledger shows it done
        self.assertIn("/contents/checks.json", page)                                    # the marks have their own file
        self.assertNotIn("window.whDone.set(", page)                                    # no tick is reset from the ledger any more
        here = os.path.join(ROOT, "wildhorse_daily")
        for name in ("ledger.py", "ledger_page.py", "live_summary.py", "shot_reader.py", "engine.py"):
            self.assertNotIn("checks.json", open(os.path.join(here, name)).read(), name)  # nothing that scores or sums reads the marks

    def test_progress_and_the_day_just_closed(self):
        page = self.page(self.with_trades)
        self.assertIn("<p class='sched-prog' id='sched-prog' role='status' hidden></p>", page)
        self.assertIn("<section class='carry' id='carry' aria-live='polite' hidden></section>", page)
        self.assertLess(page.index("id='carry'"), page.index("<section class='sched'>"))   # above the list of the next session
        self.assertIn("boxes.forEach(function (b) { b.disabled = on; });", page)             # every box of another day's page is locked

    def test_a_page_with_no_trade_still_reads_the_screenshot(self):
        def quiet(o):
            for c in o["calls"]:
                c["play"] = None
                c.pop("noon_buy", None)
        page = self.page(quiet)
        self.assertNotIn("<section class='sched'>", page)
        self.assertIn("<section class='carry' id='carry'", page)          # the day just closed is still shown
        self.assertIn("<section class='shot' id='shot' data-mode='step' hidden>", page)


class TestMonthEndStop(unittest.TestCase):
    def test_the_stop_and_the_ticket(self):
        self.assertEqual(E.MONTH_END_STOP, 0.75)
        from wildhorse_daily import run as R
        o = {"balance": 46823.8, "day_cap": None}
        self.assertIn("0.75 day ATR for the month end trade", R.md_block(dict(json.load(open(os.path.join(ROOT, "today.json"))), day_cap=None)))
