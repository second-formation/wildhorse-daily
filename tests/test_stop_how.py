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
