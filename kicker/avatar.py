"""Player avatars: a small SVG drawn from a fixed set of options.

A player's choice is stored as ``Player.avatar`` (a dict of option key ->
value). Only values listed in ``OPTIONS`` are drawn, so the markup is always
generated here and safe to embed. The SVG has no ids, so any number of avatars
can share a page. An empty dict means "no avatar": the initials are shown.
"""

from functools import lru_cache

from django.utils.safestring import mark_safe

# option key -> (label, [(value, label, colour or None), ...]); the first
# value is the default.
OPTIONS = {
    "hair": ("Frisur", [
        ("short", "Kurz", None),
        ("side", "Seitenscheitel", None),
        ("buzz", "Stoppelschnitt", None),
        ("bald", "Glatze", None),
        ("curls", "Locken", None),
        ("afro", "Afro", None),
        ("long", "Lang", None),
        ("bob", "Bob", None),
        ("bun", "Dutt", None),
        ("mohawk", "Irokese", None),
    ]),
    "hair_color": ("Haarfarbe", [
        ("brown", "Braun", "#6b3f22"),
        ("black", "Schwarz", "#1f1a17"),
        ("darkbrown", "Dunkelbraun", "#3f2716"),
        ("blond", "Blond", "#e0b95e"),
        ("red", "Rot", "#b4442a"),
        ("grey", "Grau", "#9ca3af"),
        ("white", "Weiß", "#e7e5e4"),
        ("blue", "Blau", "#3b82f6"),
        ("pink", "Pink", "#ec4899"),
        ("green", "Grün", "#22c55e"),
    ]),
    "skin": ("Hautfarbe", [
        ("s2", "Hell", "#f1c9a5"),
        ("s1", "Sehr hell", "#fbe3d0"),
        ("s3", "Mittel", "#dfa878"),
        ("s4", "Oliv", "#c68a55"),
        ("s5", "Braun", "#8d5a36"),
        ("s6", "Dunkel", "#5a3822"),
    ]),
    "headwear": ("Kopfbedeckung", [
        ("none", "Keine", None),
        ("cap", "Cap", None),
        ("beanie", "Mütze", None),
        ("headband", "Stirnband", None),
        ("cowboy", "Cowboyhut", None),
        ("crown", "Krone", None),
    ]),
    "glasses": ("Brille", [
        ("none", "Keine", None),
        ("round", "Rund", None),
        ("square", "Eckig", None),
        ("sun", "Sonnenbrille", None),
    ]),
    "facial_hair": ("Gesichtsbehaarung", [
        ("none", "Keine", None),
        ("stubble", "Dreitagebart", None),
        ("moustache", "Schnurrbart", None),
        ("goatee", "Kinnbart", None),
        ("beard", "Vollbart", None),
    ]),
    "eye_color": ("Augenfarbe", [
        ("brown", "Braun", "#6b4226"),
        ("darkbrown", "Dunkelbraun", "#2f1d12"),
        ("blue", "Blau", "#3b82f6"),
        ("green", "Grün", "#16a34a"),
        ("grey", "Grau", "#6b7280"),
        ("hazel", "Haselnuss", "#9a7b22"),
    ]),
}

DEFAULT = {key: choices[0][0] for key, (_, choices) in OPTIONS.items()}


def choices(key):
    return [(value, label) for value, label, _ in OPTIONS[key][1]]


def colour(key, value):
    return next(c for v, _, c in OPTIONS[key][1] if v == value)


def clean(config):
    """Only known keys and values; anything else falls back to the default."""
    config = config or {}
    result = {}
    for key, (_, opts) in OPTIONS.items():
        value = config.get(key)
        result[key] = value if any(value == v for v, _, _ in opts) else DEFAULT[key]
    return result


def render(config):
    """The avatar as SVG markup (safe to embed)."""
    c = clean(config)
    return mark_safe(_render(tuple(sorted(c.items()))))


SHIRT = "#3f4a5a"
LINE = "#1b1b1b"


@lru_cache(maxsize=512)
def _render(items):
    c = dict(items)
    hair = colour("hair_color", c["hair_color"])
    skin = colour("skin", c["skin"])
    eye = colour("eye_color", c["eye_color"])
    hat = c["headwear"]
    style = c["hair"]

    parts = []
    add = parts.append
    # hair behind the head
    if style == "afro":
        add(f'<circle cx="50" cy="38" r="31" fill="{hair}"/>')
    elif style == "long":
        add(f'<path d="M25 45C25 13 75 13 75 45L76 84Q50 90 24 84Z" fill="{hair}"/>')
    elif style == "bob":
        add(f'<path d="M26 45C26 16 74 16 74 45L74 67Q50 72 26 67Z" fill="{hair}"/>')
    elif style == "bun" and hat == "none":
        add(f'<circle cx="50" cy="17" r="9" fill="{hair}"/>')
    # body, neck, ears, head
    add(f'<path d="M12 100C12 82 30 74 50 74C70 74 88 82 88 100Z" fill="{SHIRT}"/>')
    add(f'<path d="M42 74Q50 80 58 74" fill="none" stroke="#2c3440" stroke-width="2"/>')
    add(f'<rect x="43" y="60" width="14" height="16" rx="5" fill="{skin}"/>')
    add('<rect x="43" y="60" width="14" height="16" rx="5" fill="#000" opacity=".12"/>')
    add(f'<circle cx="30" cy="49" r="5" fill="{skin}"/><circle cx="70" cy="49" r="5" fill="{skin}"/>')
    add(f'<ellipse cx="50" cy="46" rx="20" ry="23" fill="{skin}"/>')
    # facial hair under the mouth
    if c["facial_hair"] == "stubble":
        add(f'<path d="M30 50C30 64 38 70 50 70C62 70 70 64 70 50C68 59 61 66 50 66C39 66 32 59 30 50Z" fill="{hair}" opacity=".45"/>')
        add(f'<path d="M42 58Q50 55 58 58Q50 60 42 58Z" fill="{hair}" opacity=".45"/>')
    elif c["facial_hair"] == "beard":
        add(f'<path d="M29 46C28 70 40 77 50 77C60 77 72 70 71 46C69 55 64 58 58 57Q50 55 42 57C36 58 31 55 29 46Z" fill="{hair}"/>')
    elif c["facial_hair"] == "goatee":
        add(f'<path d="M45 64Q50 66 55 64L54 71Q50 74 46 71Z" fill="{hair}"/>')
    # eyes, brows, nose, mouth
    for x in (42, 58):
        add(f'<ellipse cx="{x}" cy="47" rx="4.2" ry="3.4" fill="#fff"/>')
        add(f'<circle cx="{x}" cy="47.3" r="2.5" fill="{eye}"/>')
        add(f'<circle cx="{x}" cy="47.3" r="1.1" fill="#111"/>')
        add(f'<circle cx="{x + 0.9}" cy="46.4" r=".6" fill="#fff"/>')
    add(f'<path d="M37 41Q42 38.5 46 40.5M54 40.5Q58 38.5 63 41" fill="none" stroke="{hair}" '
        'stroke-width="2.2" stroke-linecap="round"/>')
    add('<path d="M50 49Q48 55 50 56Q52 56.5 53 55" fill="none" stroke="#000" stroke-opacity=".25" '
        'stroke-width="1.5" stroke-linecap="round"/>')
    add('<path d="M44 61Q50 65.5 56 61" fill="none" stroke="#7a2e2e" stroke-width="2" stroke-linecap="round"/>')
    if c["facial_hair"] in ("moustache", "goatee", "beard"):
        add(f'<path d="M41.5 59.5Q46 56 50 58Q54 56 58.5 59.5Q55 61.5 50 60.3Q45 61.5 41.5 59.5Z" fill="{hair}"/>')
    # hair in front
    if style == "buzz":
        add(f'<path d="M28 46C26 19 74 19 72 46C70 37 62 31 50 31C38 31 30 37 28 46Z" fill="{hair}" opacity=".6"/>')
    elif style in ("short", "bun"):
        add(f'<path d="M28 47C25 17 75 17 72 47C70 38 64 31 56 30C48 32 38 32 32 37C30 40 29 43 28 47Z" fill="{hair}"/>')
    elif style in ("side", "long"):
        add(f'<path d="M27 50C23 15 77 15 73 50C71 39 67 31 61 28C54 35 41 35 33 39C30 42 28 46 27 50Z" fill="{hair}"/>')
    elif style == "bob":
        add(f'<path d="M29 43C29 19 71 19 71 43L71 38Q50 33 29 38Z" fill="{hair}"/>')
    elif style == "curls":
        curls = ((31, 41, 6), (33, 33, 7), (39, 27, 7), (46, 24, 7), (54, 24, 7), (61, 27, 7), (67, 33, 7), (69, 41, 6))
        if hat != "none":  # only the curls below the hat
            curls = curls[:1] + curls[-1:]
        for x, y, r in curls:
            add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{hair}"/>')
    elif style == "afro":
        add(f'<path d="M30 42C30 22 70 22 70 42Q60 33 50 34Q40 33 30 42Z" fill="{hair}"/>')
    elif style == "mohawk":
        add(f'<path d="M30 44C28 25 72 25 70 44C66 36 58 32 50 32C42 32 34 36 30 44Z" fill="{hair}" opacity=".45"/>')
        if hat == "none":
            add(f'<path d="M44 34L44 9L49 15L53 7L56 15L56 34Q50 31 44 34Z" fill="{hair}"/>')
    # glasses
    g = c["glasses"]
    if g == "round":
        add(f'<g fill="#fff" fill-opacity=".15" stroke="{LINE}" stroke-width="1.8"><circle cx="42" cy="47" r="6"/>'
            '<circle cx="58" cy="47" r="6"/></g>')
    elif g == "square":
        add(f'<g fill="#fff" fill-opacity=".15" stroke="{LINE}" stroke-width="1.8"><rect x="35" y="42" width="13" height="10" rx="2"/>'
            '<rect x="52" y="42" width="13" height="10" rx="2"/></g>')
    elif g == "sun":
        add(f'<path d="M34 43H48V48Q48 53 42 53Q35 53 34 48ZM52 43H66V48Q65 53 58 53Q52 53 52 48Z" fill="{LINE}" '
            f'stroke="{LINE}" stroke-width="1.2"/><path d="M36 45L39 45" stroke="#fff" stroke-opacity=".5" stroke-width="1.2"/>')
    if g != "none":
        add(f'<path d="M48 46Q50 44.5 52 46M35 46L30 45M65 46L70 45" fill="none" stroke="{LINE}" stroke-width="1.8"/>')
    # headwear
    if hat == "cap":
        add('<path d="M27 41C27 13 73 13 73 41Z" fill="#dc2626"/>')
        add('<path d="M25 41Q50 35 75 41Q76 45 72 45Q50 40 28 45Q24 45 25 41Z" fill="#991b1b"/>')
        add('<circle cx="50" cy="16" r="2.5" fill="#991b1b"/>')
    elif hat == "beanie":
        add('<path d="M26 42C26 11 74 11 74 42Z" fill="#2563eb"/>')
        add('<rect x="24" y="35" width="52" height="10" rx="4" fill="#1d4ed8"/>')
        add('<circle cx="50" cy="11" r="5.5" fill="#e5e7eb"/>')
    elif hat == "headband":
        add('<path d="M29 37Q50 27 71 37L71 42Q50 32 29 42Z" fill="#ef4444"/>')
    elif hat == "cowboy":
        add('<ellipse cx="50" cy="32" rx="38" ry="6.5" fill="#7c4a24"/>')
        add('<path d="M33 32C32 10 40 8 50 13C60 8 68 10 67 32Z" fill="#8b5a2b"/>')
        add('<path d="M33.5 27H66.5V31H33.5Z" fill="#3f2716"/>')
    elif hat == "crown":
        add('<path d="M32 31L33 13L41.5 22L50 9L58.5 22L67 13L68 31Z" fill="#f4c430" stroke="#b48e14" stroke-width="1.5" '
            'stroke-linejoin="round"/>')
        add('<circle cx="50" cy="25" r="2.4" fill="#ef4444"/><circle cx="40" cy="27" r="1.8" fill="#3b82f6"/>'
            '<circle cx="60" cy="27" r="1.8" fill="#22c55e"/>')
    return ('<svg class="k-avatar-svg" viewBox="9 6 82 82" xmlns="http://www.w3.org/2000/svg" '
            'aria-hidden="true" focusable="false">' + "".join(parts) + "</svg>")
