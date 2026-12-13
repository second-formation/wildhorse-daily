"""The New York Stock Exchange calendar the page uses: full sessions, short sessions and holidays.

Source: the holiday table and the early close notes on nyse.com/trade/hours-calendars, read on 12 December 2026.
The exchange publishes about three years ahead. LAST is the last day this file covers. After it, add the next years here.
The rule trades full sessions only: a short session closes at 13:00 New York and has no 16:00 close.
Standard library only.
"""
from datetime import date, timedelta

HOLIDAYS = {
    "2026-01-01": "New Year's Day", "2026-01-19": "Martin Luther King, Jr. Day", "2026-02-16": "Washington's Birthday",
    "2026-04-03": "Good Friday", "2026-05-25": "Memorial Day", "2026-06-19": "Juneteenth", "2026-07-03": "Independence Day, observed",
    "2026-09-07": "Labor Day", "2026-11-26": "Thanksgiving Day", "2026-12-25": "Christmas Day",
    "2027-01-01": "New Year's Day", "2027-01-18": "Martin Luther King, Jr. Day", "2027-02-15": "Washington's Birthday",
    "2027-03-26": "Good Friday", "2027-05-31": "Memorial Day", "2027-06-18": "Juneteenth, observed", "2027-07-05": "Independence Day, observed",
    "2027-09-06": "Labor Day", "2027-11-25": "Thanksgiving Day", "2027-12-24": "Christmas Day, observed",
    "2028-01-17": "Martin Luther King, Jr. Day", "2028-02-21": "Washington's Birthday", "2028-04-14": "Good Friday",
    "2028-05-29": "Memorial Day", "2028-06-19": "Juneteenth", "2028-07-04": "Independence Day", "2028-09-04": "Labor Day",
    "2028-11-23": "Thanksgiving Day", "2028-12-25": "Christmas Day",
}
# Sessions that close early, at 13:00 New York.
SHORT = {
    "2026-11-27": "the day after Thanksgiving", "2026-12-24": "Christmas Eve", "2027-11-26": "the day after Thanksgiving",
    "2028-07-03": "the day before Independence Day", "2028-11-24": "the day after Thanksgiving",
}
FIRST, LAST = date(2026, 1, 1), date(2028, 12, 31)


def kind(d):
    """'weekend', 'holiday', 'short' or 'full'. Outside the years this file covers, every weekday counts as full."""
    if d.weekday() >= 5:
        return "weekend"
    iso = d.isoformat()
    if iso in HOLIDAYS:
        return "holiday"
    if iso in SHORT:
        return "short"
    return "full"


def name(d):
    """The name of a holiday or of a short session, or an empty string."""
    return HOLIDAYS.get(d.isoformat()) or SHORT.get(d.isoformat()) or ""


def is_full(d):
    return kind(d) == "full"


def next_full(d):
    """The first full session after d."""
    d += timedelta(days=1)
    while not is_full(d):
        d += timedelta(days=1)
    return d


def last_full_on_or_before(d):
    while not is_full(d):
        d -= timedelta(days=1)
    return d


def covered(d):
    return FIRST <= d <= LAST


def full_left_in_month(d):
    """How many full sessions come after d in d's own month."""
    n, x = 0, d + timedelta(days=1)
    while x.month == d.month:
        if is_full(x):
            n += 1
        x += timedelta(days=1)
    return n


def for_page(around):
    """The part of the calendar the page needs, as plain data: the closures from a month before `around` on."""
    start = (around - timedelta(days=31)).isoformat()
    return dict(holidays={k: v for k, v in sorted(HOLIDAYS.items()) if k >= start},
                short={k: v for k, v in sorted(SHORT.items()) if k >= start}, last=LAST.isoformat())
