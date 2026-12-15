"""The private trade ledger: scores the trades the reader ticked on the daily page.

The daily page writes one row to trades.csv in the private ledger repository for each step the reader ticks.
Each morning the job clones that repository, scores every finished session that has no result yet, and pushes it back.
A trade is scored from the reader's own fill price, side, lots and stop, on the same 15 minute bid and ask prices the
engine uses: a buy is stopped when the bid low reaches the stop, a sell when the ask high reaches it, and anything
not stopped closes at 16:00 (a buy at the bid, a sell at the ask).

The log prints counts only. The results are published in docs/ledger.json and docs/ledger.html as percent of the starting
balance and R, with no dollars, sizes or notes, so any device can show them without a key. The dollar view is saved next to
trades.csv in the private repository, as summary.json and ledger_view.html, and a device with the ledger key reads it there.
"""
import argparse
import csv
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

from . import engine as E

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS = ["date", "index", "label", "play", "side", "lots", "fill", "stop_points", "dollars_per_point_1lot", "ticked_ny",
          "status", "fill_source", "entry", "exit", "exit_reason", "points", "dollars", "R", "scored_utc", "edited", "note"]
SLOT = {"P1": E.S0930, "P2": E.S0930, "P5": E.S0930, "P6": E.S0930, "P3": E.S1000, "P4": E.S1000, E.SALE: E.S1200, E.NOON_BUY: E.S1200}


def num(x):
    try:
        v = float(str(x).replace(",", "").replace("$", "").strip())
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def read(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return [dict(r) for r in csv.DictReader(f)]


def write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def entry_slot(ix, day, row):
    """The 15 minute slot the trade was entered at. Fade the first stretch uses the stretch the engine found,
    or the time the reader ticked the step when the engine found none."""
    if row["play"] in SLOT:
        return SLOT[row["play"]]
    if row["play"] == "P7":
        if day in ix.stretch:
            return ix.stretch[day]
        t = (row.get("ticked_ny") or "").strip()
        if len(t) >= 4 and ":" in t:
            hh, mm = t.split(":")[:2]
            s = (int(hh) * 60 + int(mm) - 480) // 15
            return min(max(s, 7), 28)
    return None


def score(ix, day, row):
    """Fills the result fields of one row. Returns True when the row was scored."""
    g = ix.grid.get(day)
    s = entry_slot(ix, day, row)
    d = 1 if row.get("side") == "buy" else -1 if row.get("side") == "sell" else 0
    if not g or s is None or d == 0 or s not in g or E.S1600 not in g or g[s][3] is None or g[E.S1600][3] is None:
        row["status"] = "no data" if g else "no session"
        return False
    stop_pts = num(row.get("stop_points")) or ix.atr_prev.get(day)
    if not stop_pts:
        row["status"] = "no data"
        return False
    fill = num(row.get("fill"))
    if fill is None:
        row["status"] = "no fill"           # never scored at the page's price: the reader types the fill or deletes the trade
        return False
    row["fill_source"] = "typed"
    stop = fill - d * stop_pts
    exit_px, reason, last_sp = None, "16:00 close", None
    for k in range(0, 33):
        if k in g and g[k][3] is not None:
            last_sp = g[k][3]
        if k <= s or k not in g:
            continue
        c, h, l, sp, _ = g[k]
        if d > 0 and l <= stop:
            exit_px, reason = stop, "stop"
            break
        if d < 0 and h + (last_sp or 0.0) >= stop:
            exit_px, reason = stop, "stop"
            break
    if exit_px is None:
        exit_px = g[E.S1600][0] if d > 0 else g[E.S1600][0] + g[E.S1600][3]
    pts = d * (exit_px - fill)
    lots = num(row.get("lots")) or 0.0
    pv = num(row.get("dollars_per_point_1lot")) or 1.0
    row.update(status="scored", entry=f"{fill:.2f}", exit=f"{exit_px:.2f}", exit_reason=reason, points=f"{pts:.2f}",
               dollars=f"{pts * pv * lots:.2f}", R=f"{pts / stop_pts:.4f}",
               scored_utc=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"))
    return True


def score_ledger(rows, idx, today):
    """Scores every trade row of a finished session that has no result yet. idx: index name to engine.Index."""
    counts = dict(scored=0, waiting=0, no_data=0, no_fill=0)
    for row in rows:
        if row.get("index") == "CLOSE":
            row["status"] = "step"
            continue
        if row.get("status") == "scored" or row.get("edited") == "yes":
            continue                        # scored already, or set by hand on the ledger page: never overwritten
        try:
            day = date.fromisoformat(row["date"])
        except (KeyError, ValueError):
            continue
        ix = idx.get(row.get("index"))
        if ix is None or day > today:
            counts["waiting"] += 1
            continue
        last = ix.dates[-1] if ix.dates else None
        if day not in ix.grid and (last is None or day > last):
            counts["waiting"] += 1
            continue
        if day == today and E.S1600 not in ix.grid.get(day, {}):
            counts["waiting"] += 1          # today's session has not closed yet in the price files
            continue
        if score(ix, day, row):
            counts["scored"] += 1
        elif row.get("status") == "no fill":
            counts["no_fill"] += 1
        else:
            counts["no_data"] += 1
    rows.sort(key=lambda r: (r.get("date", ""), r.get("ticked_ny", ""), r.get("index", "")))
    return counts


def start_balance(cfg, settings_path=None):
    """The starting balance: settings.json in the private ledger when it has one, otherwise the page's balance."""
    if settings_path and os.path.exists(settings_path):
        try:
            v = float(json.load(open(settings_path)).get("start_balance"))
            if v > 0:
                return v
        except (ValueError, TypeError, AttributeError, json.JSONDecodeError):
            pass
    return float(cfg.get("ledger_start_balance", cfg["balance"]))


def adjustment(settings_path=None):
    """Results before the ledger began, or a correction to match the platform: settings.json adjustment, in dollars."""
    if not settings_path or not os.path.exists(settings_path):
        return 0.0
    try:
        return num(json.load(open(settings_path)).get("adjustment")) or 0.0
    except (ValueError, OSError, AttributeError):
        return 0.0


def account(settings_path=None):
    """The account numbers the daily page uses for sizing, as saved from a connected device: risk a trade in percent and
    dollars a point for 1 lot of each index. Empty when none have been saved."""
    if not settings_path or not os.path.exists(settings_path):
        return {}
    try:
        st = json.load(open(settings_path))
    except (ValueError, OSError):
        return {}
    out = {}
    if num(st.get("risk_pct")):
        out["risk_pct"] = num(st.get("risk_pct"))
    pv = {k: num(v) for k, v in (st.get("pv") or {}).items() if num(v)}
    if pv:
        out["pv"] = pv
    return out


def publish(rows, cfg, out_dir, now_utc=None, settings_path=None, private_dir=None, calls=None, idx=None):
    """Writes the reader's results in two views.
    out_dir/ledger.json and out_dir/ledger.html are published: percent of the starting balance and R only.
    private_dir/summary.json and private_dir/ledger_view.html hold the dollars. They stay in the private ledger repository.
    calls: the rows of the page's call log, for the comparison with the rule. idx: the engine indexes, when the price files were read.
    Returns the full summary."""
    from . import ledger_page
    now_ny = E.to_ny(now_utc or datetime.now(timezone.utc))
    labels = {k: v["label"] for k, v in cfg["indexes"].items()}
    start, adj = start_balance(cfg, settings_path), adjustment(settings_path)
    s = ledger_page.summarize(rows, start, labels, now_ny, adj)
    s["account"] = account(settings_path)
    day_start, bal = {}, start + adj
    for d in s["days"]:
        day_start[d["date"]] = bal
        bal = d["balance"]
    s["versus"] = ledger_page.compare(rows, calls or [], idx, day_start, s["account"].get("risk_pct") or float(cfg["risk"]) * 100)
    pub = ledger_page.public_view(s)
    with open(os.path.join(out_dir, "ledger.json"), "w") as f:
        json.dump(pub, f, indent=1)
    ledger_page.write_ledger_page(pub, os.path.join(out_dir, "ledger.html"), labels)
    if private_dir:
        with open(os.path.join(private_dir, "summary.json"), "w") as f:
            json.dump(s, f, indent=1)
        with open(os.path.join(private_dir, "ledger_view.html"), "w") as f:
            f.write(ledger_page.private_fragment(s, labels))
    return s


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=None, help="the price files. Without them the ledger is published as it stands, without scoring")
    ap.add_argument("--ledger", required=True, help="path of trades.csv in the clone of the private ledger repository")
    ap.add_argument("--root", default=HERE)
    ap.add_argument("--publish", default=None, help="folder to write ledger.json and ledger.html to, normally docs")
    ap.add_argument("--settings", default=None, help="settings.json in the clone of the private ledger repository")
    ap.add_argument("--private", default=None, help="folder for the dollar view, summary.json and ledger_view.html. Default: the folder of the ledger file")
    ap.add_argument("--calls", default=None, help="the page's call log. Default: log/calls.csv under the root")
    a = ap.parse_args(argv)
    rows = read(a.ledger)
    cfg = json.load(open(os.path.join(a.root, "config.json")))
    idx = None
    if rows and a.data:
        idx = {}
        for name, c in cfg["indexes"].items():
            bid = E.read_bars(os.path.join(a.data, f"{name}_M15_bid.csv"))
            ask = E.read_bars(os.path.join(a.data, f"{name}_M15_ask.csv"))
            idx[name] = E.Index(name, bid, ask, c.get("spread"))
        today = E.to_ny(datetime.now(timezone.utc)).date()
        counts = score_ledger(rows, idx, today)
        write(a.ledger, rows)
        print(f"Ledger: {counts['scored']} trades scored, {counts['waiting']} waiting, {counts['no_data']} without prices, {counts['no_fill']} without a fill price.")
    else:
        print("Ledger: no trades yet." if not rows else "Ledger: published without scoring.")
    if a.publish:
        calls = read(a.calls or os.path.join(a.root, "log", "calls.csv"))
        s = publish(rows, cfg, a.publish, settings_path=a.settings, private_dir=a.private or os.path.dirname(os.path.abspath(a.ledger)), calls=calls, idx=idx)
        print(f"Ledger: results published in percent and R, {s['trades']} scored trades in total. The dollar view is saved in the private ledger.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
