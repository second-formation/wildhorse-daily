import unittest
from wildhorse_daily import run, engine as E


class StopHow(unittest.TestCase):
    """Each stop says how to get the stop loss price (added 2026-12-13 at the user's word)."""

    def test_the_words(self):
        self.assertEqual(run.stop_how(814.0, "P2"), "Stop loss price: add 814.0 to your Sell price.")
        self.assertEqual(run.stop_how(143.3, "P1"), "Stop loss price: subtract 143.3 from your Buy price.")
        self.assertEqual(run.stop_how(848.7, E.NOON_BUY), "Stop loss price: subtract 848.7 from your Buy price.")
        self.assertEqual(run.stop_how(1230.5, "P3"), "Stop loss price: if you buy, subtract 1,230.5 from your Buy price. If you sell, add 1,230.5 to your Sell price.")


if __name__ == "__main__":
    unittest.main()


class Clock12(unittest.TestCase):
    """Times read on the pages are in 12 hour form; data attributes and scripts keep 24 hour times."""

    def test_the_form(self):
        from wildhorse_daily import clock12 as c
        self.assertEqual(c.text("At 09:30, sell. From 09:45 to 15:00. Close between 4:00pm and 4:15pm."),
                         "At 9:30am, sell. From 9:45am to 3:00pm. Close between 4:00pm and 4:15pm.")
        self.assertEqual(c.html("<b data-time='10:00'>10:00</b><script>var t='12:00'</script>"),
                         "<b data-time='10:00'>10:00am</b><script>var t='12:00'</script>")


class NoonTicketSaysHow(unittest.TestCase):
    def test_noon_buy_ticket_has_the_line(self):
        import inspect
        self.assertIn("stop_how(nb['stop_points'], E.NOON_BUY)", inspect.getsource(run))
        self.assertGreaterEqual(inspect.getsource(run).count("stop_how(nb['stop_points'], E.NOON_BUY)"), 2)
