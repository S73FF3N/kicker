"""Animal avatars in mascot style: an animal head on the normal body.

The head is drawn in the same head space as the human one (centre 50,46,
eyes at 42/58,47), so glasses and headwear fit. Giraffe and snake sit on a
long neck: their head, glasses and headwear are moved together with a
transform (``head_transform``). Arms, legs and bare skin take the fur colour
(``LIMBS``); tails are drawn behind the body. Fixed markup only, no ids.
"""

# limb / skin colour of each animal
LIMBS = {
    "squirrel": "#c2410c",
    "lizard": "#65a30d",
    "panda": "#1f1f1f",
    "snake": "#16a34a",
    "giraffe": "#f6c453",
}

# Long necks: the head moves up (and the snake's a little to the side).
_HEAD_MOVE = {"giraffe": (0, 30, 0.78), "snake": (6, 40, 0.9)}  # dx, new centre y, scale


def head_transform(species):
    """SVG transform for head, glasses and headwear ("" when the head stays put)."""
    if species not in _HEAD_MOVE:
        return ""
    dx, cy, scale = _HEAD_MOVE[species]
    return f"translate({50 + dx} {cy}) scale({scale}) translate(-50 -46)"


def neck(add, species):
    """The long neck of giraffe and snake, drawn before the (moved) head."""
    if species == "giraffe":
        add('<path d="M43.5 76V40H56.5V76Z" fill="#f6c453"/>')
        add('<g fill="#a0522d">'
            '<path d="M44 46l4-1 1 4-3 2-2-1z"/><path d="M52 52l4 0 0.5 4-4 1-1-2z"/><path d="M44 60l3-1 2 3-2 3-3-1z"/>'
            '<path d="M51 66l4-1 1.5 3.5-3 2.5-2.5-1.5z"/><path d="M45 71l3 0 1 3-4 1z"/></g>')
        add('<path d="M56.5 42V74" stroke="#a0522d" stroke-width="2" stroke-dasharray="2 2"/>')  # mane
    elif species == "snake":
        curve = "M50 80C39 74 63 70 56 58"
        add(f'<path d="{curve}" fill="none" stroke="#16a34a" stroke-width="14" stroke-linecap="round"/>')
        add(f'<path d="{curve}" fill="none" stroke="#bbf7d0" stroke-width="4" stroke-linecap="round" stroke-opacity=".9"/>')
        add(f'<path d="{curve}" fill="none" stroke="#14532d" stroke-width="14" stroke-dasharray="1.2 3.2" '
            'stroke-opacity=".35"/>')


def _slit_eye(add, x, y, r=4):
    add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#facc15" stroke="#14532d" stroke-width=".8"/>'
        f'<ellipse cx="{x}" cy="{y}" rx=".9" ry="{r * 0.8:.1f}" fill="#111"/>'
        f'<circle cx="{x + 1.2}" cy="{y - 1.4}" r=".7" fill="#fff"/>')


def head(add, species):
    """The animal head in head space (see module doc)."""
    if species == "squirrel":
        fur, dark, cream = "#c2410c", "#9a3412", "#fde7c8"
        # small round ears with the typical tufts
        add(f'<ellipse cx="35" cy="26" rx="5.6" ry="7.5" fill="{fur}" stroke="{dark}" stroke-width=".8" '
            'transform="rotate(-18 35 26)"/>'
            f'<ellipse cx="65" cy="26" rx="5.6" ry="7.5" fill="{fur}" stroke="{dark}" stroke-width=".8" '
            'transform="rotate(18 65 26)"/>')
        add('<ellipse cx="35.4" cy="27" rx="3" ry="4.6" fill="#fdba74" transform="rotate(-18 35.4 27)"/>'
            '<ellipse cx="64.6" cy="27" rx="3" ry="4.6" fill="#fdba74" transform="rotate(18 64.6 27)"/>')
        add(f'<path d="M32.5 19.5q-2-5 1-7q0 3 2 4zM67.5 19.5q2-5-1-7q0 3-2 4z" fill="{dark}"/>')
        add(f'<path d="M28.5 50C27 31 37 24 50 24C63 24 73 31 71.5 50C71 62 62 69 50 69C38 69 29 62 28.5 50Z" fill="{fur}"/>')
        add(f'<ellipse cx="34" cy="55" rx="7" ry="6" fill="{cream}"/><ellipse cx="66" cy="55" rx="7" ry="6" fill="{cream}"/>')
        add(f'<ellipse cx="50" cy="59" rx="9" ry="8" fill="{cream}"/>')
        add(f'<path d="M45 26q5-4 10 0" fill="none" stroke="{dark}" stroke-width="1.4" stroke-linecap="round"/>')
        for x in (42, 58):
            add(f'<circle cx="{x}" cy="46" r="3.6" fill="#1c1917"/><circle cx="{x + 1.2}" cy="44.8" r="1.1" fill="#fff"/>')
        add('<ellipse cx="50" cy="53.5" rx="2.4" ry="1.6" fill="#3b1d0e"/>')
        add('<path d="M50 55v2M46.5 56.5Q48.5 59 50 57Q51.5 59 53.5 56.5" fill="none" stroke="#3b1d0e" stroke-width="1" '
            'stroke-linecap="round"/>')
        add('<rect x="48.3" y="58" width="3.4" height="3.6" rx=".6" fill="#fff" stroke="#d6d3d1" stroke-width=".4"/>'
            '<path d="M50 58v3.6" stroke="#d6d3d1" stroke-width=".4"/>')
    elif species == "lizard":
        fur, dark, light = "#65a30d", "#3f6212", "#d9f99d"
        add(f'<ellipse cx="50" cy="50" rx="21.5" ry="18" fill="{fur}"/>')
        add(f'<circle cx="41" cy="42" r="7.2" fill="{fur}"/><circle cx="59" cy="42" r="7.2" fill="{fur}"/>')
        add(f'<ellipse cx="50" cy="62" rx="13" ry="5" fill="{light}"/>')
        add(f'<g fill="{dark}" fill-opacity=".55">' + "".join(
            f'<circle cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in (
                (34, 50, 1.2), (37, 55, .9), (66, 50, 1.2), (63, 55, .9), (50, 36, 1.1), (45, 33, .8), (55, 33, .8),
                (31, 45, .8), (69, 45, .8))) + "</g>")
        _slit_eye(add, 42, 43)
        _slit_eye(add, 58, 43)
        add('<circle cx="46.5" cy="51" r=".9" fill="#1a2e05"/><circle cx="53.5" cy="51" r=".9" fill="#1a2e05"/>')
        add(f'<path d="M33 56Q50 67 67 56" fill="none" stroke="{dark}" stroke-width="1.6" stroke-linecap="round"/>')
        add(f'<path d="M50 28l-2.5-5 2.5 1.5 2.5-1.5z" fill="{dark}"/>')
    elif species == "panda":
        add('<circle cx="31" cy="28" r="7.5" fill="#1f1f1f"/><circle cx="69" cy="28" r="7.5" fill="#1f1f1f"/>')
        add('<ellipse cx="50" cy="47" rx="21" ry="22" fill="#f8fafc"/>')
        add('<ellipse cx="41.5" cy="47" rx="5.4" ry="7" fill="#1f1f1f" transform="rotate(28 41.5 47)"/>'
            '<ellipse cx="58.5" cy="47" rx="5.4" ry="7" fill="#1f1f1f" transform="rotate(-28 58.5 47)"/>')
        for x in (42, 58):
            add(f'<circle cx="{x}" cy="46.4" r="2.2" fill="#fff"/><circle cx="{x}" cy="46.6" r="1.2" fill="#111"/>')
        add('<ellipse cx="50" cy="55" rx="3.2" ry="2.1" fill="#1f1f1f"/>')
        add('<path d="M50 57v1.6M46.5 58.6Q48.5 61 50 58.6Q51.5 61 53.5 58.6" fill="none" stroke="#1f1f1f" '
            'stroke-width="1" stroke-linecap="round"/>')
        add('<ellipse cx="36" cy="57" rx="3" ry="1.6" fill="#fda4af" fill-opacity=".5"/>'
            '<ellipse cx="64" cy="57" rx="3" ry="1.6" fill="#fda4af" fill-opacity=".5"/>')
    elif species == "snake":
        fur, dark, light = "#16a34a", "#14532d", "#bbf7d0"
        add(f'<path d="M29 46Q29 25 50 24Q71 25 71 46Q71 63 50 66Q29 63 29 46Z" fill="{fur}" stroke="{dark}" '
            'stroke-width=".8"/>')
        add(f'<path d="M50 27L56 33L50 39L44 33ZM38 32L42 37L38 42L34 37ZM62 32L66 37L62 42L58 37Z" fill="{dark}" '
            'fill-opacity=".45"/>')
        add(f'<ellipse cx="50" cy="60" rx="11" ry="4.6" fill="{light}" fill-opacity=".8"/>')
        _slit_eye(add, 42, 46, 4.2)
        _slit_eye(add, 58, 46, 4.2)
        add(f'<circle cx="47.5" cy="55" r=".9" fill="{dark}"/><circle cx="52.5" cy="55" r=".9" fill="{dark}"/>')
        add(f'<path d="M38 59Q50 63.5 62 59" fill="none" stroke="{dark}" stroke-width="1.3" stroke-linecap="round"/>')
        add('<path d="M50 62V71M50 71L47.6 74.6M50 71L52.4 74.6" fill="none" stroke="#dc2626" stroke-width="1.2" '
            'stroke-linecap="round"/>')
    elif species == "giraffe":
        fur, spot, muzzle = "#f6c453", "#a0522d", "#f1d9a2"
        add(f'<path d="M44 26L41 11M56 26L59 11" stroke="{fur}" stroke-width="3.4" stroke-linecap="round"/>'
            f'<circle cx="41" cy="10.5" r="3" fill="{spot}"/><circle cx="59" cy="10.5" r="3" fill="{spot}"/>')
        add(f'<ellipse cx="31" cy="37" rx="7" ry="3.2" fill="{fur}" stroke="{spot}" stroke-width=".6" '
            'transform="rotate(-25 31 37)"/>'
            f'<ellipse cx="69" cy="37" rx="7" ry="3.2" fill="{fur}" stroke="{spot}" stroke-width=".6" '
            'transform="rotate(25 69 37)"/>')
        add(f'<ellipse cx="50" cy="44" rx="17" ry="21" fill="{fur}"/>')
        add(f'<g fill="{spot}" fill-opacity=".85"><path d="M36 37l4-2 2 3-3 3z"/><path d="M60 35l4 1-1 4-4-1z"/>'
            '<path d="M47 27l5 0 1 3-4 2-2-2z"/><path d="M34 47l3 1-1 3-3-1z"/><path d="M64 47l3-1 1 3-3 1z"/></g>')
        add(f'<ellipse cx="50" cy="58" rx="14" ry="9.5" fill="{muzzle}"/>')
        for x in (42, 58):
            add(f'<circle cx="{x}" cy="46" r="2.8" fill="#1c1917"/><circle cx="{x + 0.9}" cy="45" r=".9" fill="#fff"/>')
            add(f'<path d="M{x - 3} 43.6l-1.4-1.4M{x - 1} 42.8l-.6-1.8M{x + 1} 42.8l.6-1.8" stroke="#1c1917" '
                'stroke-width=".7" stroke-linecap="round"/>')
        add(f'<ellipse cx="45.5" cy="57" rx="1.4" ry="1" fill="{spot}"/><ellipse cx="54.5" cy="57" rx="1.4" ry="1" fill="{spot}"/>')
        add('<path d="M44.5 61.5Q50 64.5 55.5 61.5" fill="none" stroke="#7c4a24" stroke-width="1.1" stroke-linecap="round"/>')


def tail(add, species):
    """Tails behind the body in the full figure."""
    if species == "squirrel":
        add('<path d="M58 142C86 144 95 112 86 92C80 78 88 64 93 72C99 84 99 118 90 140C82 158 66 156 58 150Z" '
            'fill="#c2410c" stroke="#9a3412" stroke-width=".8"/>')
        add('<path d="M64 148C82 146 92 120 88 96" fill="none" stroke="#fdba74" stroke-width="2" stroke-opacity=".7" '
            'stroke-linecap="round"/>')
    elif species == "lizard":
        add('<path d="M46 146C32 160 22 180 9 197C24 191 37 174 52 152Z" fill="#65a30d" stroke="#3f6212" stroke-width=".7"/>')
        add('<path d="M41 156l-3 2M34 166l-3 2M27 177l-3 2" stroke="#3f6212" stroke-width="1" stroke-linecap="round"/>')
    elif species == "giraffe":
        add('<path d="M60 138Q75 150 74 172" fill="none" stroke="#f6c453" stroke-width="1.8"/>'
            '<ellipse cx="74" cy="175" rx="2" ry="3.6" fill="#7c2d12"/>')
