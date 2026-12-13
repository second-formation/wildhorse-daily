"""Wild Horse daily engine. Standard library only.

It reads 15 minute bid and ask files, rebuilds the day ATR, the stretch reading and the seven plays of every session,
and reads the state of a day from the two reference trades of the session before. The rules are the ones in the
Wild Horse playbook. The trade logic is the plain loop code that matched every trade of the backtest.

Time: a bar is named by its close. All clock times are New York. Slot 0 is the 08:00 close, slot 6 is 09:30,
slot 8 is 10:00, slot 16 is 12:00 and slot 32 is 16:00.

The noon sale is an eighth play outside the tables: on sessions from the 16th of the month up to the third Friday
the plan sells each index at 12:00, with the same stop and the same close. It was added on 12 December 2026.
From the session after the third Friday to the end of the month the plan has no trade (set the same day).

The month end trade is the one exception in that stretch, added on 12 December 2026 at the user's word. On the last three
full sessions of the month the plan measures stocks against bonds over the month so far. With a gap of 3 points or more it
trades with the funds that hold both: it sells the open when stocks have led and buys the open when bonds have led.

The noon buy was added on 12 December 2026 at the user's word, at half risk. On days 1 to 15 of the month the plan buys each
index at 12:00 unless the table's trade in it is a sale that is still open. It is a second trade beside the table's play: the
same stop of 1 day ATR, out at 16:00, half the risk of the other trades.

The December gap day buy was added on 13 December 2026 at the user's word. In December the sessions after the third Friday
that come before the month end trade's last three full sessions (the gap days) are traded: the plan buys each index at 09:30,
stop 1 day ATR, out at 16:00, at full risk. Short sessions such as 24 December are not traded. Over 2018 to 2025 it made 16.83R
on 90 trades, t 2.16, and met the test standard of 12 December 2026.
"""
import csv
import gzip
from datetime import datetime, timedelta, timezone, date

PLAYS = ["P1", "P2", "P3", "P4", "P5", "P6", "P7"]
PLAY_NAME = {"P1": "Buy the open", "P2": "Sell the open", "P3": "Follow the first half hour", "P4": "Fade the first half hour",
             "P5": "Follow the gap", "P6": "Fade the gap", "P7": "Fade the first stretch"}
STATE_NAME = {0: "Fade lost, follow did not gain", 1: "Fade lost, follow gained", 2: "Fade did not trade, follow did not gain",
              3: "Fade did not trade, follow gained", 4: "Fade gained, follow did not gain", 5: "Fade gained, follow gained"}
S0930, S1000, S1600 = 6, 8, 32
S1200 = 16
SALE = "AS"                     # the noon sale: sell at 12:00 on sessions from the 16th to the third Friday
PLAY_NAME[SALE] = "Sell at noon"
NOON_BUY = "NB"                 # the noon buy: buy at 12:00 on days 1 to 15 unless the table's trade is a sale still open
NOON_BUY_RISK = 0.5             # its risk, as a share of the risk of the plan's other trades
PLAY_NAME[NOON_BUY] = "Noon buy"


def third_friday(year, month):
    d = date(year, month, 15)
    while d.weekday() != 4:
        d += timedelta(days=1)
    return d


def sale_window(d):
    """True on the days the noon sale takes the place of the table's play: the 16th of the month up to the third Friday."""
    return d.day >= 16 and d <= third_friday(d.year, d.month)


def sits_out(d):
    """True on the days after the third Friday, to the end of the month. The plan does not trade them, with two exceptions:
    the month end trade (see month_end_window) and, in December, the December gap day buy (see december_gap_day)."""
    return d > third_friday(d.year, d.month)


def noon_buy_window(d):
    """True on the days the plan adds the noon buy: days 1 to 15 of the month, which are the days the table's play is traded."""
    return d.day <= 15 and not sale_window(d) and not sits_out(d)


def december_gap_day(d, sessions=None):
    """True on December's gap days, which the plan trades with the December gap day buy (added 2026-12-13): sessions after the
    third Friday of December that come before the last three full sessions of the month. Short sessions are not gap days.
    The exchange calendar gives them from 2026 on; for earlier years they are read from the sessions given (the history's own
    sessions, which hold full sessions only), and without sessions an earlier day is not called a gap day."""
    if d.month != 12 or not sits_out(d):
        return False
    from . import market_calendar as cal
    if cal.covered(d):
        return cal.is_full(d) and cal.full_left_in_month(d) >= 3
    if not sessions:
        return False
    after = sorted(x for x in sessions if x.year == d.year and x.month == 12 and sits_out(x))
    return d in after[:-3]


def december_gap_set(sessions):
    """The December gap days among the sessions given."""
    sessions = sorted(set(sessions))
    return {d for d in sessions if d.month == 12 and december_gap_day(d, sessions)}


MONTH_END_STOP = 0.75           # the month end trade's stop in day ATR (approved by the user on 2026-12-13 at 11:12); every other trade uses 1
EVAL_FLOOR = 45000.0            # the evaluation's overall loss floor in dollars (TX3 Pro, $50,000 account, 10%)
CAP_ROOM_SHARE = 0.9            # the daily cap: a day's total stop risk is at most this share of the room above the floor
CAP_MAX = 0.04                  # and at most this share of the balance. Approved by the user on 2026-12-13 at 10:10


def day_cap(balance, risk, morning, noon, floor=EVAL_FLOOR):
    """The daily cap on stop risk. balance in dollars, risk the plan's risk a trade as a share, morning the number of the day's
    trades before noon (each at full risk), noon the number of noon buys (each at NOON_BUY_RISK). Returns (cap in dollars,
    the share of full risk for each morning trade, the share of full risk for each noon buy). The noon buys are cut first;
    if the morning trades alone are over the cap, every trade of the day is cut by the same share and there is no noon buy."""
    if not balance or balance <= 0 or not risk:
        return 0.0, 0.0, 0.0
    cap = max(0.0, min(CAP_ROOM_SHARE * (balance - floor), CAP_MAX * balance))
    unit = balance * risk
    m, n = morning * unit, noon * unit * NOON_BUY_RISK
    if m > cap:
        return cap, cap / m, 0.0
    if m + n > cap:
        return cap, 1.0, NOON_BUY_RISK * (cap - m) / n if n else 0.0
    return cap, 1.0, NOON_BUY_RISK


BOND_LENGTH = 8.0               # a bond's price move in percent for a move of 1 point in the 10 year yield, the other way
BIG_GAP = 3.0                   # the month end trade needs stocks and bonds this many points apart over the month so far


def month_end_window(d):
    """True on the last three full sessions of the month, by the exchange calendar. The calendar knows the holidays from 2026 on;
    for earlier years the history files hold the month end trades as they were scored."""
    from . import market_calendar as cal
    return cal.is_full(d) and cal.full_left_in_month(d) <= 2


def month_end_gap(sp_last, sp_month_end, y_last, y_month_end):
    """Stocks less bonds over the month so far, in percent. Stocks: the S&P 500's last 16:00 close against its last close of the
    month before. Bonds: BOND_LENGTH times the fall of the 10 year Treasury yield over the same span."""
    stocks = 100.0 * (sp_last / sp_month_end - 1.0)
    bonds = -BOND_LENGTH * (y_last - y_month_end)
    return stocks - bonds


def month_end_play(gap):
    """The month end trade for a gap: sell the open (P2) when stocks have led by BIG_GAP points or more, because funds that hold
    stocks and bonds then have stocks to sell; buy the open (P1) when bonds have led by as much; otherwise None."""
    if gap is None or abs(gap) < BIG_GAP:
        return None
    return "P2" if gap > 0 else "P1"


def _nth_sunday(year, month, n):
    d = date(year, month, 1)
    d += timedelta(days=(6 - d.weekday()) % 7)
    return d + timedelta(days=7 * (n - 1))


def ny_offset_hours(utc_dt):
    """Hours to add to UTC for New York clock time. US rule since 2007: summer time from the second Sunday of March
    at 07:00 UTC to the first Sunday of November at 06:00 UTC."""
    y = utc_dt.year
    start = datetime(y, 3, 1, 7, tzinfo=timezone.utc).replace(day=_nth_sunday(y, 3, 2).day)
    end = datetime(y, 11, 1, 6, tzinfo=timezone.utc).replace(day=_nth_sunday(y, 11, 1).day)
    return -4 if start <= utc_dt < end else -5


def to_ny(utc_dt):
    """New York clock time, without a time zone attached."""
    return (utc_dt + timedelta(hours=ny_offset_hours(utc_dt))).replace(tzinfo=None)


def read_bars(path):
    """A 15 minute file from dukascopy-node: timestamp (milliseconds, UTC, the bar's open), open, high, low, close."""
    rows = {}
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", newline="") as f:
        for r in csv.DictReader(f):
            t0 = datetime.fromtimestamp(int(float(r["timestamp"])) / 1000, tz=timezone.utc)
            if t0 not in rows:
                rows[t0] = (float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]))
    return rows


def sign(x):
    return 1 if x > 0 else -1 if x < 0 else 0


class Index:
    """One index: its session grid, its day ATR and the result of every play on every session."""

    def __init__(self, name, bid, ask, fixed_spread=None):
        self.name = name
        times = sorted(bid)
        self.first_bar, self.last_bar = (times[0], times[-1]) if times else (None, None)
        # daily bars: a new day starts at 17:00 New York, by the bar's open time
        day_hi, day_lo, day_cl, order = {}, {}, {}, []
        for t0 in times:
            key = (to_ny(t0) + timedelta(hours=7)).date()
            o, h, l, c = bid[t0]
            if key not in day_hi:
                day_hi[key], day_lo[key] = h, l
                order.append(key)
            else:
                day_hi[key], day_lo[key] = max(day_hi[key], h), min(day_lo[key], l)
            day_cl[key] = c
        self.atr_prev, self.atr_after, atr, pc = {}, {}, None, None
        for n, key in enumerate(order):
            self.atr_prev[key] = atr if n >= 31 else None          # ATR(14) through the day before, empty for the first 30 daily bars
            tr = day_hi[key] - day_lo[key]
            if pc is not None:
                tr = max(tr, abs(day_hi[key] - pc), abs(day_lo[key] - pc))
            atr = tr if atr is None else atr + (tr - atr) / 14.0
            self.atr_after[key] = atr if n >= 30 else None
            pc = day_cl[key]
        self.daily_keys = order
        # the stretch reading on the continuous 15 minute series
        z, a15, pc, closes = {}, None, None, []
        for n, t0 in enumerate(times):
            o, h, l, c = bid[t0]
            tr = h - l if pc is None else max(h - l, abs(h - pc), abs(l - pc))
            a15 = tr if a15 is None else a15 + (tr - a15) / 14.0
            closes.append(c)
            pc = c
            z[t0] = (c - sum(closes[-20:]) / 20.0) / a15 if n >= 30 and a15 > 0 else None
        # the session grid: 15 minute closes from 08:00 to 16:00 New York
        self.grid = {}
        for t0 in times:
            end = to_ny(t0 + timedelta(minutes=15))
            mins = end.hour * 60 + end.minute
            if mins == 0:
                continue
            if 480 <= mins <= 960 and mins % 15 == 0:
                o, h, l, c = bid[t0]
                sp = (fixed_spread if fixed_spread is not None else ask[t0][3] - c) if t0 in ask else None
                self.grid.setdefault(end.date(), {})[(mins - 480) // 15] = (c, h, l, sp, z[t0])
        self.dates = sorted(self.grid)
        self._score()

    def sale(self, day):
        """The noon sale on one session: sell at the 12:00 close, stop 1 day ATR, out at 16:00. None when it cannot be scored."""
        A = self.atr_prev.get(day)
        if day not in self.grid or not A:
            return None
        return self.trade(day, S1200, -1, A)

    def open_at(self, day, s, d, A, upto):
        """True when a trade entered at slot s in direction d, with a stop of 1 day ATR, is still open at the close of slot upto.
        False when its stop was hit by then. None if a price is missing. It walks the bars the way trade does."""
        g = self.grid[day]
        if s not in g or upto not in g or g[s][3] is None:
            return None
        entry = g[s][0] + g[s][3] if d > 0 else g[s][0]
        stop = entry - d * A
        last_sp = None
        for k in range(0, upto + 1):
            if k in g and g[k][3] is not None:
                last_sp = g[k][3]
            if k <= s or k not in g:
                continue
            c, h, l, sp, _ = g[k]
            if d > 0 and l <= stop:
                return False
            if d < 0 and h + (last_sp if last_sp is not None else 0.0) >= stop:
                return False
        return True

    def noon_state(self, day, play):
        """Where the table's trade of the day stands at 12:00: "LONG" (a buy still open, or one opened at 12:00), "SHORT" (a sale
        still open, or one opened at 12:00), "FLAT" (stopped out by 12:00, or no trade) or "WAITING" (the play is the fade of
        the first stretch and no stretch has come by 12:00). None when 12:00 cannot be read."""
        A = self.atr_prev.get(day)
        g = self.grid.get(day)
        if not g or not A or S1200 not in g or g[S1200][3] is None:
            return None
        ent = self.entry_of(day, play) if play in PLAYS else None
        if ent is None:
            return "WAITING" if play == "P7" else "FLAT"
        d = ent[0]
        s = self.stretch.get(day) if play == "P7" else S1000 if play in ("P3", "P4") else S0930
        if s > S1200:
            return "WAITING"
        if s < S1200:
            still = self.open_at(day, s, d, A, S1200)
            if still is None:
                return None
            if not still:
                return "FLAT"
        return "LONG" if d > 0 else "SHORT"

    def noon_buy(self, day, play):
        """The noon buy on one session: buy at the 12:00 close unless the table's trade (play) is a sale still open, stop 1 day ATR,
        out at 16:00. Returns the R of a full unit (the plan takes NOON_BUY_RISK of it), "no" when the buy is not taken, and None
        when it cannot be scored."""
        st = self.noon_state(day, play)
        if st is None:
            return None
        if st == "SHORT":
            return "no"
        return self.trade(day, S1200, 1, self.atr_prev[day])

    def trade(self, day, s, d, A):
        """R of a trade entered at slot s in direction d, closed at 16:00, with a stop A points from the entry (A is the day ATR for the
        plan's trades, MONTH_END_STOP times it for the month end trade). R is in units of A. None if a fill price is missing."""
        g = self.grid[day]
        if s not in g or S1600 not in g or g[s][3] is None or g[S1600][3] is None:
            return None
        entry = g[s][0] + g[s][3] if d > 0 else g[s][0]
        stop = entry - d * A
        last_sp = None
        for k in range(0, 33):
            if k in g and g[k][3] is not None:
                last_sp = g[k][3]
            if k <= s or k not in g:
                continue
            c, h, l, sp, _ = g[k]
            if d > 0 and l <= stop:
                return (stop - entry) / A
            if d < 0 and h + (last_sp if last_sp is not None else 0.0) >= stop:
                return -(stop - entry) / A
        exit_px = g[S1600][0] if d > 0 else g[S1600][0] + g[S1600][3]
        return d * (exit_px - entry) / A

    def month_end_trade(self, day, play):
        """R of the month end trade: the open bought (P1) or sold (P2) at 09:30, stop MONTH_END_STOP day ATR, out at 16:00."""
        A = self.atr_prev.get(day)
        if not A or day not in self.grid:
            return None
        return self.trade(day, S0930, 1 if play == "P1" else -1, MONTH_END_STOP * A)

    def _score(self):
        self.res, self.valid, self.last16, self.state, self.stretch = {}, {}, {}, {}, {}
        last16 = None
        for day in self.dates:
            g, A = self.grid[day], self.atr_prev.get(day)
            r = [None] * 7
            self.last16[day] = last16
            if A is not None and A > 0 and S1600 in g:
                if S0930 in g:
                    r[0] = self.trade(day, S0930, 1, A)
                    r[1] = self.trade(day, S0930, -1, A)
                    if last16 is not None:
                        d5 = sign(g[S0930][0] - last16)
                        if d5 != 0:
                            r[4] = self.trade(day, S0930, d5, A)
                            r[5] = self.trade(day, S0930, -d5, A)
                if S0930 in g and S1000 in g:
                    d3 = sign(g[S1000][0] - g[S0930][0])
                    if d3 != 0:
                        r[2] = self.trade(day, S1000, d3, A)
                        r[3] = self.trade(day, S1000, -d3, A)
                for s in range(7, 29):
                    if s in g and g[s][4] is not None and abs(g[s][4]) > 2.0:
                        r[6] = self.trade(day, s, -sign(g[s][4]), A)
                        self.stretch[day] = s
                        break
            self.res[day] = r
            self.valid[day] = bool(A is not None and A > 0 and S0930 in g and S1000 in g and S1600 in g and r[0] is not None)
            if S1600 in g:
                last16 = g[S1600][0]
        self.last16_now = last16
        for n, day in enumerate(self.dates):
            self.state[day] = self.state_after(self.dates[n - 1]) if n > 0 else 2

    def state_after(self, prev_day):
        """The state of the session that follows prev_day: from prev_day's fade (P7) and follow (P3)."""
        r = self.res.get(prev_day, [None] * 7)
        l7, l3 = r[6] or 0.0, r[2] or 0.0
        return (2 if l7 > 0 else 0 if l7 < 0 else 1) * 2 + (1 if l3 > 0 else 0)

    def entry_of(self, day, play):
        """The side and the entry price the rule used for a play on a day: (1 or -1, price). None when the play had no trade.
        It reads the same slots and prices as _score and trade, and changes nothing."""
        g = self.grid.get(day)
        if not g or play not in PLAYS:
            return None
        s = self.stretch.get(day) if play == "P7" else S1000 if play in ("P3", "P4") else S0930
        if s is None or s not in g or g[s][3] is None:
            return None
        if play == "P1":
            d = 1
        elif play == "P2":
            d = -1
        elif play in ("P3", "P4"):
            if S0930 not in g:
                return None
            d = sign(g[S1000][0] - g[S0930][0]) * (1 if play == "P3" else -1)
        elif play in ("P5", "P6"):
            if self.last16.get(day) is None:
                return None
            d = sign(g[S0930][0] - self.last16[day]) * (1 if play == "P5" else -1)
        else:
            d = -sign(g[s][4])
        if d == 0:
            return None
        return d, (g[s][0] + g[s][3] if d > 0 else g[s][0])

    def atr_for(self, target):
        """The day ATR to use on the target day: ATR(14) through the daily bar that ended at 17:00 the day before."""
        if self.atr_prev.get(target) is not None:
            return self.atr_prev[target]
        done = [k for k in self.daily_keys if k < target]
        return self.atr_after.get(done[-1]) if done else None


def fit_tables(rows, before):
    """The table of one index: for each state, the play with the best average over all earlier days.
    rows: (date, state, [seven results, 0 when a play had no trade]) of valid days. before: the first day not used."""
    sums, cnt = [[0.0] * 7 for _ in range(6)], [0] * 6
    for d, st, r in rows:
        if d < before:
            cnt[st] += 1
            for j in range(7):
                sums[st][j] += r[j]
    table, avg = {}, {}
    for st in range(6):
        if cnt[st] >= 15:
            mu = [sums[st][j] / cnt[st] for j in range(7)]
            best = max(range(7), key=lambda j: (mu[j], -j))
            table[st] = PLAYS[best] if mu[best] > 0 else None
            avg[st] = dict(days=cnt[st], best_average_R=round(mu[best], 4))
        else:
            table[st], avg[st] = None, dict(days=cnt[st], best_average_R=None)
    return table, avg
