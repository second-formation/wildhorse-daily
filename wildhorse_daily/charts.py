"""A small line chart drawn as inline SVG, with a hover layer. Standard library only."""
import math
from datetime import date

MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

CSS = """
.chart { position: relative; margin: 4px 0 6px; } .chart svg { display: block; width: 100%; height: auto; }
.c-grid { stroke: var(--line); stroke-width: 1; } .c-tick { fill: var(--soft); font-size: 12px; } .c-end { fill: var(--ink); font-size: 13px; font-weight: 600; }
.c-line { fill: none; stroke: var(--accent); stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
.c-dot { fill: var(--accent); stroke: var(--card); stroke-width: 2; } .c-hair { stroke: var(--soft); stroke-width: 1; }
.c-ref { stroke: var(--soft); stroke-width: 1.2; stroke-dasharray: 5 4; } .c-reft { fill: var(--soft); font-size: 11px; }
.c-tip { position: absolute; top: 0; left: 0; pointer-events: none; background: var(--ink); color: var(--bg); font-size: .78rem; padding: 3px 7px; border-radius: 6px; white-space: nowrap; visibility: hidden; }
"""

JS = """
function whChart(uid, pts) {
  var svg = document.getElementById(uid + '-svg'), hit = document.getElementById(uid + '-hit');
  var line = document.getElementById(uid + '-line'), dot = document.getElementById(uid + '-dot'), tip = document.getElementById(uid + '-tip');
  if (!svg || !hit) return;
  var months = ['January','February','March','April','May','June','July','August','September','October','November','December'];
  function show(ev) {
    var box = svg.getBoundingClientRect(), vb = svg.viewBox.baseVal, x = (ev.clientX - box.left) * vb.width / box.width, best = pts[0];
    for (var i = 1; i < pts.length; i++) if (Math.abs(pts[i][0] - x) < Math.abs(best[0] - x)) best = pts[i];
    line.setAttribute('x1', best[0]); line.setAttribute('x2', best[0]); dot.setAttribute('cx', best[0]); dot.setAttribute('cy', best[1]);
    line.setAttribute('visibility', 'visible'); dot.setAttribute('visibility', 'visible');
    var d = best[2].split('-');
    var unit = svg.getAttribute('data-unit') || '$', v = best[3], val;
    if (unit === 'R') val = (v < 0 ? 'a loss of ' : v > 0 ? 'a gain of ' : '') + Math.abs(v).toFixed(2) + 'R';
    else if (unit === '%') val = (v < 0 ? 'down ' : v > 0 ? 'up ' : '') + Math.abs(v).toFixed(2) + '%';
    else val = '$' + Math.round(v).toLocaleString('en-US');
    tip.textContent = Number(d[2]) + ' ' + months[Number(d[1]) - 1] + ' ' + d[0] + ': ' + val;
    tip.style.visibility = 'visible';
    var px = best[0] * box.width / vb.width, w = tip.offsetWidth;
    tip.style.left = Math.max(0, Math.min(box.width - w, px - w / 2)) + 'px';
  }
  function hide() { line.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); tip.style.visibility = 'hidden'; }
  hit.addEventListener('pointermove', show); hit.addEventListener('pointerdown', show); hit.addEventListener('pointerleave', hide);
}
"""


def nice_step(span, n=4):
    raw = span / n if span > 0 else 1.0
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def line_svg(points, uid, aria, refs=None, include=(), unit="$"):
    """points: [[iso date, value], ...] in date order. Returns (svg, hover points).
    refs: [(value, label, "above" or "below")] dashed reference lines. include: values the scale must cover.
    unit: "$" for dollars, "R" for results in R, "%" for percent."""
    W, H, L, R, T, B = 470, 210, 48, 72, 12, 26
    d0, d1 = date.fromisoformat(points[0][0]), date.fromisoformat(points[-1][0])
    span = max(1, (d1 - d0).days)
    vals = [v for _, v in points] + list(include) + [r[0] for r in (refs or [])]
    step = nice_step(max(vals) - min(vals))
    lo, hi = math.floor(min(vals) / step) * step, math.ceil(max(vals) / step) * step
    if hi == lo:
        hi = lo + step

    def X(d):
        return L + (W - L - R) * (date.fromisoformat(d) - d0).days / span

    def Y(v):
        return T + (H - T - B) * (1 - (v - lo) / (hi - lo))

    ticks, v = [], lo
    while v <= hi + 1e-9:
        ticks.append(v); v += step
    def money(v):
        if unit != "$":
            s = f"{abs(v):.2f}".rstrip("0").rstrip(".")
            return ("\u2212" if v < -1e-9 else "") + s + unit
        k = v / 1000
        return f"${k:.0f}k" if abs(k - round(k)) < 1e-9 else f"${k:.1f}k"

    def end_label(v):
        if unit == "$":
            return f"${v:,.0f}"
        return ("\u2212" if v < 0 else "+" if v > 0 else "") + f"{abs(v):.2f}" + unit
    grid = "".join(f"<line class='c-grid' x1='{L}' x2='{W - R}' y1='{Y(t):.1f}' y2='{Y(t):.1f}'/>"
                   f"<text class='c-tick' x='{L - 7}' y='{Y(t) + 4:.1f}' text-anchor='end'>{money(t)}</text>" for t in ticks)
    for rv, rl, side in (refs or []):
        grid += (f"<line class='c-ref' x1='{L}' x2='{W - R}' y1='{Y(rv):.1f}' y2='{Y(rv):.1f}'/>"
                 + (f"<text class='c-reft' x='{L + 6}' y='{Y(rv) + (13 if side == 'below' else -5):.1f}'>{rl}</text>" if rl else ""))
    months, y, m = [], d0.year, d0.month
    while (y, m) <= (d1.year, d1.month):
        first = date(y, m, 1)
        if d0 <= first <= d1:
            months.append(first)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    every = max(1, math.ceil(len(months) / 4))
    xt = "".join(f"<text class='c-tick' x='{X(f.isoformat()):.1f}' y='{H - 8}' text-anchor='middle'>{MON[f.month - 1]} {f.year}</text>" for f in months[::every]
                 if X(f.isoformat()) > L + 24 and X(f.isoformat()) < W - R - 24)
    if not xt:                      # a span with no month start inside it: name the first and the last day
        xt = (f"<text class='c-tick' x='{L}' y='{H - 8}' text-anchor='start'>{d0.day} {MON[d0.month - 1]}</text>"
              f"<text class='c-tick' x='{W - R}' y='{H - 8}' text-anchor='end'>{d1.day} {MON[d1.month - 1]} {d1.year}</text>")
    pts = [[round(X(d), 1), round(Y(v), 1), d, v] for d, v in points]
    path = "M" + " L".join(f"{p[0]},{p[1]}" for p in pts)
    ex, ey, _, ev = pts[-1]
    svg = (f"<svg id='{uid}-svg' viewBox='0 0 {W} {H}' role='img' aria-label='{aria}' data-unit='{unit}'>{grid}{xt}<path class='c-line' d='{path}'/>"
           f"<line id='{uid}-line' class='c-hair' x1='0' x2='0' y1='{T}' y2='{H - B}' visibility='hidden'/>"
           f"<circle id='{uid}-dot' class='c-dot' r='4' cx='0' cy='0' visibility='hidden'/>"
           f"<circle class='c-dot' r='4' cx='{ex}' cy='{ey}'/><text class='c-end' x='{ex + 8}' y='{ey + 4}'>{end_label(ev)}</text>"
           f"<rect id='{uid}-hit' x='{L}' y='{T}' width='{W - L - R}' height='{H - T - B}' fill='transparent'/></svg>")
    return svg, pts
