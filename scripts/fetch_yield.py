"""Adds the latest 10 year Treasury yields to history/DGS10.csv. Standard library only.

The month end trade measures stocks against bonds over the month so far, and the bond side is read from this yield.
Sources, tried in order:
  1. the US Treasury's daily par yield curve feed (XML), last month and this month
  2. the US Treasury's yearly CSV of the same rates
  3. the DGS10 series of the Federal Reserve Bank of St. Louis: the same figures, posted a day later
A source that fails or returns nothing readable is skipped. The Treasury's figures replace what is in the file; the third
source only fills days the file does not have. If no source works the file is left as it is, and the daily page says
the yield is old on the days it matters.

    python scripts/fetch_yield.py
"""
import csv, io, os, re, sys, urllib.request
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(HERE, "history", "DGS10.csv")
BASE = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (wildhorse-daily; yield fetch)", "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def sane(d, v, today):
    return date(2014, 1, 1) <= d <= today and 0.0 < v < 25.0


def parse_treasury_xml(text, today):
    """{date: yield} from the Treasury's XML feed: one m:properties block a day, with d:NEW_DATE and d:BC_10YEAR."""
    out = {}
    for block in text.split("<m:properties>")[1:]:
        a = re.search(r"<d:NEW_DATE[^>]*>(\d{4}-\d{2}-\d{2})", block)
        b = re.search(r"<d:BC_10YEAR[^>]*>([0-9.]+)<", block)
        if a and b:
            d, v = date.fromisoformat(a.group(1)), float(b.group(1))
            if sane(d, v, today):
                out[d] = v
    return out


def parse_treasury_csv(text, today):
    """{date: yield} from the Treasury's CSV: a Date column (month/day/year) and a "10 Yr" column."""
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        try:
            d, v = datetime.strptime(r["Date"].strip(), "%m/%d/%Y").date(), float(r["10 Yr"])
        except (KeyError, ValueError, AttributeError):
            continue
        if sane(d, v, today):
            out[d] = v
    return out


def parse_fred_csv(text, today):
    """{date: yield} from the St. Louis Fed's CSV: observation_date (or DATE) and DGS10; a day with no figure holds a dot."""
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        try:
            d, v = date.fromisoformat((r.get("observation_date") or r.get("DATE") or "").strip()), float(r["DGS10"])
        except (KeyError, ValueError):
            continue
        if sane(d, v, today):
            out[d] = v
    return out


def load(path=PATH):
    out = {}
    if os.path.exists(path):
        for r in csv.DictReader(open(path, newline="")):
            try:
                out[date.fromisoformat(r["date"])] = float(r["yield"])
            except (KeyError, ValueError):
                continue
    return out


def save(rows, path=PATH):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "yield"])
        for d in sorted(rows):
            w.writerow([d.isoformat(), f"{rows[d]:g}"])


def main():
    today = date.today()
    have = load()
    before = dict(have)
    last_month = (today.replace(day=1) - timedelta(days=1))
    treasury = {}
    for ym in (last_month.strftime("%Y%m"), today.strftime("%Y%m")):
        try:
            got = parse_treasury_xml(get(f"{BASE}/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value_month={ym}"), today)
            print(f"Treasury feed {ym}: {len(got)} days")
            treasury.update(got)
        except Exception as e:                                     # a source that fails is skipped
            print(f"Treasury feed {ym}: failed ({type(e).__name__})")
    if not any(d >= last_month.replace(day=1) for d in treasury):
        for y in sorted({last_month.year, today.year}):
            try:
                got = parse_treasury_csv(get(f"{BASE}/daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv"), today)
                print(f"Treasury CSV {y}: {len(got)} days")
                treasury.update(got)
            except Exception as e:
                print(f"Treasury CSV {y}: failed ({type(e).__name__})")
    have.update(treasury)
    try:
        got = parse_fred_csv(get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10&cosd={(today - timedelta(days=70)).isoformat()}"), today)
        print(f"St. Louis Fed: {len(got)} days")
        for d, v in got.items():
            have.setdefault(d, v)
    except Exception as e:
        print(f"St. Louis Fed: failed ({type(e).__name__})")
    new = sorted(d for d in have if d not in before)
    changed = sorted(d for d in before if have[d] != before[d])
    if new or changed:
        save(have)
    last = max(have) if have else None
    print(f"10 year yield file: {len(new)} new days, {len(changed)} revised, last day {last}" + (f", {have[last]:g}%" if last else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
