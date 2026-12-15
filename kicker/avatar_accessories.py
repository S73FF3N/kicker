"""Avatar accessories: one per place (hand, neck & shoulder, body, companion).

Drawn in layers around the body from :mod:`avatar_body`: ``back`` before the
body (cape, backpack), ``legs`` over the trousers, ``front`` over the top,
``neckwear`` after the neck (in the full figure and the portrait) and ``pet``
last, sitting next to the feet. Fixed markup only, no ids.
"""

from .avatar_body import NEON, SHADE, _f, logo


def _grip(add, x, y, skin):
    """Fingers closed around whatever the hand holds."""
    add(f'<ellipse cx="{_f(x)}" cy="{_f(y + 1.2)}" rx="3.9" ry="3" fill="{skin}"/>')
    add(SHADE.format(f"M{_f(x - 2)} {_f(y)}V{_f(y + 2.4)}M{_f(x)} {_f(y - 0.3)}V{_f(y + 2.6)}M{_f(x + 2)} {_f(y)}V{_f(y + 2.4)}"))


def back(add, s, c):
    if c["acc_neck"] == "cape":
        add('<path d="M38 75Q25 120 17 180Q27 175 35 181Q43 175 50 181Q57 175 65 181Q73 175 83 180Q75 120 62 75Z" '
            'fill="#dc2626" stroke="#991b1b" stroke-width=".8" stroke-linejoin="round"/>')
        add('<path d="M40 80Q32 125 27 176M60 80Q68 125 73 176" fill="none" stroke="#991b1b" stroke-opacity=".6"/>')
    if c["acc_body"] == "backpack":
        add('<rect x="25.5" y="80" width="49" height="46" rx="7" fill="#334155" stroke="#1e293b" stroke-width=".8"/>')


def legs(add, s, c):
    if c["acc_body"] == "shinguards":
        for x0, x1 in s.legs:
            add(f'<rect x="{_f(x0 - 0.8)}" y="160" width="{_f(x1 - x0 + 1.6)}" height="22" rx="4" fill="#f8fafc" '
                'stroke="#94a3b8" stroke-width=".7"/>')
            add(f'<rect x="{_f(x0 - 0.8)}" y="166" width="{_f(x1 - x0 + 1.6)}" height="2.2" fill="{NEON}"/>')
            add(logo((x0 + x1) / 2, 174, 7, "#111"))


def front(add, s, c, skin):
    body = c["acc_body"]
    if body == "sweatbands":
        for right in (False, True):
            a, b = s.arm_point(0.8, right), s.arm_point(0.88, right)
            add(f'<path d="M{_f(a[0])} {_f(a[1])}L{_f(b[0])} {_f(b[1])}" stroke="{NEON}" stroke-width="9.6"/>')
            add(f'<path d="M{_f(a[0])} {_f(a[1])}L{_f(b[0])} {_f(b[1])}" stroke="#111" stroke-width="9.6" '
                'stroke-dasharray=".6 1.6" stroke-opacity=".35"/>')
    elif body == "bumbag":
        w0, w1 = s.waist
        y = 128 if s.belly else 125
        add(f'<path d="M{w0} {y}H{w1}" stroke="#111" stroke-width="1.6"/>')
        add(f'<rect x="42" y="{y - 4}" width="16" height="9" rx="3.5" fill="#111"/>')
        add(f'<path d="M43.5 {y - 1}Q50 {y - 2.6} 56.5 {y - 1}" fill="none" stroke="{NEON}" stroke-width=".9"/>')
        add(logo(50, y + 2.2, 8, NEON))
    elif body == "backpack":
        add('<path d="M37.5 76L36 121M62.5 76L64 121" stroke="#1e293b" stroke-width="3.2" stroke-linecap="round"/>'
            '<rect x="34.4" y="103" width="4.4" height="3" rx=".6" fill="#94a3b8"/>'
            '<rect x="61.2" y="103" width="4.4" height="3" rx=".6" fill="#94a3b8"/>')
    if c["acc_neck"] == "armband":  # on the left upper arm (viewer's left)
        a, b = s.arm_point(0.2), s.arm_point(0.3)
        add(f'<path d="M{_f(a[0])} {_f(a[1])}L{_f(b[0])} {_f(b[1])}" stroke="#facc15" stroke-width="10.4"/>')
        m = s.arm_point(0.25)
        add(f'<text x="{_f(m[0])}" y="{_f(m[1] + 1.6)}" font-family="Arial, Helvetica, sans-serif" font-size="4.6" '
            'font-weight="900" text-anchor="middle" fill="#111">C</text>')
    _hand_item(add, s, c, skin)


def _hand_item(add, s, c, skin):
    item = c["acc_hand"]
    if item == "none":
        return
    x, y = s.arm_point(1, right=True)
    y += 1.5  # centre of the hand
    if item == "ball":
        add(f'<circle cx="{_f(x)}" cy="{_f(y + 5.4)}" r="4.4" fill="#f5f5f4" stroke="#a8a29e" stroke-width=".7"/>')
        add(f'<path d="M{_f(x - 2.4)} {_f(y + 3.4)}Q{_f(x)} {_f(y + 5.4)} {_f(x + 2.4)} {_f(y + 3.4)}" fill="none" '
            'stroke="#a8a29e" stroke-width=".5"/>')
    elif item == "mug":
        add(f'<path d="M{_f(x + 3.4)} {_f(y + 1)}a2.6 2.6 0 0 1 0 5.2" fill="none" stroke="#111" stroke-width="1.5"/>')
        add(f'<rect x="{_f(x - 4)}" y="{_f(y - 1.5)}" width="7.6" height="9" rx="1.2" fill="#111"/>')
        add(logo(x - 0.2, y + 3.4, 6, NEON))
        add(f'<path d="M{_f(x - 2)} {_f(y - 3)}q-1-1.5 0-3M{_f(x + 1)} {_f(y - 3)}q-1-1.5 0-3" fill="none" '
            'stroke="#e5e7eb" stroke-width=".7" stroke-linecap="round" stroke-opacity=".8"/>')
        return
    elif item == "foam_finger":
        add(f'<path d="M{_f(x - 5)} {_f(y + 5)}V{_f(y - 6)}Q{_f(x - 5)} {_f(y - 8)} {_f(x - 3)} {_f(y - 8)}H{_f(x - 1)}'
            f'V{_f(y - 22)}Q{_f(x - 1)} {_f(y - 24.5)} {_f(x + 1.5)} {_f(y - 24.5)}Q{_f(x + 4)} {_f(y - 24.5)} {_f(x + 4)} {_f(y - 22)}'
            f'V{_f(y - 8)}H{_f(x + 4.5)}Q{_f(x + 6.5)} {_f(y - 8)} {_f(x + 6.5)} {_f(y - 6)}V{_f(y + 5)}Z" fill="{NEON}" '
            'stroke="#15803d" stroke-width=".8"/>')
        add(f'<text x="{_f(x + 0.8)}" y="{_f(y + 0.6)}" font-family="Arial, Helvetica, sans-serif" font-size="5.4" '
            'font-weight="900" text-anchor="middle" fill="#111">#1</text>')
        return
    elif item == "mic":
        add(f'<path d="M{_f(x)} {_f(y - 4)}L{_f(x - 0.6)} {_f(y + 7)}" stroke="#111" stroke-width="2.6" stroke-linecap="round"/>')
        add(f'<circle cx="{_f(x + 0.2)}" cy="{_f(y - 6.4)}" r="3.2" fill="#9ca3af" stroke="#4b5563" stroke-width=".7"/>')
        add(f'<path d="M{_f(x - 2)} {_f(y - 7.4)}H{_f(x + 2.4)}M{_f(x - 2.3)} {_f(y - 5.6)}H{_f(x + 2.7)}" stroke="#4b5563" '
            'stroke-width=".5"/>')
    elif item == "trophy":
        add(f'<path d="M{_f(x - 5.5)} {_f(y - 17)}H{_f(x + 5.5)}Q{_f(x + 5.5)} {_f(y - 8)} {_f(x)} {_f(y - 7)}'
            f'Q{_f(x - 5.5)} {_f(y - 8)} {_f(x - 5.5)} {_f(y - 17)}Z" fill="#f4c430" stroke="#b48e14" stroke-width=".7"/>')
        add(f'<path d="M{_f(x - 5.3)} {_f(y - 15)}q-3.4 .5-2 4t3 1M{_f(x + 5.3)} {_f(y - 15)}q3.4 .5 2 4t-3 1" fill="none" '
            'stroke="#b48e14" stroke-width="1"/>')
        add(f'<rect x="{_f(x - 1.1)}" y="{_f(y - 7.5)}" width="2.2" height="7.5" fill="#d4a72c"/>'
            f'<rect x="{_f(x - 3.6)}" y="{_f(y + 3.2)}" width="7.2" height="2.6" rx=".6" fill="#b48e14"/>')
        add(f'<path d="M{_f(x - 1)} {_f(y + 3)}V{_f(y)}" stroke="#d4a72c" stroke-width="2.2"/>')
        add(f'<text x="{_f(x)}" y="{_f(y - 11)}" font-family="Arial, Helvetica, sans-serif" font-size="4.4" '
            'font-weight="900" text-anchor="middle" fill="#7a5c0e">1</text>')
    elif item == "oilcan":
        add(f'<path d="M{_f(x - 3.6)} {_f(y + 3)}L{_f(x - 11)} {_f(y - 3)}" stroke="#6b7280" stroke-width="1.4" '
            'stroke-linecap="round"/>')
        add(f'<path d="M{_f(x - 4)} {_f(y + 1.6)}H{_f(x + 4)}L{_f(x + 5)} {_f(y + 10)}H{_f(x - 5)}Z" fill="#dc2626" '
            'stroke="#991b1b" stroke-width=".7"/>')
        add(f'<rect x="{_f(x - 3.6)}" y="{_f(y + 5)}" width="7.2" height="2" fill="#facc15"/>')
        add(f'<circle cx="{_f(x - 11.4)}" cy="{_f(y - 0.6)}" r=".9" fill="#a16207"/>')  # a drop of oil
    elif item == "scepter":  # a kicker rod with a little player on top
        add(f'<path d="M{_f(x)} {_f(y - 24)}V{_f(y + 22)}" stroke="#d1d5db" stroke-width="2.8"/>')
        add(f'<rect x="{_f(x - 2.2)}" y="{_f(y + 10)}" width="4.4" height="11" rx="2" fill="#111"/>')
        add(f'<rect x="{_f(x - 2.4)}" y="{_f(y - 30)}" width="4.8" height="6.5" rx="1.2" fill="#dc2626"/>'
            f'<circle cx="{_f(x)}" cy="{_f(y - 32)}" r="2" fill="#fde68a"/>'
            f'<rect x="{_f(x - 1.6)}" y="{_f(y - 23.8)}" width="3.2" height="3.6" rx=".6" fill="#dc2626"/>')
        add(f'<path d="M{_f(x - 3.5)} {_f(y - 36)}L{_f(x - 2)} {_f(y - 33.6)}L{_f(x)} {_f(y - 36.4)}L{_f(x + 2)} {_f(y - 33.6)}'
            f'L{_f(x + 3.5)} {_f(y - 36)}L{_f(x + 3)} {_f(y - 33)}H{_f(x - 3)}Z" fill="#f4c430"/>')
    elif item == "wanted":  # bounty poster
        add(f'<g transform="rotate(-6 {_f(x)} {_f(y)})"><rect x="{_f(x - 6)}" y="{_f(y - 15)}" width="12" height="16" '
            'fill="#f3e2b3" stroke="#a16207" stroke-width=".6"/>'
            f'<text x="{_f(x)}" y="{_f(y - 11.4)}" font-family="Georgia, serif" font-size="2.5" font-weight="700" '
            'text-anchor="middle" fill="#7c2d12">WANTED</text>'
            f'<circle cx="{_f(x)}" cy="{_f(y - 7)}" r="2.4" fill="#7c2d12"/>'
            f'<path d="M{_f(x - 3.6)} {_f(y - 2.6)}Q{_f(x)} {_f(y - 5.6)} {_f(x + 3.6)} {_f(y - 2.6)}Z" fill="#7c2d12"/>'
            f'<text x="{_f(x)}" y="{_f(y - 0.4)}" font-family="Georgia, serif" font-size="2.2" font-weight="700" '
            'text-anchor="middle" fill="#7c2d12">100 KC</text></g>')
    _grip(add, x, y, skin)


def neckwear(add, c, full=True):
    """Around the neck, drawn right after the neck (full figure and portrait)."""
    neck = c["acc_neck"]
    if neck == "necklace":
        add('<path d="M42.5 72Q50 84 57.5 72" fill="none" stroke="#f4c430" stroke-width="1.2" stroke-dasharray="1.4 .6"/>'
            '<circle cx="50" cy="80.6" r="2" fill="#f4c430" stroke="#b48e14" stroke-width=".6"/>')
    elif neck == "scarf":
        if full:
            add('<path d="M41.5 76L39.5 108L45.5 108.6L46.5 79Z" fill="#111"/>'
                f'<path d="M40.9 84.5L46.1 85M40.4 100.5L45.6 101" stroke="{NEON}" stroke-width="2"/>'
                '<path d="M40 108.2V111M41.5 108.4V111.2M43 108.5V111.4M44.5 108.6V111.4" stroke="#111" stroke-width=".8"/>')
            add(f'<g transform="rotate(-86 43 93)">{logo(43, 93, 10, NEON)}</g>')
        add('<path d="M41 70Q50 76 59 70L60.5 77Q50 84 39.5 77Z" fill="#111" stroke="#000" stroke-width=".6"/>')
        add(f'<path d="M40.4 74.4Q50 80.6 59.6 74.4" fill="none" stroke="{NEON}" stroke-width="1.2"/>')
    elif neck == "whistle":
        add('<path d="M43.5 73L49 104M56.5 73L51 104" fill="none" stroke="#dc2626" stroke-width=".8"/>')
        add('<rect x="46.5" y="103.5" width="7" height="3.6" rx="1.6" fill="#d1d5db" stroke="#6b7280" stroke-width=".5"/>'
            '<circle cx="52" cy="105.3" r="2.2" fill="#d1d5db" stroke="#6b7280" stroke-width=".5"/>')
    elif neck == "medal":
        y = 108 if full else 85
        add(f'<path d="M43.5 73L48.6 {y - 3}M56.5 73L51.4 {y - 3}" stroke="#2563eb" stroke-width="2.4"/>'
            f'<path d="M44.6 73L49.4 {y - 3.4}M55.4 73L50.6 {y - 3.4}" stroke="#fff" stroke-width=".7"/>')
        add(f'<circle cx="50" cy="{y}" r="4.2" fill="#f4c430" stroke="#b48e14" stroke-width=".8"/>'
            f'<text x="50" y="{y + 1.9}" font-family="Arial, Helvetica, sans-serif" font-size="5" font-weight="900" '
            'text-anchor="middle" fill="#7a5c0e">1</text>')
    elif neck == "cape":  # the clasp; the cape itself hangs behind the body
        add('<path d="M40.5 76.5Q50 80 59.5 76.5" fill="none" stroke="#f4c430" stroke-width="1"/>'
            '<circle cx="40.5" cy="76.5" r="1.8" fill="#f4c430"/><circle cx="59.5" cy="76.5" r="1.8" fill="#f4c430"/>')


def portrait(add, c):
    """What shows on the portrait's shoulders (besides the neckwear)."""
    if c["acc_body"] == "backpack":
        add('<path d="M37 76L32 100M63 76L68 100" stroke="#1e293b" stroke-width="3.6"/>')
    if c["acc_neck"] == "cape":
        add('<path d="M12 100C12 88 18 82 28 78L33 79Q22 86 20 100ZM88 100C88 88 82 82 72 78L67 79Q78 86 80 100Z" '
            'fill="#dc2626"/>')


def pet(add, s, c):
    """A companion sitting next to the right foot."""
    animal = c["acc_pet"]
    x = 82
    if animal == "duck":
        add(f'<ellipse cx="{x}" cy="194.5" rx="6.6" ry="4.6" fill="#facc15" stroke="#ca8a04" stroke-width=".6"/>')
        add(f'<path d="M{x - 6} 192q-2-4 1-4" fill="#facc15" stroke="#ca8a04" stroke-width=".6"/>')
        add(f'<circle cx="{x + 2.6}" cy="187.6" r="3.7" fill="#facc15" stroke="#ca8a04" stroke-width=".6"/>')
        add(f'<ellipse cx="{x + 6.4}" cy="188.4" rx="2.2" ry="1.1" fill="#f97316"/>'
            f'<circle cx="{x + 3.6}" cy="186.6" r=".7" fill="#111"/>')
        add(f'<path d="M{x - 3} 193.5q3 2.6 6 0" fill="none" stroke="#ca8a04" stroke-width=".7"/>')
    elif animal == "cat":
        add(f'<path d="M{x + 4.5} 197Q{x + 11} 196 {x + 8.5} 186" fill="none" stroke="#6b7280" stroke-width="2" '
            'stroke-linecap="round"/>')
        add(f'<ellipse cx="{x}" cy="191.5" rx="5.6" ry="7.6" fill="#9ca3af"/>')
        add(f'<path d="M{x - 3.4} 177.5L{x - 4.4} 172.6L{x - 0.8} 175.6ZM{x + 3.4} 177.5L{x + 4.4} 172.6L{x + 0.8} 175.6Z" '
            'fill="#9ca3af" stroke="#6b7280" stroke-width=".5"/>')
        add(f'<circle cx="{x}" cy="179.5" r="4.8" fill="#9ca3af"/>')
        add(f'<path d="M{x - 4} 188h3M{x - 4.4} 191h3M{x + 1} 188h3M{x + 1.4} 191h3" stroke="#6b7280" stroke-width=".8"/>')
        add(f'<ellipse cx="{x - 1.8}" cy="179" rx=".9" ry="1.2" fill="#16a34a"/><ellipse cx="{x + 1.8}" cy="179" rx=".9" '
            f'ry="1.2" fill="#16a34a"/><path d="M{x - 0.6} 181.2h1.2l-.6 .8z" fill="#ec4899"/>')
        add(f'<path d="M{x - 2} 181.8h-3.6M{x - 2} 182.6l-3.2 1M{x + 2} 181.8h3.6M{x + 2} 182.6l3.2 1" stroke="#4b5563" '
            'stroke-width=".35"/>')
        add(f'<ellipse cx="{x - 2.2}" cy="198.4" rx="2" ry="1.1" fill="#9ca3af"/><ellipse cx="{x + 2.2}" cy="198.4" rx="2" '
            'ry="1.1" fill="#9ca3af"/>')
    elif animal == "dog":
        add(f'<path d="M{x + 5} 194q5-1 6-6" fill="none" stroke="#92400e" stroke-width="2" stroke-linecap="round"/>')
        add(f'<ellipse cx="{x}" cy="191.5" rx="6" ry="7.6" fill="#b45309"/>')
        add(f'<ellipse cx="{x}" cy="193" rx="3" ry="4.6" fill="#fde68a" fill-opacity=".7"/>')
        add(f'<circle cx="{x}" cy="179.5" r="5.2" fill="#b45309"/>')
        add(f'<ellipse cx="{x - 4.8}" cy="180.5" rx="1.9" ry="3.8" fill="#78350f" transform="rotate(15 {x - 4.8} 180.5)"/>'
            f'<ellipse cx="{x + 4.8}" cy="180.5" rx="1.9" ry="3.8" fill="#78350f" transform="rotate(-15 {x + 4.8} 180.5)"/>')
        add(f'<ellipse cx="{x}" cy="182.2" rx="2.8" ry="2" fill="#fde68a"/><ellipse cx="{x}" cy="181.2" rx="1.2" ry=".8" '
            f'fill="#111"/><path d="M{x} 183.4v1.8q0 1 .8 1" fill="none" stroke="#ec4899" stroke-width="1"/>')
        add(f'<circle cx="{x - 1.9}" cy="178.2" r=".8" fill="#111"/><circle cx="{x + 1.9}" cy="178.2" r=".8" fill="#111"/>')
        add(f'<ellipse cx="{x - 2.4}" cy="198.4" rx="2.1" ry="1.1" fill="#b45309"/><ellipse cx="{x + 2.4}" cy="198.4" '
            'rx="2.1" ry="1.1" fill="#b45309"/>')
