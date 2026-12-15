"""The screenshot reader's core, run in Node on the OCR text of the user's TX3 Closed tab of 14 December 2026. Skipped without Node."""
import json, os, shutil, subprocess, tempfile, unittest

from wildhorse_daily import shot_reader

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = [
    dict(date="2026-12-14", index="NAS100", play="P2", side="sell", lots="0.57", fill="26430.1", stop_points="809", dollars_per_point_1lot="1", status="scored"),
    dict(date="2026-12-14", index="US30", play="P3", side="sell", lots="0.55", fill="49084.38", stop_points="861", dollars_per_point_1lot="1", status="scored"),
    dict(date="2026-12-14", index="US500", play="P3", side="buy", lots="3.26", fill="7109.2", stop_points="143.3", dollars_per_point_1lot="1", status="scored"),
    dict(date="2026-12-14", index="US500", play="NB", side="buy", lots="0.55", fill="7044.89", stop_points="143.3", dollars_per_point_1lot="1", status=""),
    dict(date="2026-12-14", index="CLOSE", play="close"),
]
RUN = """
var window = global;
%s
var fs = require('fs'), a = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
var read = window.whShot.merge(a.texts.map(window.whShot.parse)), m = window.whShot.match(read, a.rows);
console.log(JSON.stringify({total: m.total, sum: m.sum, ok: m.totalOk, missing: m.missing.map(function (r) { return r.index + ' ' + r.play; }),
  res: m.results.map(function (x) { return {index: x.block.index, play: x.row && x.row.play, dollars: x.save && x.save.dollars, reason: x.save && x.save.exit_reason, flags: x.flags, confirmed: x.confirmed || ''}; })}));
"""


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class ShotReader(unittest.TestCase):
    def run_core(self, texts, rows):
        with tempfile.TemporaryDirectory() as d:
            js, data = os.path.join(d, "run.js"), os.path.join(d, "in.json")
            open(js, "w").write(RUN % shot_reader.SHOT_CORE_JS)
            json.dump(dict(texts=texts, rows=rows), open(data, "w"))
            return json.loads(subprocess.check_output(["node", js, data], text=True))

    def texts(self, *names):
        return [open(os.path.join(HERE, "fixtures", f"wildhorse_tx3_closed_2026-12-14_{n}.txt")).read() for n in names]

    def test_reads_the_day_and_adds_up_to_tx3s_total(self):
        m = self.run_core(self.texts("bw", "plain"), ROWS)
        self.assertEqual(m["total"], 153.18)
        self.assertTrue(m["ok"])
        self.assertEqual(m["missing"], [])
        got = {(r["index"], r["play"]): r["dollars"] for r in m["res"]}
        self.assertEqual(got, {("US30", "P3"): "320.72", ("US500", "P3"): "-413.34", ("NAS100", "P2"): "280.16", ("US500", "NB"): "-34.36"})
        self.assertTrue(all(not r["flags"] and r["reason"] == "16:00 close" for r in m["res"]))

    def test_a_profit_not_read_is_confirmed_by_the_total(self):
        m = self.run_core(self.texts("bw"), ROWS)                    # this read misses the Dow 30 profit
        dow = [r for r in m["res"] if r["index"] == "US30"][0]
        self.assertTrue(m["ok"])
        self.assertEqual(dow["dollars"], "320.72")
        self.assertEqual(dow["flags"], [])
        self.assertIn("confirmed by TX3's Total Profit", dow["confirmed"])

    def test_a_profit_not_read_is_flagged_when_the_total_is_off(self):
        texts = [t.replace("+153.18", "+153.99") for t in self.texts("bw")]
        m = self.run_core(texts, ROWS)
        dow = [r for r in m["res"] if r["index"] == "US30"][0]
        self.assertFalse(m["ok"])
        self.assertTrue(any(f.startswith("The profit could not be read. $320.72") for f in dow["flags"]))

    def test_a_ledger_trade_missing_from_the_screenshot_is_flagged(self):
        rows = ROWS + [dict(date="2026-12-14", index="NAS100", play="NB", side="buy", lots="0.09", stop_points="809")]
        m = self.run_core(self.texts("bw", "plain"), rows)
        self.assertEqual(m["missing"], ["NAS100 NB"])

    def test_a_wrong_fill_is_flagged(self):
        rows = [dict(r) for r in ROWS]
        rows[2]["fill"] = "7119.2"                                  # ten points off: TX3's profit no longer agrees
        m = self.run_core(self.texts("bw", "plain"), rows)
        bad = [r for r in m["res"] if r["index"] == "US500" and r["play"] == "P3"][0]
        self.assertTrue(any("Check the fill price" in f for f in bad["flags"]))
        self.assertEqual(bad["dollars"], "-413.34")                 # TX3's own figure is kept

    def test_a_ledger_trade_not_in_the_ledger_is_flagged(self):
        m = self.run_core(self.texts("bw", "plain"), [r for r in ROWS if r["play"] != "NB"])
        nb = [r for r in m["res"] if r["play"] is None]
        self.assertEqual(len(nb), 1)
        self.assertTrue("no S&P 500 trade of 0.55 lots" in nb[0]["flags"][0])


if __name__ == "__main__":
    unittest.main()
