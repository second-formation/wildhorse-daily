# Wild Horse daily

Every weekday morning this repository downloads the latest 15 minute prices for the S&P 500, the Nasdaq 100 and the Dow 30, scores yesterday, and writes the day's three Wild Horse plays with their stops and sizes.

<!-- TODAY:START -->
## Plays for Monday 28 December 2026

### 9:30am New York. S&P 500: December gap day buy: buy the open

At 9:30am, buy.

**Stop:** 134.1 points from the fill. **Size:** $3.49 a point.

**Stop loss price: subtract 134.1 from your Buy price.**

Yesterday the fade did not trade and the follow did not trade.

### 9:30am New York. Nasdaq 100: December gap day buy: buy the open

At 9:30am, buy.

**Stop:** 739.5 points from the fill. **Size:** $0.63 a point.

**Stop loss price: subtract 739.5 from your Buy price.**

Yesterday the fade did not trade and the follow did not trade.

### 9:30am New York. Dow 30: December gap day buy: buy the open

At 9:30am, buy.

**Stop:** 776.1 points from the fill. **Size:** $0.60 a point.

**Stop loss price: subtract 776.1 from your Buy price.**

Yesterday the fade did not trade and the follow did not trade.

### Every day

Every trade closes at 4:00pm New York. The stop is 1 day ATR from the fill, and 0.75 day ATR for the month end trade. Size is for $46,824 at 1% risk a trade.

**Daily cap:** a day's total stop risk is at most 90% of the room above $45,000 and at most 4% of the balance. At $46,824 that is $1,641 today: 3 trades at 100% of full risk.

Tables in force: 2026-12. Updated 2026-12-24 12:44pm New York time.

Record of the calls made by this page: 29 scored, a loss of 0.70R in total, 11 with a gain.
<!-- TODAY:END -->

## Where to look

| What | Where |
| --- | --- |
| Today's plays, for a phone | `TODAY.md` |
| Today's plays as a public web page, when GitHub Pages is switched on | `docs/index.html`, published at `https://second-formation.github.io/wildhorse-daily/` |
| The strategy on one page: what it is, its backtest results for 2025 and 2026, how to trade it | `docs/strategy.html`, published at `https://second-formation.github.io/wildhorse-daily/strategy.html` |
| The user guide: how to read the daily page and turn a call into an order | `docs/guide.html`, published at `https://second-formation.github.io/wildhorse-daily/guide.html` |
| The rule on a prop firm evaluation (10% target, 10% overall drawdown, 5% daily drawdown), started on every trading day in the history | `docs/eval.html`, published at `https://second-formation.github.io/wildhorse-daily/eval.html` |
| The mood picture on the daily page: an original cartoon horse in five moods, set by the rule's total over the last five sessions | `wildhorse_daily/mood.py` |
| The exchange calendar: holidays and short sessions through 2028. The plays are built for full sessions only | `wildhorse_daily/market_calendar.py` |
| The day check on the daily page: a preview on any day but the plays' own, steps locked until that day, a question before a tick is removed, and a self reload when a newer build exists | `DAY_JS` in `wildhorse_daily/run.py`, `docs/build.json` |
| The ledger in two views: published in percent and R only, with the dollars kept in the private ledger repository | `docs/ledger.json`, `docs/ledger.html`; `summary.json` and `ledger_view.html` in the private repository |
| The rule and you: the scored trades of the ledger against the page's calls for the same days | `compare` in `wildhorse_daily/ledger_page.py` |
| The question page: a Claude artifact that answers questions about these pages from a written brief | `https://claude.ai/artifact/WdCEpzbXbECf4QncVdkD1T` (set in `wildhorse_daily/run.py` as `ASK_URL`) |
| Your trade ledger: each step you tick on the daily page, scored the next morning from your own fill | `trades.csv` in the private repository `second-formation/wildhorse-ledger`. The page reads and writes it with a key pasted once on each device. The jobs score it with the `LEDGER_TOKEN` secret (`wildhorse_daily/ledger.py`) |
| Your own marks: a tick on the daily page is the reader's mark that a step is dealt with (a skipped trade, a trade not taken, the personal account close, the screenshot). A step shows ticked when it is marked or its trade is in the ledger | `DONE_JS` in `wildhorse_daily/run.py`; `checks.json` in the private repository, written by the page with the key. The jobs never read it |
| Your results: progress against the prop firm rules, every day and every trade. Any device reads them without a key, in percent of the starting balance and in R. A device with the ledger key also shows the balance and the dollars | `docs/ledger.html` and `docs/ledger.json`, published at `https://second-formation.github.io/wildhorse-daily/ledger.html` (`wildhorse_daily/ledger_page.py`) |
| Today's plays | This page, the block above |
| The same as a web page | `docs/index.html` |
| The same as data | `today.json` |
| Every call made and how it turned out | `log/calls.csv` |
| The tables in force this month | `tables/tables.json` |

## What happens each morning

1. **Download.** `scripts/download.sh` fetches the last 420 days of 15 minute bid and ask prices with dukascopy-node. `scripts/fetch_yield.py` adds the latest 10 year Treasury yield to `history/DGS10.csv`.
2. **Score.** Every finished session that is not yet in `history/` is scored: all seven plays and the noon sale, with a stop of 1 day ATR and a close at 16:00 New York.
3. **Refit.** On the first run of a month the three tables are refit from all earlier days in `history/`.
4. **Call.** For each index, yesterday's fade and follow give the state, and the table gives the play for the next full session. From the 16th of the month to the third Friday the plan sells each index at 12:00 in place of the table's play (the noon sale, added on 12 December 2026). On days 1 to 15 the plan also buys each index at 12:00 at half risk, unless the table's trade in it is a sale that is still open (the noon buy, added on 12 December 2026). After the third Friday the plan has no trade until the next month, with one exception: on the last three sessions of the month, when the S&P 500 and a 10 year bond are 3 points or more apart over the month so far, it sells each index at 09:30 if stocks have led and buys if bonds have led (the month end trade, added on 12 December 2026). Weekends, exchange holidays and short sessions are skipped.
5. **Publish.** The block above, the web page, `today.json` and the call log are updated and saved to the repository.

The job runs at 11:17 UTC and again at 12:47 UTC, Monday to Friday, and once more at 21:37 UTC after the close to score the day's ledger. That is before the 09:30 New York open in winter and in summer. It can also be started by hand from the Actions tab.

## Settings

`config.json` holds the account balance, the risk a trade and the spread used for each index. The S&P 500 uses a fixed 0.4 points. The other two use the spread in the price files.

## What it does not do

1. It places no trades.
2. It does not know market holidays. On a holiday, ignore the page.
3. Its price levels come from Dukascopy. A broker's prices can differ by a small amount.
4. If the price files are behind or incomplete, the page says so at the top. Do not trade from a page with a warning.

## If the download fails on GitHub

The price source may refuse requests from GitHub's servers. In that case run the same job from a Windows computer where the download works:

```
powershell -ExecutionPolicy Bypass -File scripts\run_daily.ps1
```

It needs Node.js, Python 3.9 or later and git on that computer.

## Checks

`python -m unittest discover -s tests` checks the clock, the trade arithmetic and that the history reproduces the December 2026 tables. The engine in `wildhorse_daily/engine.py` is the plain loop code that matched every trade of the backtest.
