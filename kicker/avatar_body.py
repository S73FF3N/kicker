"""Avatar body and outfit: everything below the neck.

``figure(add, c, skin)`` draws the whole body for the full figure (before the
neck and head), ``shoulders(add, c, skin)`` the chosen top on the shoulders of
the round portrait. ``c`` is a cleaned avatar config (see :mod:`avatar`).
All values are fixed here, so the markup is safe to embed; the SVG uses no ids.
"""

NEON = "#39ff14"
NEON_DARK = "#2ed60f"
OUTLINE = 'stroke="#000" stroke-opacity=".18" stroke-width=".7" stroke-linejoin="round"'
SHADE = '<path d="{}" fill="none" stroke="#000" stroke-opacity=".16" stroke-width=".9" stroke-linecap="round"/>'


def logo(cx, cy, width, colour):
    """The noxt! lettering, centred at (cx, cy)."""
    s = width / 36
    return (f'<g transform="translate({cx - width / 2:.2f} {cy - 5.5 * s:.2f}) scale({s:.3f})" fill="none" '
            f'stroke="{colour}" stroke-width="2.1">'
            '<path d="M1 11V6.5A3.2 3.2 0 0 1 7.4 6.5V11"/><circle cx="13.6" cy="7.1" r="3.4"/>'
            '<path d="M18.8 3.6L25 11M25 3.6L18.8 11M28.6 .8V8.6Q28.6 11 31 11M26.8 4H31M34.6 0V7.6"/>'
            f'<circle cx="34.6" cy="10.4" r="1.15" fill="{colour}" stroke="none"/></g>')


def _f(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def _poly(points, fill, extra=""):
    pts = " ".join(f"{_f(x)},{_f(y)}" for x, y in points)
    return f'<polygon points="{pts}" fill="{fill}"{extra}/>'


# ---------------------------------------------------------------- geometry

class Shape:
    """Body measurements for one build (front view, viewBox units)."""

    def __init__(self, belly):
        self.belly = belly
        self.legs = ((36.5, 47.5), (52.5, 63.5)) if belly else ((38, 48), (52, 62))
        self.waist = (32, 68) if belly else (34, 66)
        self.hem = 142 if belly else 136  # lowest point of an untucked top
        # left edge of the torso from the shoulder down, as (x, y)
        edge = [(31, 77), (29.3, 79.5), (28.8, 84), (30.3, 89)]
        if belly:
            edge.append((31, 93))
            for i in range(1, 9):  # quadratic bulge (31,93) -> (33,133), control (17,117)
                t = i / 8
                edge.append(((1 - t) ** 2 * 31 + 2 * (1 - t) * t * 17 + t * t * 33,
                             (1 - t) ** 2 * 93 + 2 * (1 - t) * t * 117 + t * t * 133))
        else:
            edge += [(32, 92), (33, 112), (34, 133)]
        self.edge = edge
        # arms: shoulder and hand (left side; the right one is mirrored)
        self.shoulder = (30, 81) if belly else (30.5, 81)
        self.hand = (15, 127) if belly else (22, 127)

    def xl(self, y):
        """Left edge of the torso at height y."""
        e = self.edge
        if y <= e[0][1]:
            return e[0][0]
        for (x0, y0), (x1, y1) in zip(e, e[1:]):
            if y0 <= y <= y1:
                return x0 + (x1 - x0) * (y - y0) / (y1 - y0) if y1 > y0 else x0
        return e[-1][0]

    def torso(self, neckline=True):
        left = " ".join(f"L{_f(x)} {_f(y)}" for x, y in self.edge)
        right = " ".join(f"L{_f(100 - x)} {_f(y)}" for x, y in reversed(self.edge[:-1]))
        bx = self.edge[-1][0]
        neck = "Q50 79 42 74Z" if neckline else "Z"
        return f"M42 74{left}Q50 {self.hem} {_f(100 - bx)} {_f(self.edge[-1][1])}{right}L58 74{neck}"

    def band(self, y0, y1, fill, extra=""):
        """A horizontal band across the torso between y0 and y1."""
        a, b = self.xl(y0), self.xl(y1)
        return _poly([(a, y0), (b, y1), (100 - b, y1), (100 - a, y0)], fill, extra)

    def arm_point(self, t, right=False):
        (sx, sy), (hx, hy) = self.shoulder, self.hand
        x, y = sx + (hx - sx) * t, sy + (hy - sy) * t
        return (100 - x, y) if right else (x, y)

    def leg_quads(self, y_end, flare):
        """Each trouser leg as a quadrilateral (for patterns): left, right."""
        w0, w1 = self.waist
        l0, r1 = self.legs[0][0] - flare, self.legs[1][1] + flare
        return ([(w0, 128), (50, 128), (48.5, y_end), (l0, y_end)],
                [(50, 128), (w1, 128), (r1, y_end), (51.5, y_end)])

    def trousers(self, y_end, flare):
        w0, w1 = self.waist
        l0, r1 = self.legs[0][0] - flare, self.legs[1][1] + flare
        return f"M{w0} 126H{w1}L{_f(r1)} {y_end}H51.5L50 141L48.5 {y_end}H{_f(l0)}Z"

    def feet(self):
        """(leg x0, leg x1, foot centre, outward direction) for both feet."""
        for x0, x1 in self.legs:
            out = -1 if x0 < 50 else 1
            yield x0, x1, (x0 + x1) / 2 + out * 1.5, out


def _lerp(p, q, t):
    return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)


def _quad_lines(quad, fractions, colour, width, opacity=1):
    """Lines running down a quadrilateral at the given fractions of its width."""
    tl, tr, br, bl = quad
    out = []
    for f in fractions:
        (x0, y0), (x1, y1) = _lerp(tl, tr, f), _lerp(bl, br, f)
        out.append(f"M{_f(x0)} {_f(y0)}L{_f(x1)} {_f(y1)}")
    return (f'<path d="{"".join(out)}" stroke="{colour}" stroke-width="{width}" stroke-opacity="{opacity}"/>'
            if out else "")


def _quad_bands(quad, rows, colour, opacity=1):
    """Horizontal bands across a quadrilateral, rows = [(t0, t1), ...] of its height."""
    tl, tr, br, bl = quad
    out = []
    for t0, t1 in rows:
        out.append(_poly([_lerp(tl, bl, t0), _lerp(tr, br, t0), _lerp(tr, br, t1), _lerp(tl, bl, t1)], colour,
                         f' fill-opacity="{opacity}"' if opacity != 1 else ""))
    return "".join(out)


# ---------------------------------------------------------------- arms

def _arm(add, s, skin, right=False):
    (sx, sy), (hx, hy) = s.arm_point(0, right), s.arm_point(1, right)
    add(f'<path d="M{_f(sx)} {_f(sy)}L{_f(hx)} {_f(hy)}" stroke="{skin}" stroke-width="8" stroke-linecap="round"/>')
    add(f'<circle cx="{_f(hx)}" cy="{_f(hy + 1.5)}" r="4.6" fill="{skin}"/>')
    add(SHADE.format(f"M{_f(hx - 2.6)} {_f(hy + 3.6)}Q{_f(hx)} {_f(hy + 5.4)} {_f(hx + 2.6)} {_f(hy + 3.6)}"))


def _sleeves(add, s, colour, long=False, cuff=None):
    """Short or long sleeves over both arms."""
    for right in (False, True):
        a = s.arm_point(-0.04, right)
        b = s.arm_point(0.9 if long else 0.33, right)
        add(f'<path d="M{_f(a[0])} {_f(a[1])}L{_f(b[0])} {_f(b[1])}" stroke="{colour}" '
            f'stroke-width="{9.6 if long else 10.6}" stroke-linecap="round"/>')
        if cuff:
            c0, c1 = s.arm_point(0.84 if long else 0.27, right), s.arm_point(0.9 if long else 0.33, right)
            add(f'<path d="M{_f(c0[0])} {_f(c0[1])}L{_f(c1[0])} {_f(c1[1])}" stroke="{cuff}" '
                f'stroke-width="{9.8 if long else 10.8}"/>')


# ---------------------------------------------------------------- tops

def _fabric(add, s, colour, neckline=True):
    add(f'<path d="{s.torso(neckline)}" fill="{colour}" {OUTLINE}/>')


def _skin_details(add, s, skin):
    """Chest, abs or belly for the tops that show skin."""
    if s.belly:  # the belly hangs over the waistband
        add(f'<path d="{s.torso(neckline=False)}" fill="{skin}"/>')
        add(SHADE.format("M37 100Q42 104 48 101M52 101Q58 104 63 100M34 117Q50 127 66 117"))
        add('<ellipse cx="50" cy="124" rx="1.3" ry="1.8" fill="#000" fill-opacity=".25"/>')
    else:
        add(SHADE.format("M36 101Q42 105 49 102M51 102Q58 105 64 101M50 106V126M43.5 110.5H48M52 110.5H56.5"
                         "M44 116.5H48M52 116.5H56M44.5 122.5H48M52 122.5H55.5"))
        add('<ellipse cx="50" cy="129" rx="1" ry="1.4" fill="#000" fill-opacity=".25"/>')


def _flower(cx, cy, r, colour):
    petals = "".join(
        f'<circle cx="{_f(cx + dx * r)}" cy="{_f(cy + dy * r)}" r="{_f(r * 0.62)}"/>'
        for dx, dy in ((0, -1), (0.95, -0.31), (0.59, 0.81), (-0.59, 0.81), (-0.95, -0.31)))
    return f'<g fill="{colour}">{petals}</g><circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r * 0.45)}" fill="#facc15"/>'


def _number_text(x, y, size, n, colour):
    return (f'<text x="{x}" y="{y}" font-family="Arial, Helvetica, sans-serif" font-size="{size}" font-weight="900" '
            f'text-anchor="middle" fill="{colour}">{int(n)}</text>')


def _top(add, s, c, skin):
    top = c["top"]
    if top == "noxt_shirt":
        _fabric(add, s, NEON)
        _sleeves(add, s, NEON)
        add(f'<path d="M42 74Q50 80 58 74" fill="none" stroke="{NEON_DARK}" stroke-width="2.2"/>')
        if s.belly:  # the shirt stretches over the belly
            add(SHADE.format("M37 118Q50 128 63 118M41 125Q50 131 59 125"))
        add(logo(50, 99 if s.belly else 97, 20 if s.belly else 18, "#111"))
    elif top == "shirtless":
        _skin_details(add, s, skin)
    elif top == "bikini":
        _skin_details(add, s, skin)
        pink, dark = "#ec4899", "#be185d"
        add(f'<path d="M43 95.5L44 76M57 95.5L56 76" stroke="{pink}" stroke-width="1.2"/>')
        add(f'<path d="M{_f(s.xl(105))} 105.2H{_f(100 - s.xl(105))}" stroke="{pink}" stroke-width="1.3"/>')
        add(f'<path d="M36.5 106Q38.5 98 43 95.5Q47.5 99 49.2 105.4Q43 107.5 36.5 106Z'
            f'M63.5 106Q61.5 98 57 95.5Q52.5 99 50.8 105.4Q57 107.5 63.5 106Z" fill="{pink}" stroke="{dark}" '
            'stroke-width=".7"/>')
        add('<g fill="#fff" fill-opacity=".8"><circle cx="41" cy="102" r=".8"/><circle cx="45" cy="100" r=".7"/>'
            '<circle cx="59" cy="102" r=".8"/><circle cx="55" cy="100" r=".7"/></g>')
    elif top == "stripes":
        _fabric(add, s, "#f8fafc")
        add("".join(s.band(y, y + 2.6, "#1e3a8a") for y in range(84, 130, 6)))
        _sleeves(add, s, "#f8fafc", cuff="#1e3a8a")
        add('<path d="M42 74Q50 80 58 74" fill="none" stroke="#1e3a8a" stroke-width="2"/>')
    elif top == "office":
        _fabric(add, s, "#dbeafe")
        _sleeves(add, s, "#dbeafe", long=True, cuff="#fff")
        add(SHADE.format("M58 92H64"))
        add('<path d="M42 74L45.5 83L50 77ZM58 74L54.5 83L50 77Z" fill="#fff" stroke="#94a3b8" stroke-width=".6"/>')
        add('<path d="M48.4 77H51.6L52.6 80.4L51.2 82L53.2 110L50 114L46.8 110L48.8 82L47.4 80.4Z" fill="#dc2626" '
            'stroke="#991b1b" stroke-width=".6"/>')
        add('<path d="M47.6 92L52.4 89M47.4 100L52.8 97M47.2 108L52.8 105" stroke="#991b1b" stroke-width=".8"/>')
    elif top == "hawaii":
        _fabric(add, s, "#0891b2")
        _sleeves(add, s, "#0891b2")
        add(f'<path d="M43 74.5L50 90L57 74.5Q50 78 43 74.5Z" fill="{skin}"/>')
        add('<path d="M43 74.5L46 87L50 90M57 74.5L54 87L50 90" fill="none" stroke="#0e7490" stroke-width="1.2"/>')
        add(SHADE.format(f"M50 90V{s.hem - 4}"))
        spots = ((39, 99, "#f472b6"), (60, 97, "#fde047"), (44, 114, "#fde047"), (58, 120, "#f472b6"),
                 (38, 125, "#fff"), (53, 105, "#fff"))
        for x, y, col in spots:
            add(_flower(x, y, 2.4, col))
        add('<path d="M47 120q2-3 4 0M35.5 110q2-3 4 0M61.5 110q2-3 4 0" fill="none" stroke="#16a34a" stroke-width="1.6"/>')
        for right in (False, True):
            x, y = s.arm_point(0.17, right)
            add(_flower(x, y, 1.8, "#fde047"))
    elif top == "jersey":
        _fabric(add, s, "#111")
        _sleeves(add, s, "#111", cuff=NEON)
        add(f'<path d="M42 74L50 83L58 74" fill="none" stroke="{NEON}" stroke-width="2.2" stroke-linejoin="round"/>')
        side = " ".join(f"{'M' if i == 0 else 'L'}{_f(x + 1.8)} {_f(y)}" for i, (x, y) in enumerate(s.edge[3:]))
        add(f'<path d="{side}" fill="none" stroke="{NEON}" stroke-width="1.4"/>')
        add(f'<g transform="translate(100 0) scale(-1 1)"><path d="{side}" fill="none" stroke="{NEON}" stroke-width="1.4"/></g>')
        add(logo(41, 89, 9, "#fff"))
        add(_number_text(50, 117 if s.belly else 115, 19, c["number"], NEON))
    elif top == "hoodie":
        _fabric(add, s, "#1c1c1c")
        _sleeves(add, s, "#1c1c1c", long=True, cuff="#2a2a2a")
        add('<path d="M37.5 77Q50 93 62.5 77" fill="none" stroke="#2f2f2f" stroke-width="5" stroke-linecap="round"/>')
        add('<path d="M46.5 84.5L45.6 96M53.5 84.5L54.4 96" stroke="#e5e7eb" stroke-width="1"/>'
            '<circle cx="45.6" cy="96.6" r=".9" fill="#e5e7eb"/><circle cx="54.4" cy="96.6" r=".9" fill="#e5e7eb"/>')
        py = 118 if s.belly else 114
        add(f'<path d="M38 {py}H62L59.5 {py + 13}H40.5Z" fill="#000" fill-opacity=".25" stroke="#333" stroke-width=".7"/>')
        add(logo(50, 104 if s.belly else 103, 16, "#fff"))
    elif top == "goalie":
        _fabric(add, s, "#facc15")
        _sleeves(add, s, "#facc15", long=True, cuff="#111")
        for right in (False, True):
            x, y = s.arm_point(0.55, right)
            add(f'<ellipse cx="{_f(x)}" cy="{_f(y)}" rx="4.6" ry="4" fill="#111" fill-opacity=".85"/>')
            x, y = s.arm_point(0.03, right)
            add(f'<ellipse cx="{_f(x)}" cy="{_f(y)}" rx="5.4" ry="4.2" fill="#111" fill-opacity=".85"/>')
        add('<path d="M42 74Q50 80 58 74" fill="none" stroke="#111" stroke-width="2.2"/>')
        add(_number_text(50, 116 if s.belly else 114, 19, 1, "#111"))
        add(logo(50, 90, 10, "#111"))
    elif top == "xmas":
        _fabric(add, s, "#b91c1c")
        _sleeves(add, s, "#b91c1c", long=True, cuff="#fff")
        add(s.band(93, 106, "#fff"))
        add("".join(_poly([(x, 104.5), (x + 3, 95), (x + 6, 104.5)], "#15803d") for x in range(35, 63, 7)))
        add(s.band(127, 131, "#15803d"))
        add('<g fill="#fff">' + "".join(f'<circle cx="{x}" cy="{y}" r=".9"/>' for x, y in (
            (38, 112), (45, 118), (55, 112), (61, 119), (50, 123), (41, 87), (59, 87))) + "</g>")
        add('<path d="M42 74Q50 80 58 74" fill="none" stroke="#fff" stroke-width="2.2"/>')
        for right in (False, True):
            x, y = s.arm_point(0.45, right)
            add(f'<circle cx="{_f(x)}" cy="{_f(y)}" r="1.6" fill="#fff"/>')
    elif top == "leather":
        _fabric(add, s, "#1f1f1f")
        add(f'<path d="M43.5 75Q50 79.5 56.5 75L55 {s.hem - 3}H45Z" fill="#f8fafc"/>')
        add('<path d="M42 74L36.5 89L43.5 97L45.5 80ZM58 74L63.5 89L56.5 97L54.5 80Z" fill="#333" stroke="#111" '
            'stroke-width=".6"/>')
        add(f'<path d="M44.6 97L44.2 {s.hem - 4}" stroke="#d1d5db" stroke-width=".9" stroke-dasharray="1 .7"/>')
        add(f'<path d="M37 120H42M58 120H63" stroke="#d1d5db" stroke-width=".8"/>')
        add('<path d="M34 96Q36 110 35.5 124" fill="none" stroke="#fff" stroke-opacity=".12" stroke-width="2"/>')
        _sleeves(add, s, "#1f1f1f", long=True, cuff="#333")
    elif top == "tux":
        _fabric(add, s, "#111")
        add('<path d="M43.5 75L50 104L56.5 75Q50 79 43.5 75Z" fill="#fff"/>')
        add('<path d="M43.5 75L39.5 92L50 106ZM56.5 75L60.5 92L50 106Z" fill="#262626" stroke="#000" stroke-width=".5"/>')
        add('<path d="M45 78.5L50 80.5L55 78.5V83.5L50 81.5L45 83.5Z" fill="#111"/><circle cx="50" cy="81" r="1.1" fill="#111"/>')
        add('<circle cx="50" cy="89" r=".8" fill="#111"/><circle cx="50" cy="95" r=".8" fill="#111"/>')
        add('<path d="M58.5 92L63 92L61 88Z" fill="#fff"/>')
        add(f'<circle cx="50" cy="{s.hem - 22}" r="1" fill="#333"/><circle cx="50" cy="{s.hem - 15}" r="1" fill="#333"/>')
        _sleeves(add, s, "#111", long=True, cuff="#fff")
    elif top == "gold":
        _fabric(add, s, "#f4c430")
        _sleeves(add, s, "#f4c430", cuff="#b48e14")
        add('<path d="M42 74L50 82L58 74" fill="none" stroke="#b48e14" stroke-width="2.2" stroke-linejoin="round"/>')
        add('<path d="M50 85.5L51.4 89.4H55.5L52.2 91.8L53.4 95.6L50 93.3L46.6 95.6L47.8 91.8L44.5 89.4H48.6Z" '
            'fill="#fff7d6" stroke="#b48e14" stroke-width=".5"/>')
        add(logo(50, 104 if s.belly else 103, 18, "#7a5c0e"))
        add('<path d="M36 92Q38 110 37 128" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="2.4" '
            'stroke-linecap="round"/>')


# ---------------------------------------------------------------- trousers

def _bottom(add, s, c, skin):
    """Trousers; returns markup drawn over the top (braces)."""
    bottom = c["bottom"]
    w0, w1 = s.waist
    if bottom == "neon_shorts":
        add(f'<path d="{s.trousers(153, 3)}" fill="{NEON}" {OUTLINE}/>')
        add(f'<path d="M{w0} 126H{w1}V131H{w0}Z" fill="{NEON_DARK}"/>')
        l0, r1 = s.legs[0][0] - 3, s.legs[1][1] + 3
        add(f'<path d="M{w0 + 1.2} 131L{l0 + 1.2} 153M{w1 - 1.2} 131L{r1 - 1.2} 153" stroke="#111" stroke-opacity=".7" '
            'stroke-width="1.4"/>')
        add(logo(l0 + 8, 147, 8, "#111"))
    elif bottom == "jeans":
        add(f'<path d="{s.trousers(189, 2)}" fill="#3b5b8c" {OUTLINE}/>')
        for quad in s.leg_quads(189, 2):
            add(_quad_lines(quad, (0.2,), "#7b9bd0", ".7", ".8"))
            add(_quad_bands(quad, ((0.95, 1),), "#5576ad"))
        add(f'<path d="M{w0 + 2} 133Q{w0 + 6} 136 {w0 + 9} 131M{w1 - 2} 133Q{w1 - 6} 136 {w1 - 9} 131" fill="none" '
            'stroke="#7b9bd0" stroke-width=".8"/>')
        add(f'<rect x="{w0}" y="125.5" width="{w1 - w0}" height="3.6" fill="#5b3a1e"/>'
            '<rect x="47.6" y="125" width="4.8" height="4.6" rx=".8" fill="none" stroke="#d1d5db" stroke-width="1.1"/>')
    elif bottom == "joggers":
        add(f'<path d="{s.trousers(187, 1.5)}" fill="#4b5563" {OUTLINE}/>')
        for quad in s.leg_quads(187, 1.5):
            add(_quad_bands(quad, ((0.93, 1),), "#374151"))
        l0, r1 = s.legs[0][0] - 1.5, s.legs[1][1] + 1.5
        add(f'<path d="M{w0 + 1} 131L{_f(l0 + 1)} 181M{w1 - 1} 131L{_f(r1 - 1)} 181" stroke="#e5e7eb" stroke-width="1.2"/>')
        add(f'<rect x="{w0}" y="125.5" width="{w1 - w0}" height="4" fill="#374151"/>')
        add(f'<path d="M48.5 129.5L47.5 136M51.5 129.5L52.5 136" stroke="{NEON}" stroke-width=".9"/>')
        add(logo(s.legs[1][0] + 5, 140, 7, "#d1d5db"))
    elif bottom == "swim":
        add(f'<path d="{s.trousers(155, 3)}" fill="#14b8a6" {OUTLINE}/>')
        for x0, x1 in s.legs:
            m = (x0 + x1) / 2
            add(f'<path d="M{m} 151Q{m + 1} 145 {m - 0.5} 139" fill="none" stroke="#92400e" stroke-width="1.2"/>')
            add(f'<path d="M{m - 0.5} 139q-4-1-5 2M{m - 0.5} 139q4-1 5 2M{m - 0.5} 139q-2-4-5-3M{m - 0.5} 139q2-4 5-3" '
                'fill="none" stroke="#15803d" stroke-width="1.3" stroke-linecap="round"/>')
        add(f'<path d="M48.5 128L47.5 134M51.5 128L52.5 134" stroke="#fff" stroke-width=".9"/>')
    elif bottom == "bikini_bottom":
        add(f'<path d="M{w0 + 1} 126H{w1 - 1}L53.6 140.5Q50 143.5 46.4 140.5Z" fill="#ec4899" stroke="#be185d" '
            'stroke-width=".7"/>')
        add('<g fill="#fff" fill-opacity=".8"><circle cx="45" cy="130" r=".8"/><circle cx="55" cy="130" r=".8"/>'
            '<circle cx="50" cy="135" r=".7"/></g>')
    elif bottom == "suit":
        add(f'<path d="{s.trousers(189, 2)}" fill="#374151" {OUTLINE}/>')
        for quad in s.leg_quads(189, 2):
            add(_quad_lines(quad, (0.5,), "#000", ".7", ".3"))
        add(f'<rect x="{w0}" y="125.5" width="{w1 - w0}" height="3.4" fill="#111"/>'
            '<rect x="48" y="125.3" width="4" height="3.8" rx=".6" fill="none" stroke="#c8a24a" stroke-width=".9"/>')
    elif bottom == "kilt":
        quad = [(w0, 126), (w1, 126), (w1 + 5, 160), (w0 - 5, 160)]
        add(_poly(quad, "#b91c1c", f" {OUTLINE}"))
        add(_quad_bands(quad, ((0.18, 0.3), (0.55, 0.67)), "#14532d", 0.75))
        add(_quad_lines(quad, (0.12, 0.37, 0.62, 0.87), "#14532d", "2.4", ".75"))
        add(_quad_lines(quad, (0.25, 0.5, 0.75), "#facc15", ".5"))
        add(f'<path d="M{w0} 126H{w1}" stroke="#111" stroke-width="3"/>')
        add('<path d="M45.5 128H54.5V136Q50 141 45.5 136Z" fill="#7c4a24" stroke="#4a2a12" stroke-width=".7"/>'
            '<path d="M45.5 128H54.5V131H45.5Z" fill="#c8a24a"/>'
            '<path d="M48 133V139M50 133V140M52 133V139" stroke="#f5f5f4" stroke-width="1.1" stroke-linecap="round"/>')
    elif bottom == "golf":
        add(f'<path d="{s.trousers(189, 2)}" fill="#fde047" {OUTLINE}/>')
        for quad in s.leg_quads(189, 2):
            add(_quad_bands(quad, [(i / 8, i / 8 + 0.05) for i in range(1, 8)], "#dc2626", 0.7))
            add(_quad_lines(quad, (0.2, 0.5, 0.8), "#2563eb", "1.2", ".7"))
            add(_quad_lines(quad, (0.35, 0.65), "#dc2626", ".6", ".7"))
        add(f'<rect x="{w0}" y="125.5" width="{w1 - w0}" height="3" fill="#fff"/>')
    elif bottom == "lederhose":
        add(f'<path d="{s.trousers(162, 3)}" fill="#7c4a24" {OUTLINE}/>')
        add('<path d="M43 127H57V139Q50 142 43 139Z" fill="#8b5a2b" stroke="#5c3317" stroke-width=".7"/>')
        add('<path d="M46 133q4-3 8 0M46 136q4 3 8 0" fill="none" stroke="#15803d" stroke-width=".8"/>')
        for x0, x1 in s.legs:
            add(f'<path d="M{x0 - 2} 159H{x1 + 2}" stroke="#5c3317" stroke-width="1.6"/>')
        add(f'<rect x="{w0}" y="125.5" width="{w1 - w0}" height="3" fill="#5c3317"/>')
        return ('<path d="M40.5 77L42.5 127M59.5 77L57.5 127" stroke="#5c3317" stroke-width="3"/>'
                '<rect x="40.5" y="98" width="19" height="4.5" rx="1" fill="#5c3317"/>'
                '<path d="M45 100.3q2.5-2 5 0t5 0" fill="none" stroke="#15803d" stroke-width=".9"/>')
    return ""


# ---------------------------------------------------------------- shoes

def _shoe_path(x0, x1, cx, top, toe=9.0):
    return (f"M{_f(x0 - 0.6)} {_f(top)}L{_f(x0 - 0.8)} 188Q{_f(cx - toe)} 189 {_f(cx - toe)} 194"
            f"Q{_f(cx - toe)} 197.5 {_f(cx - 5)} 197.5H{_f(cx + 5)}Q{_f(cx + toe)} 197.5 {_f(cx + toe)} 194"
            f"Q{_f(cx + toe)} 189 {_f(x1 + 0.8)} 188L{_f(x1 + 0.6)} {_f(top)}Z")


def _sole(cx, colour, h=2.8):
    return f'<rect x="{_f(cx - 9.3)}" y="195.6" width="18.6" height="{h}" rx="1.4" fill="{colour}"/>'


def _bare_foot(add, cx, out, skin):
    add(f'<ellipse cx="{_f(cx)}" cy="193" rx="7.5" ry="3.8" fill="{skin}"/>')
    toes = [cx + out * d for d in (4.6, 2.2, -0.2, -2.6, -4.6)]
    add("".join(f'<circle cx="{t:.1f}" cy="{195.6 + (0.4 if i else 0)}" r="{1.5 if i == 0 else 1.15}" fill="{skin}"/>'
                for i, t in enumerate(toes)))
    add(SHADE.format(f"M{_f(cx - 5)} 195.4Q{_f(cx)} 197.2 {_f(cx + 5)} 195.4"))


def _shoes(add, s, c, skin):
    shoes = c["shoes"]
    for x0, x1, cx, out in s.feet():
        if shoes == "barefoot":
            _bare_foot(add, cx, out, skin)
        elif shoes == "slides":  # noxt! slides over noxt! tennis socks
            add(f'<rect x="{_f(x0 - 0.4)}" y="171" width="{_f(x1 - x0 + 0.8)}" height="22" rx="2" fill="#fafafa"/>')
            add(f'<rect x="{_f(x0 - 0.4)}" y="173" width="{_f(x1 - x0 + 0.8)}" height="1.7" fill="{NEON}"/>'
                f'<rect x="{_f(x0 - 0.4)}" y="176.2" width="{_f(x1 - x0 + 0.8)}" height="1.7" fill="{NEON}"/>')
            add(logo((x0 + x1) / 2, 182.5, 7, "#111"))
            add(f'<ellipse cx="{_f(cx)}" cy="193" rx="7.6" ry="3.8" fill="#fafafa"/>')
            add(f'<rect x="{_f(cx - 9.5)}" y="195.2" width="19" height="3" rx="1.5" fill="#111"/>')
            add(f'<path d="M{_f(cx - 8.2)} 196Q{_f(cx - 8.2)} 187.6 {_f(cx)} 187.6Q{_f(cx + 8.2)} 187.6 {_f(cx + 8.2)} 196Z" '
                'fill="#111"/>')
            add(logo(cx, 192.2, 10, "#fff"))
        elif shoes == "sneakers":
            add(f'<path d="{_shoe_path(x0, x1, cx, 183)}" fill="#f8fafc" stroke="#cbd5e1" stroke-width=".7"/>')
            add(_sole(cx, NEON))
            add(f'<path d="M{_f(cx - 2.6)} 186H{_f(cx + 2.6)}M{_f(cx - 2.8)} 188.6H{_f(cx + 2.8)}M{_f(cx - 3)} 191.2H{_f(cx + 3)}" '
                'stroke="#111" stroke-width=".8"/>')
            add(f'<path d="M{_f(cx - 7.5 * -out)} 194Q{_f(cx)} 193 {_f(cx + 6 * -out)} 189" fill="none" stroke="{NEON_DARK}" '
                'stroke-width="1.2"/>')
        elif shoes == "boots":  # rubber boots
            add(f'<path d="{_shoe_path(x0 - 1, x1 + 1, cx, 164)}" fill="#16a34a" stroke="#14532d" stroke-width=".7"/>')
            add(f'<rect x="{_f(x0 - 2)}" y="164" width="{_f(x1 - x0 + 4)}" height="3.2" rx="1" fill="#15803d"/>')
            add(_sole(cx, "#1f2937", 3.2))
            add(f'<path d="M{_f(x0 + 1)} 170V184" stroke="#fff" stroke-opacity=".3" stroke-width="1.4" stroke-linecap="round"/>')
        elif shoes == "slippers":  # bunny slippers
            for ex in (-3, 3):
                add(f'<ellipse cx="{_f(cx + ex)}" cy="183" rx="2" ry="5.5" fill="#fbcfe8" stroke="#f9a8d4" stroke-width=".7" '
                    f'transform="rotate({ex * 4} {_f(cx + ex)} 187)"/>')
            add(f'<path d="{_shoe_path(x0, x1, cx, 186, 9.5)}" fill="#fbcfe8" stroke="#f9a8d4" stroke-width="1.2" '
                'stroke-dasharray="1.2 .8"/>')
            add(f'<circle cx="{_f(cx - 2.4)}" cy="190.5" r=".9" fill="#111"/><circle cx="{_f(cx + 2.4)}" cy="190.5" r=".9" '
                f'fill="#111"/><circle cx="{_f(cx)}" cy="193" r="1" fill="#ec4899"/>')
        elif shoes == "cleats":
            add(f'<path d="{_shoe_path(x0, x1, cx, 183)}" fill="#111" stroke="#000" stroke-width=".6"/>')
            add(f'<path d="M{_f(cx - 6)} 193L{_f(cx - 1)} 186M{_f(cx - 2)} 194L{_f(cx + 3)} 187" stroke="{NEON}" '
                'stroke-width="1.3"/>')
            add(_sole(cx, "#e5e7eb", 2.2))
            add("".join(f'<rect x="{_f(cx + d - 0.8)}" y="197.6" width="1.6" height="2.4" rx=".5" fill="#9ca3af"/>'
                        for d in (-6.5, -2.2, 2.2, 6.5)))
        elif shoes == "patent":
            add(f'<path d="{_shoe_path(x0, x1, cx, 185)}" fill="#0a0a0a"/>')
            add(f'<ellipse cx="{_f(cx - 3 * out)}" cy="192.2" rx="3" ry="1.1" fill="#fff" fill-opacity=".55"/>')
            add(_sole(cx, "#3f3f46", 2.2))
        elif shoes == "cowboy_boots":
            add(f'<path d="{_shoe_path(x0 - 1.2, x1 + 1.2, cx + out * 1.5, 163, 9.8)}" fill="#7c4a24" '
                'stroke="#4a2a12" stroke-width=".7"/>')
            add(f'<path d="M{_f(x0 - 2.2)} 163H{_f(x1 + 2.2)}L{_f(x1 + 1.4)} 167H{_f(x0 - 1.4)}Z" fill="#5c3317"/>')
            add(f'<path d="M{_f(x0 + 1)} 171Q{_f((x0 + x1) / 2)} 176 {_f(x1 - 1)} 171M{_f(x0 + 1)} 175Q{_f((x0 + x1) / 2)} 180 '
                f'{_f(x1 - 1)} 175" fill="none" stroke="#f4c430" stroke-width=".7"/>')
            add(_sole(cx + out * 1.5, "#3b2414", 3))
            add(f'<rect x="{_f(cx - out * 5 - 2)}" y="196" width="4" height="4" fill="#3b2414"/>')
        elif shoes == "rollerskates":
            add(f'<path d="{_shoe_path(x0 - 1, x1 + 1, cx, 172)}" fill="#f8fafc" stroke="#cbd5e1" stroke-width=".7"/>')
            add(f'<path d="M{_f(cx - 2.8)} 176H{_f(cx + 2.8)}M{_f(cx - 3)} 180H{_f(cx + 3)}M{_f(cx - 3.2)} 184H{_f(cx + 3.2)}" '
                'stroke="#ec4899" stroke-width=".9"/>')
            add(f'<rect x="{_f(cx - 9.3)}" y="195.4" width="18.6" height="2.6" rx="1" fill="#9ca3af"/>')
            add("".join(f'<circle cx="{_f(cx + d)}" cy="200" r="2.4" fill="#ec4899" stroke="#9d174d" stroke-width=".6"/>'
                        for d in (-5.5, 5.5)))
            add(f'<circle cx="{_f(cx + out * 9.6)}" cy="196.2" r="1.9" fill="#ef4444"/>')


# ---------------------------------------------------------------- public

def figure(add, c, skin):
    """The body for the full figure, drawn before the neck and head."""
    from . import avatar_accessories as acc

    from . import avatar_animals as animals

    s = Shape(c["build"] == "belly")
    animals.tail(add, c["species"])
    acc.back(add, s, c)
    w0, w1 = s.waist
    (a0, a1), (b0, b1) = s.legs
    # skin: hips, legs, torso, arms
    add(_poly([(w0, 123), (w1, 123), (b1, 146), (b0, 146), (50, 141), (a1, 146), (a0, 146)], skin))
    for x0, x1 in s.legs:
        add(f'<rect x="{x0}" y="140" width="{x1 - x0}" height="52" rx="4.5" fill="{skin}"/>')
        mid = (x0 + x1) / 2
        add(SHADE.format(f"M{mid - 2.2} 170Q{mid} 171.6 {mid + 2.2} 170"))  # knee
    add(f'<path d="{s.torso(neckline=False)}" fill="{skin}"/>')
    over = _bottom(add, s, c, skin)
    acc.legs(add, s, c)
    _shoes(add, s, c, skin)
    _arm(add, s, skin)
    _arm(add, s, skin, right=True)
    _top(add, s, c, skin)
    if over:
        add(over)
    acc.front(add, s, c, skin)
    acc.pet(add, s, c)


# portrait: the shoulders are the curve M12 100C12 82 30 74 50 74 (and mirrored)
SHOULDERS = "M12 100C12 82 30 74 50 74C70 74 88 82 88 100Z"


def _portrait_xl(y):
    best = None
    for i in range(41):
        t = i / 40
        u = 1 - t
        py = u ** 3 * 100 + 3 * u * u * t * 82 + 3 * u * t * t * 74 + t ** 3 * 74
        px = u ** 3 * 12 + 3 * u * u * t * 12 + 3 * u * t * t * 30 + t ** 3 * 50
        if py <= y:
            return px if best is None else best[0] + (px - best[0]) * (y - best[1]) / (py - best[1] or 1)
        best = (px, py)
    return 50


def _portrait_band(y0, y1, fill):
    a, b = _portrait_xl(y0), _portrait_xl(y1)
    return _poly([(a, y0), (b, y1), (100 - b, y1), (100 - a, y0)], fill)


def shoulders(add, c, skin):
    """The chosen top on the shoulders of the round portrait."""
    top = c["top"]
    base = {"noxt_shirt": NEON, "shirtless": skin, "bikini": skin, "stripes": "#f8fafc", "office": "#dbeafe",
            "hawaii": "#0891b2", "jersey": "#111", "hoodie": "#1c1c1c", "goalie": "#facc15", "xmas": "#b91c1c",
            "leather": "#1f1f1f", "tux": "#111", "gold": "#f4c430"}[top]
    add(f'<path d="{SHOULDERS}" fill="{base}"/>')
    if top == "noxt_shirt":
        add(f'<path d="M42 74Q50 80 58 74" fill="none" stroke="{NEON_DARK}" stroke-width="2.2"/>')
        add(logo(50, 85, 13, "#111"))
    elif top in ("shirtless", "bikini"):
        add(SHADE.format("M36 80Q42 82 46 79M54 79Q58 82 64 80"))
        if top == "bikini":
            add('<path d="M43 88L44 76M57 88L56 76" stroke="#ec4899" stroke-width="1.3"/>'
                '<path d="M38 92Q40 87 43 86Q46.5 88 48 92ZM62 92Q60 87 57 86Q53.5 88 52 92Z" fill="#ec4899"/>')
    elif top == "stripes":
        add("".join(_portrait_band(y, y + 2.4, "#1e3a8a") for y in (80, 85.5, 91)))
        add('<path d="M42 74Q50 80 58 74" fill="none" stroke="#1e3a8a" stroke-width="2"/>')
    elif top == "office":
        add('<path d="M42 74L45.5 83L50 77ZM58 74L54.5 83L50 77Z" fill="#fff" stroke="#94a3b8" stroke-width=".6"/>'
            '<path d="M48.4 77H51.6L52.6 80.4L51.2 82L52.5 92H47.5L48.8 82L47.4 80.4Z" fill="#dc2626"/>')
    elif top == "hawaii":
        add(f'<path d="M43 74.5L50 88L57 74.5Q50 78 43 74.5Z" fill="{skin}"/>')
        add(_flower(33, 85, 2.4, "#f472b6") + _flower(66, 84, 2.4, "#fde047") + _flower(24, 93, 2, "#fff"))
    elif top == "jersey":
        add(f'<path d="M42 74L50 82L58 74" fill="none" stroke="{NEON}" stroke-width="2.2" stroke-linejoin="round"/>')
    elif top == "hoodie":
        add('<path d="M37.5 77Q50 93 62.5 77" fill="none" stroke="#2f2f2f" stroke-width="5" stroke-linecap="round"/>'
            '<path d="M46.5 84.5L45.8 92M53.5 84.5L54.2 92" stroke="#e5e7eb" stroke-width="1"/>')
    elif top == "goalie":
        add('<ellipse cx="24" cy="88" rx="8" ry="6" fill="#111" fill-opacity=".85"/>'
            '<ellipse cx="76" cy="88" rx="8" ry="6" fill="#111" fill-opacity=".85"/>'
            '<path d="M42 74Q50 80 58 74" fill="none" stroke="#111" stroke-width="2.2"/>')
    elif top == "xmas":
        add(_portrait_band(84, 92, "#fff"))
        add("".join(_poly([(x, 91.2), (x + 2.6, 85), (x + 5.2, 91.2)], "#15803d") for x in range(24, 74, 7)))
        add('<path d="M42 74Q50 80 58 74" fill="none" stroke="#fff" stroke-width="2.2"/>')
    elif top == "leather":
        add('<path d="M43.5 75Q50 79.5 56.5 75L55.5 100H44.5Z" fill="#f8fafc"/>'
            '<path d="M42 74L36.5 89L43.5 97L45.5 80ZM58 74L63.5 89L56.5 97L54.5 80Z" fill="#333"/>')
    elif top == "tux":
        add('<path d="M43.5 75L50 100L56.5 75Q50 79 43.5 75Z" fill="#fff"/>'
            '<path d="M43.5 75L39.5 92L50 106ZM56.5 75L60.5 92L50 106Z" fill="#262626"/>'
            '<path d="M45 78.5L50 80.5L55 78.5V83.5L50 81.5L45 83.5Z" fill="#111"/>')
    elif top == "gold":
        add('<path d="M42 74L50 82L58 74" fill="none" stroke="#b48e14" stroke-width="2.2" stroke-linejoin="round"/>'
            '<path d="M50 83.5L51.2 86.8H54.7L51.9 88.8L52.9 92L50 90.1L47.1 92L48.1 88.8L45.3 86.8H48.8Z" fill="#fff7d6"/>')
    from . import avatar_accessories as acc

    acc.portrait(add, c)
