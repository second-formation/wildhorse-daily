"""The day's mood: an original cartoon horse in five moods, drawn as inline SVG.

The mood looks back. It is set by the total of the rule over the last five sessions and nothing else.
It is not a forecast: in the history, the day after the best mood was weaker than the day after the worst.
"""

CUTS = (-1.5, -0.25, 1.0, 2.5)            # total R of the last five sessions that separates the five moods
MOODS = [
    dict(key="head-down", name="Head down", feel="A rough five sessions."),
    dict(key="wary", name="Wary", feel="A soft five sessions."),
    dict(key="steady", name="Steady", feel="A flat five sessions."),
    dict(key="trotting", name="Trotting", feel="A good five sessions."),
    dict(key="charging", name="Charging", feel="A strong five sessions."),
]
# what the day after each mood did in the history, 2018 to 11 December 2026 (average R of the day, three indexes together)
AFTER = (0.118, 0.096, 0.072, 0.039, -0.090)

COAT, COAT_D, MANE, MUZZLE, BLAZE, INK = "#b9773c", "#9a5f2a", "#3a2313", "#ecd3b1", "#f8ecd9", "#1c1b19"
BG = ("#cdd5de", "#e4dcc8", "#dbe5d3", "#f4dfa9", "#f8c684")


def level(last5_R):
    return sum(1 for c in CUTS if last5_R >= c)


def _ear(x, rot, flip):
    s = -1 if flip else 1
    return (f"<g transform='translate({x} 31) rotate({rot}) scale({s} 1)'>"
            f"<path d='M-7 3 Q-12 -19 -1 -25 Q9 -17 8 2 Z' fill='{COAT}' stroke='{COAT_D}' stroke-width='1.5' stroke-linejoin='round'/>"
            f"<path d='M-3 0 Q-6 -13 -1 -18 Q4 -12 4 0 Z' fill='{MUZZLE}'/></g>")


def _eye(cx, mode, look=0.0):
    if mode == "happy":
        return f"<path d='M{cx - 6.5} 54 Q{cx} 45 {cx + 6.5} 54' fill='none' stroke='{INK}' stroke-width='3' stroke-linecap='round'/>"
    ry = 8.6 if mode == "wide" else 7.4
    out = f"<ellipse cx='{cx}' cy='52' rx='6.6' ry='{ry}' fill='#fff' stroke='{INK}' stroke-width='1.2'/>"
    py = 54.5 if mode == "low" else 51.5 if mode == "wide" else 52.5
    out += f"<circle cx='{cx + look}' cy='{py}' r='3.7' fill='{INK}'/><circle cx='{cx + look + 1.3}' cy='{py - 1.5}' r='1.25' fill='#fff'/>"
    if mode == "wide":
        out += f"<circle cx='{cx + look - 1.6}' cy='{py + 1.6}' r='.7' fill='#fff'/>"
    if mode == "low":                                   # a heavy lid over the top half
        out += (f"<path d='M{cx - 7.4} 52 Q{cx} 41 {cx + 7.4} 52 Q{cx} 49.5 {cx - 7.4} 52 Z' fill='{COAT}'/>"
                f"<path d='M{cx - 7} 52 Q{cx} 49.5 {cx + 7} 52' fill='none' stroke='{INK}' stroke-width='1.6' stroke-linecap='round'/>")
    return out


def _brow(x1, y1, x2, y2):
    return f"<path d='M{x1} {y1} L{x2} {y2}' stroke='{MANE}' stroke-width='2.6' stroke-linecap='round'/>"


def svg(lv, size=96, title=None):
    lv = max(0, min(4, int(lv)))
    m = MOODS[lv]
    tilt = ("translate(0 6) rotate(7 60 70)", "rotate(3 60 70)", "", "rotate(-2 60 70)", "translate(-1 -1) rotate(-6 60 70)")[lv]
    ears = ((-62, 62), (-6, 40), (-4, 4), (4, -4), (12, -12))[lv]
    eyes = {0: _eye(47, "low") + _eye(73, "low"), 1: _eye(47, "open", -2.2) + _eye(73, "open", -2.2), 2: _eye(47, "open") + _eye(73, "open"),
            3: _eye(47, "happy") + _eye(73, "happy"), 4: _eye(47, "wide") + _eye(73, "wide")}[lv]
    brows = {0: _brow(40, 42.5, 52, 39.5) + _brow(80, 42.5, 68, 39.5), 1: _brow(40, 41.5, 52, 38) + _brow(80, 41.5, 68, 38), 2: "",
             3: "", 4: _brow(40, 38, 53, 41.5) + _brow(80, 38, 67, 41.5)}[lv]
    mouth = {
        0: f"<path d='M53 96 Q60 91 67 96' fill='none' stroke='{INK}' stroke-width='2.4' stroke-linecap='round'/>",
        1: f"<path d='M51 94 Q55 91 59 94 T67 94' fill='none' stroke='{INK}' stroke-width='2.4' stroke-linecap='round'/>",
        2: f"<path d='M53 93 Q60 96.5 67 93' fill='none' stroke='{INK}' stroke-width='2.4' stroke-linecap='round'/>",
        3: f"<path d='M50 91 Q60 101 70 91' fill='none' stroke='{INK}' stroke-width='2.6' stroke-linecap='round'/>",
        4: (f"<path d='M48 90 Q60 106 72 90 Z' fill='#5c2a1c' stroke='{INK}' stroke-width='1.6' stroke-linejoin='round'/>"
            f"<path d='M51.5 91.2 Q60 94.5 68.5 91.2 L67 94.6 Q60 97.5 53 94.6 Z' fill='#fff'/>"),
    }[lv]
    blush = (f"<ellipse cx='41' cy='63' rx='4.6' ry='2.8' fill='#e58f6c' opacity='.6'/><ellipse cx='79' cy='63' rx='4.6' ry='2.8' fill='#e58f6c' opacity='.6'/>"
             if lv >= 3 else "")
    # the mane: a forelock between the ears and a fall down one side. It lifts as the mood lifts
    fore = {0: "M47 31 Q50 17 60 16 Q71 18 73 31 Q70 44 64 50 Q63 38 58 46 Q56 36 50 41 Q48 36 47 31 Z",
            1: "M48 30 Q51 15 61 14 Q72 17 72 31 Q68 36 64 40 Q62 31 57 38 Q54 30 48 30 Z",
            2: "M48 30 Q51 14 61 13 Q72 16 72 31 Q67 27 63 36 Q60 27 56 34 Q53 27 48 30 Z",
            3: "M48 30 Q50 12 62 11 Q74 15 72 31 Q67 25 63 33 Q60 24 56 31 Q53 25 48 30 Z",
            4: "M48 30 Q46 10 60 8 Q66 2 76 6 Q70 9 73 14 Q80 14 84 20 Q76 19 72 31 Q67 24 63 32 Q60 23 56 30 Q53 24 48 30 Z"}[lv]
    side = {0: "M80 34 Q92 48 90 70 Q92 90 84 110 L74 110 Q82 88 80 70 Q82 52 76 40 Z",
            1: "M80 32 Q93 46 91 66 Q95 86 88 106 L76 108 Q84 86 81 68 Q83 50 76 38 Z",
            2: "M80 31 Q94 44 92 64 Q96 84 90 104 L77 108 Q85 86 82 66 Q84 48 76 37 Z",
            3: "M80 30 Q96 40 96 60 Q102 78 98 98 Q92 86 90 100 Q86 88 80 104 Q86 84 82 64 Q84 46 76 36 Z",
            4: "M80 29 Q98 30 106 46 Q100 44 104 58 Q114 66 112 82 Q104 72 104 88 Q96 76 92 92 Q90 78 82 84 Q88 66 82 52 Q84 40 76 35 Z"}[lv]
    extra = ""
    if lv == 4:
        extra = (f"<g stroke='{COAT_D}' stroke-width='2.6' stroke-linecap='round'><path d='M6 50 H20'/><path d='M3 62 H16'/><path d='M8 74 H21'/></g>"
                 "<path d='M100 14 l2.4 6 6 2.4 -6 2.4 -2.4 6 -2.4 -6 -6 -2.4 6 -2.4 z' fill='#fff'/>")
    if lv == 1:
        extra = "<path d='M94 40 Q99 49 94 52 Q89 49 94 40 Z' fill='#8ec5e8' stroke='#5a9cc4' stroke-width='1'/>"
    if lv == 0:
        extra = (f"<g fill='none' stroke='{COAT_D}' stroke-width='2' stroke-linecap='round' opacity='.75'>"
                 "<path d='M16 30 q4 -4 8 0 t8 0'/><path d='M12 40 q4 -4 8 0 t8 0'/></g>")
    label = title or f"Mood: {m['name']}"
    return (f"<svg class='mood-svg' viewBox='0 0 120 120' width='{size}' height='{size}' role='img' aria-label='{label}'>"
            f"<defs><clipPath id='mood-clip-{lv}'><circle cx='60' cy='60' r='57'/></clipPath></defs>"
            f"<circle cx='60' cy='60' r='57' fill='{BG[lv]}'/><g clip-path='url(#mood-clip-{lv})'>{extra}<g transform='{tilt}'>"
            f"<path d='M38 124 Q40 96 46 84 H74 Q80 96 82 124 Z' fill='{COAT_D}'/>"
            f"<path d='{side}' fill='{MANE}'/>"
            f"{_ear(44, ears[0], False)}{_ear(76, ears[1], True)}"
            f"<ellipse cx='60' cy='55' rx='26' ry='30' fill='{COAT}' stroke='{COAT_D}' stroke-width='1.5'/>"
            f"<path d='M56 30 Q60 25 64 30 L63.2 71 Q60 75 56.8 71 Z' fill='{BLAZE}'/>"
            f"<ellipse cx='60' cy='86' rx='19.5' ry='15.5' fill='{MUZZLE}' stroke='{COAT_D}' stroke-width='1.5'/>"
            f"<ellipse cx='53' cy='82.5' rx='2.1' ry='3' fill='{MANE}' transform='rotate(14 53 82.5)'/><ellipse cx='67' cy='82.5' rx='2.1' ry='3' fill='{MANE}' transform='rotate(-14 67 82.5)'/>"
            f"{blush}{eyes}{brows}{mouth}<path d='{fore}' fill='{MANE}'/></g></g>"
            f"<circle cx='60' cy='60' r='57' fill='none' stroke='{COAT_D}' stroke-width='2'/></svg>")


def describe(last5_R):
    """The mood for a total of the last five sessions: level, name and the sentence shown beside the picture."""
    lv = level(last5_R)
    m = MOODS[lv]
    total = f"made {last5_R:.1f}R" if last5_R >= 0.05 else f"lost {abs(last5_R):.1f}R" if last5_R <= -0.05 else "came out flat"
    return dict(level=lv, key=m["key"], name=m["name"], last5_R=round(last5_R, 2), text=f"{m['feel']} The rule {total} over them.")
