"""Player avatars: a small SVG drawn from a fixed set of options.

A player's choice is stored as ``Player.avatar`` (a dict of option key ->
value). Only values listed in ``OPTIONS`` are drawn, so the markup is always
generated here and safe to embed. The SVG has no ids, so any number of avatars
can share a page. An empty dict means "no avatar": the initials are shown.
"""

from functools import lru_cache

from django.utils.safestring import mark_safe

# option key -> (label, [(value, label, colour or None), ...]); the first
# value is the default. Options in MULTI take a list of values (checkboxes).
OPTIONS = {
    "hair": ("Frisur", [
        ("short", "Kurz", None),
        ("side", "Seitenscheitel", None),
        ("buzz", "Stoppelschnitt", None),
        ("undercut", "Undercut", None),
        ("bald", "Glatze", None),
        ("curls", "Locken", None),
        ("long_curls", "Lange Locken", None),
        ("afro", "Afro", None),
        ("long", "Lang", None),
        ("bob", "Bob", None),
        ("braid", "Zopf", None),
        ("bun", "Dutt", None),
        ("mullet", "Vokuhila", None),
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
    "build": ("Statur", [
        ("athletic", "Sportlich", None),
        ("belly", "Bierbauch", None),
    ]),
    "headwear": ("Kopfbedeckung", [
        ("none", "Keine", None),
        ("cap", "Cap", None),
        ("beanie", "Mütze", None),
        ("headband", "Stirnband", None),
        ("hairband", "Haarreif mit Schleife", None),
        ("turban", "Turban", None),
        ("cowboy", "Cowboyhut", None),
        ("crown", "Krone", None),
    ]),
    "glasses": ("Brille", [
        ("none", "Keine", None),
        ("round", "Rund", None),
        ("square", "Eckig", None),
        ("sun", "Sonnenbrille", None),
        ("monocle", "Monokel", None),
    ]),
    "face": ("Gesicht", [
        ("stubble", "Dreitagebart", None),
        ("moustache", "Schnurrbart", None),
        ("goatee", "Kinnbart", None),
        ("beard", "Vollbart", None),
        ("freckles", "Sommersprossen", None),
        ("makeup", "Make-up", None),
        ("warpaint", "Kriegsbemalung", None),
        ("teardrop", "Tränentattoo", None),
        ("lifting", "Lifting", None),
        ("wrinkles", "Falten", None),
        ("pierce_lip", "Piercing Lippe", None),
        ("pierce_nose", "Piercing Nase", None),
        ("pierce_brow", "Piercing Augenbraue", None),
        ("pierce_ear", "Piercing Ohr", None),
        ("scar", "Narbe", None),
        ("sunburn", "Sonnenbrand", None),
        ("pimple_patch", "Pickel-Patch", None),
        ("mask", "FFP2-Maske", None),
        ("necklace", "Halskette", None),
    ]),
    "eye_color": ("Augenfarbe", [
        ("brown", "Braun", "#6b4226"),
        ("darkbrown", "Dunkelbraun", "#2f1d12"),
        ("blue", "Blau", "#3b82f6"),
        ("green", "Grün", "#16a34a"),
        ("grey", "Grau", "#6b7280"),
        ("hazel", "Haselnuss", "#9a7b22"),
    ]),
    # Outfit: the free standard pieces; more follow in the shop.
    "top": ("Oberteil", [
        ("noxt_shirt", "noxt!-Shirt neongrün", None),
    ]),
    "bottom": ("Hose", [
        ("neon_shorts", "Kurze Hose neongrün", None),
    ]),
    "shoes": ("Schuhe", [
        ("barefoot", "Barfuß", None),
    ]),
}
MULTI = {"face"}

DEFAULT = {key: [] if key in MULTI else choices[0][0] for key, (_, choices) in OPTIONS.items()}


def choices(key):
    return [(value, label) for value, label, _ in OPTIONS[key][1]]


def colour(key, value):
    return next(c for v, _, c in OPTIONS[key][1] if v == value)


def clean(config):
    """Only known keys and values; anything else falls back to the default."""
    config = dict(config or {})
    if "face" not in config and config.get("facial_hair") not in (None, "none"):
        config["face"] = [config["facial_hair"]]  # avatars saved before "Gesicht" replaced it
    result = {}
    for key, (_, opts) in OPTIONS.items():
        value = config.get(key)
        if key in MULTI:
            chosen = set(value) if isinstance(value, (list, tuple)) else set()
            result[key] = [v for v, _, _ in opts if v in chosen]
        else:
            result[key] = value if any(value == v for v, _, _ in opts) else DEFAULT[key]
    return result


def render(config, full=False):
    """The avatar as SVG markup (safe to embed): a round portrait, or with
    ``full=True`` the whole figure from head to toe."""
    c = clean(config)
    return mark_safe(_render(tuple((k, tuple(v) if k in MULTI else v) for k, v in sorted(c.items())), full))


NEON = "#39ff14"
NEON_DARK = "#2ed60f"
LINE = "#1b1b1b"
SILVER = "#d1d5db"
TALL_HATS = {"cap", "beanie", "cowboy", "crown", "turban"}  # hide what sticks out on top of the head


def logo(cx, cy, width, colour):
    """The noxt! lettering, centred at (cx, cy)."""
    s = width / 36
    return (f'<g transform="translate({cx - width / 2:.2f} {cy - 5.5 * s:.2f}) scale({s:.3f})" fill="none" '
            f'stroke="{colour}" stroke-width="2.1">'
            '<path d="M1 11V6.5A3.2 3.2 0 0 1 7.4 6.5V11"/><circle cx="13.6" cy="7.1" r="3.4"/>'
            '<path d="M18.8 3.6L25 11M25 3.6L18.8 11M28.6 .8V8.6Q28.6 11 31 11M26.8 4H31M34.6 0V7.6"/>'
            f'<circle cx="34.6" cy="10.4" r="1.15" fill="{colour}" stroke="none"/></g>')


def _arm(add, skin, x0, y0, x1, y1):
    add(f'<path d="M{x0} {y0}L{x1} {y1}" stroke="{skin}" stroke-width="8" stroke-linecap="round"/>')
    add(f'<circle cx="{x1}" cy="{y1 + 1.5}" r="4.6" fill="{skin}"/>')
    add(f'<path d="M{x1 - 2.6} {y1 + 3.6}Q{x1} {y1 + 5.4} {x1 + 2.6} {y1 + 3.6}" fill="none" stroke="#000" '
        'stroke-opacity=".15" stroke-width=".8" stroke-linecap="round"/>')


def _body(add, c, skin):
    """Everything below the neck for the full figure: legs, feet, trousers,
    top and arms (drawn before the neck and head, which sit on top)."""
    belly = c["build"] == "belly"
    shade = '<path d="{}" fill="none" stroke="#000" stroke-opacity=".14" stroke-width=".9" stroke-linecap="round"/>'
    # legs and bare feet
    legs = ((36.5, 47.5), (52.5, 63.5)) if belly else ((38, 48), (52, 62))
    for x0, x1 in legs:
        add(f'<rect x="{x0}" y="140" width="{x1 - x0}" height="52" rx="4.5" fill="{skin}"/>')
        mid = (x0 + x1) / 2
        add(shade.format(f"M{mid - 2.2} 170Q{mid} 171.6 {mid + 2.2} 170"))  # knee
    if c["shoes"] == "barefoot":
        for x0, x1 in legs:
            out = -1 if x0 < 50 else 1  # feet point a little outwards
            cx = (x0 + x1) / 2 + out * 1.5
            add(f'<ellipse cx="{cx}" cy="193" rx="7.5" ry="3.8" fill="{skin}"/>')
            toes = [cx + out * d for d in (4.6, 2.2, -0.2, -2.6, -4.6)]
            add("".join(f'<circle cx="{t:.1f}" cy="{195.6 + (0.4 if i else 0)}" r="{1.5 if i == 0 else 1.15}" fill="{skin}"/>'
                        for i, t in enumerate(toes)))
            add(shade.format(f"M{cx - 5} 195.4Q{cx} 197.2 {cx + 5} 195.4"))
    # trousers: neon shorts with a darker waistband and side stripes
    if c["bottom"] == "neon_shorts":
        w0, w1 = (32, 68) if belly else (34, 66)
        l0, l1 = (legs[0][0] - 3, legs[1][1] + 3)
        add(f'<path d="M{w0} 126H{w1}L{l1} 153H51.5L50 143L48.5 153H{l0}Z" fill="{NEON}" stroke="#000" '
            'stroke-opacity=".18" stroke-width=".7" stroke-linejoin="round"/>')
        add(f'<path d="M{w0} 126H{w1}V131H{w0}Z" fill="{NEON_DARK}"/>')
        add(f'<path d="M{w0 + 1.2} 131L{l0 + 1.2} 153M{w1 - 1.2} 131L{l1 - 1.2} 153" stroke="#111" stroke-opacity=".7" '
            'stroke-width="1.4"/>')
        add(logo(l0 + 8, 147, 8, "#111"))
    # arms hang beside the body; the belly pushes them outwards
    if belly:
        _arm(add, skin, 22.5, 97, 15, 127)
        _arm(add, skin, 77.5, 97, 85, 127)
    else:
        _arm(add, skin, 25.5, 97, 22, 127)
        _arm(add, skin, 74.5, 97, 78, 127)
    # top: neon green T-shirt with the noxt! lettering
    if c["top"] == "noxt_shirt":
        if belly:
            torso = ("M42 74L31 77L18.5 93L26.5 100L31 93Q17 117 33 133Q50 142 67 133Q83 117 69 93L73.5 100"
                     "L81.5 93L69 77L58 74Q50 79 42 74Z")
        else:
            torso = ("M42 74L31 77L21.5 93L29.5 99L32 92L34 133Q50 136 66 133L68 92L70.5 99L78.5 93L69 77L58 74"
                     "Q50 79 42 74Z")
        add(f'<path d="{torso}" fill="{NEON}" stroke="#000" stroke-opacity=".18" stroke-width=".7" stroke-linejoin="round"/>')
        add(f'<path d="M42 74Q50 80 58 74" fill="none" stroke="{NEON_DARK}" stroke-width="2.2"/>')
        if belly:  # the shirt stretches over the belly
            add(shade.format("M37 118Q50 128 63 118M41 125Q50 131 59 125"))
            add(logo(50, 99, 20, "#111"))
        else:
            add(logo(50, 97, 18, "#111"))


@lru_cache(maxsize=512)
def _render(items, full=False):
    c = dict(items)
    hair = colour("hair_color", c["hair_color"])
    skin = colour("skin", c["skin"])
    eye = colour("eye_color", c["eye_color"])
    hat = c["headwear"]
    style = c["hair"]
    face = set(c["face"])
    tall_hat = hat in TALL_HATS
    top_free = hat in ("none", "headband", "hairband")

    parts = []
    add = parts.append
    # hair behind the head
    if style == "afro" and hat != "turban":
        add(f'<circle cx="50" cy="38" r="31" fill="{hair}"/>')
    elif style == "long":
        add(f'<path d="M25 45C25 13 75 13 75 45L76 84Q50 90 24 84Z" fill="{hair}"/>')
    elif style == "long_curls":
        add(f'<path d="M26 45C26 14 74 14 74 45L75 80Q50 86 25 80Z" fill="{hair}"/>')
        for y in range(40, 86, 7):
            add(f'<circle cx="26" cy="{y}" r="5.5" fill="{hair}"/><circle cx="74" cy="{y}" r="5.5" fill="{hair}"/>')
    elif style == "bob":
        add(f'<path d="M26 45C26 16 74 16 74 45L74 67Q50 72 26 67Z" fill="{hair}"/>')
    elif style == "mullet":
        add(f'<path d="M28 45C26 18 74 18 72 45L77 70Q80 79 70 77L58 74H42L30 77Q20 79 23 70Z" fill="{hair}"/>')
    elif style == "bun" and top_free:
        add(f'<circle cx="50" cy="17" r="9" fill="{hair}"/>')
    # body, braid over the shoulder, neck, ears, head
    if full:
        _body(add, c, skin)
    else:  # shoulders in the chosen top
        add(f'<path d="M12 100C12 82 30 74 50 74C70 74 88 82 88 100Z" fill="{NEON}"/>')
        add(f'<path d="M42 74Q50 80 58 74" fill="none" stroke="{NEON_DARK}" stroke-width="2.2"/>')
        add(logo(50, 85, 13, "#111"))
    if style == "braid":
        for i in range(5):
            add(f'<ellipse cx="{68.5 + i * 1.3:.1f}" cy="{57 + i * 6}" rx="3.8" ry="4" fill="{hair}" '
                'stroke="#000" stroke-opacity=".18" stroke-width=".8"/>')
        add('<rect x="72" y="85" width="6" height="2.6" rx="1" fill="#39ff14"/>')
    add(f'<rect x="43" y="60" width="14" height="16" rx="5" fill="{skin}"/>')
    add('<rect x="43" y="60" width="14" height="16" rx="5" fill="#000" opacity=".12"/>')
    if "necklace" in face:
        add('<path d="M42.5 72Q50 84 57.5 72" fill="none" stroke="#f4c430" stroke-width="1.2" stroke-dasharray="1.4 .6"/>'
            '<circle cx="50" cy="80.6" r="2" fill="#f4c430" stroke="#b48e14" stroke-width=".6"/>')
    add(f'<circle cx="30" cy="49" r="5" fill="{skin}"/><circle cx="70" cy="49" r="5" fill="{skin}"/>')
    add(f'<ellipse cx="50" cy="46" rx="20" ry="23" fill="{skin}"/>')
    # beards
    if "stubble" in face:
        add(f'<path d="M30 50C30 64 38 70 50 70C62 70 70 64 70 50C68 59 61 66 50 66C39 66 32 59 30 50Z" fill="{hair}" opacity=".45"/>')
        add(f'<path d="M42 58Q50 55 58 58Q50 60 42 58Z" fill="{hair}" opacity=".45"/>')
    if "beard" in face:
        add(f'<path d="M29 46C28 70 40 77 50 77C60 77 72 70 71 46C69 55 64 58 58 57Q50 55 42 57C36 58 31 55 29 46Z" fill="{hair}"/>')
    if "goatee" in face:
        add(f'<path d="M45 64Q50 66 55 64L54 71Q50 74 46 71Z" fill="{hair}"/>')
    # marks on the skin
    if "wrinkles" in face:
        add('<path d="M41 34Q50 32 59 34M43 37Q50 35.5 57 37M33.5 45L31.3 44M33.5 47.8L31.3 48.6M66.5 45L68.7 44'
            'M66.5 47.8L68.7 48.6M45.5 54.5Q42.8 58 43.6 61.5M54.5 54.5Q57.2 58 56.4 61.5" fill="none" stroke="#000" '
            'stroke-opacity=".22" stroke-width=".9" stroke-linecap="round"/>')
    if "freckles" in face:
        dots = ((35.5, 53), (38.5, 55.5), (35, 56.5), (39, 52.5), (41.5, 55), (48.6, 51.5))
        add('<g fill="#9a5a3a" opacity=".6">' + "".join(
            f'<circle cx="{x}" cy="{y}" r=".7"/><circle cx="{100 - x}" cy="{y}" r=".7"/>' for x, y in dots) + "</g>")
    if "makeup" in face:
        add('<ellipse cx="36.5" cy="55" rx="4" ry="2.4" fill="#f472b6" opacity=".35"/>'
            '<ellipse cx="63.5" cy="55" rx="4" ry="2.4" fill="#f472b6" opacity=".35"/>'
            '<ellipse cx="42" cy="44.6" rx="5" ry="3" fill="#a855f7" opacity=".5"/>'
            '<ellipse cx="58" cy="44.6" rx="5" ry="3" fill="#a855f7" opacity=".5"/>')
    if "lifting" in face:  # shiny cheeks, taut lines from the temples
        add('<ellipse cx="36.5" cy="52" rx="3.4" ry="1.7" fill="#fff" opacity=".45"/>'
            '<ellipse cx="63.5" cy="52" rx="3.4" ry="1.7" fill="#fff" opacity=".45"/>'
            '<path d="M32 41L37 50M68 41L63 50M32.5 56L38 53M67.5 56L62 53" stroke="#000" stroke-opacity=".18" '
            'stroke-width=".8" stroke-linecap="round"/>')
    if "warpaint" in face:
        add('<path d="M32.5 52L40.5 53M33 55.5L40 56.5M67.5 52L59.5 53M67 55.5L60 56.5" stroke="#111" '
            'stroke-opacity=".85" stroke-width="1.7" stroke-linecap="round"/>')
    if "sunburn" in face:
        add('<ellipse cx="50" cy="52.5" rx="15" ry="4.2" fill="#ef4444" opacity=".3"/>'
            '<ellipse cx="50" cy="36" rx="9" ry="2.5" fill="#ef4444" opacity=".18"/>')
    if "scar" in face:
        add('<path d="M59.5 50.5L66 59" stroke="#8b3a3a" stroke-opacity=".75" stroke-width="1.2" stroke-linecap="round"/>'
            '<path d="M60 53.4L62.4 51.6M61.6 55.5L64 53.7M63.2 57.6L65.6 55.8" stroke="#8b3a3a" stroke-opacity=".6" '
            'stroke-width=".7" stroke-linecap="round"/>')
    if "pimple_patch" in face:
        add('<g fill="#fffaf0" fill-opacity=".9" stroke="#a8875a" stroke-width=".6"><circle cx="61.5" cy="56.5" r="2.5"/>'
            '<circle cx="44.5" cy="66.3" r="1.9"/><circle cx="45" cy="34.5" r="1.8"/></g>')
    if "teardrop" in face:
        add('<path d="M40.5 51.3Q38.9 54 40.5 55.2Q42.1 54 40.5 51.3Z" fill="#1f2937"/>')
    # eyes, brows, nose, mouth
    eye_ry = 4 if "lifting" in face else 3.4  # wide-eyed after the lift
    for x in (42, 58):
        add(f'<ellipse cx="{x}" cy="47" rx="4.2" ry="{eye_ry}" fill="#fff"/>')
        add(f'<circle cx="{x}" cy="47.3" r="2.5" fill="{eye}"/>')
        add(f'<circle cx="{x}" cy="47.3" r="1.1" fill="#111"/>')
        add(f'<circle cx="{x + 0.9}" cy="46.4" r=".6" fill="#fff"/>')
    if "makeup" in face:
        add('<path d="M37.6 46.2Q42 42.6 46.4 46.2M53.6 46.2Q58 42.6 62.4 46.2M38 44.6L36.8 43.4M62 44.6L63.2 43.4" '
            'fill="none" stroke="#111" stroke-width="1" stroke-linecap="round"/>')
    brows = "M37 39.5Q41.5 35 46 38.5M54 38.5Q58.5 35 63 39.5" if "lifting" in face else "M37 41Q42 38.5 46 40.5M54 40.5Q58 38.5 63 41"
    add(f'<path d="{brows}" fill="none" stroke="{hair}" stroke-width="2.2" stroke-linecap="round"/>')
    if "pierce_brow" in face:
        add(f'<path d="M61.6 37.6L62.6 41.8" stroke="{SILVER}" stroke-width=".7"/>'
            f'<circle cx="61.6" cy="37.6" r=".9" fill="{SILVER}"/><circle cx="62.6" cy="41.8" r=".9" fill="{SILVER}"/>')
    add('<path d="M50 49Q48 55 50 56Q52 56.5 53 55" fill="none" stroke="#000" stroke-opacity=".25" '
        'stroke-width="1.5" stroke-linecap="round"/>')
    if "pierce_nose" in face:
        add(f'<circle cx="52.8" cy="54.2" r="1" fill="{SILVER}" stroke="#6b7280" stroke-width=".3"/>')
    if "makeup" in face:
        add('<path d="M44 61Q47 59.4 50 60.5Q53 59.4 56 61Q50 66.6 44 61Z" fill="#dc2626"/>')
    elif "lifting" in face:
        add('<path d="M42.5 61.5Q50 63.4 57.5 61.5" fill="none" stroke="#7a2e2e" stroke-width="2" stroke-linecap="round"/>')
    else:
        add('<path d="M44 61Q50 65.5 56 61" fill="none" stroke="#7a2e2e" stroke-width="2" stroke-linecap="round"/>')
    if face & {"moustache", "goatee", "beard"}:
        add(f'<path d="M41.5 59.5Q46 56 50 58Q54 56 58.5 59.5Q55 61.5 50 60.3Q45 61.5 41.5 59.5Z" fill="{hair}"/>')
    if "pierce_lip" in face:
        add(f'<circle cx="53.2" cy="64" r="1.5" fill="none" stroke="{SILVER}" stroke-width=".9"/>')
    if "mask" in face:  # FFP2: folded white mask with nose clip and ear loops
        add('<path d="M35.5 61.5L30.5 50M35 54L30.5 48.5" fill="none" stroke="#e7e5e4" stroke-width=".9"/>'
            '<path d="M64.5 61.5L69.5 50M65 54L69.5 48.5" fill="none" stroke="#e7e5e4" stroke-width=".9"/>')
        add('<path d="M34 53Q50 47 66 53L64.5 63Q57 72.5 50 72.5Q43 72.5 35.5 63Z" fill="#f8f8f6" stroke="#d6d3d1" stroke-width=".6"/>')
        add('<path d="M50 49.5V72.3M35 58Q50 55 65 58" fill="none" stroke="#d6d3d1" stroke-width=".7"/>'
            '<path d="M45 50.6Q50 49 55 50.6" fill="none" stroke="#a8a29e" stroke-width="1"/>')
    # hair in front
    if hat != "turban":
        if style in ("buzz", "undercut"):
            add(f'<path d="M28 46C25 12 75 12 72 46C70 37 62 31 50 31C38 31 30 37 28 46Z" fill="{hair}" opacity=".5"/>')
        if style == "undercut":
            add(f'<path d="M31 37C29 15 73 13 71 33C66 27 56 27 47 31C41 33 35 36 31 37Z" fill="{hair}"/>')
        elif style in ("short", "bun", "mullet"):
            add(f'<path d="M28 47C25 12 75 12 72 47C70 38 64 31 56 30C48 32 38 32 32 37C30 40 29 43 28 47Z" fill="{hair}"/>')
        elif style in ("side", "long"):
            add(f'<path d="M27 50C23 11 77 11 73 50C71 39 67 31 61 28C54 35 41 35 33 39C30 42 28 46 27 50Z" fill="{hair}"/>')
        elif style == "braid":
            add(f'<path d="M28 46C25 12 75 12 72 46C70 34 60 28 50 28C40 28 30 34 28 46Z" fill="{hair}"/>')
        elif style == "bob":
            add(f'<path d="M28 44C27 13 73 13 72 44L71 38Q50 33 29 38Z" fill="{hair}"/>')
        elif style in ("curls", "long_curls"):
            curls = ((31, 41, 6), (33, 33, 7), (39, 27, 7), (46, 24, 7), (54, 24, 7), (61, 27, 7), (67, 33, 7), (69, 41, 6))
            if tall_hat:  # only the curls below the hat
                curls = curls[:1] + curls[-1:]
            for x, y, r in curls:
                add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{hair}"/>')
        elif style == "afro":
            add(f'<path d="M28 43C27 12 73 12 72 43Q60 33 50 34Q40 33 30 42Z" fill="{hair}"/>')
        elif style == "mohawk":
            add(f'<path d="M29 44C25 12 75 12 71 44C66 36 58 32 50 32C42 32 34 36 30 44Z" fill="{hair}" opacity=".45"/>')
            if top_free:
                add(f'<path d="M44 34L44 9L49 15L53 7L56 15L56 34Q50 31 44 34Z" fill="{hair}"/>')
    if "pierce_ear" in face:
        add(f'<g fill="none" stroke="{SILVER}" stroke-width=".9"><circle cx="71" cy="54.6" r="1.7"/>'
            '<circle cx="29" cy="54.6" r="1.7"/></g>')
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
    elif g == "monocle":
        add('<circle cx="58" cy="47" r="6.3" fill="#fff" fill-opacity=".15" stroke="#c8a24a" stroke-width="1.6"/>'
            '<path d="M63.6 50Q68.5 61 63 73" fill="none" stroke="#c8a24a" stroke-width=".7"/>')
    if g in ("round", "square", "sun"):
        add(f'<path d="M48 46Q50 44.5 52 46M35 46L30 45M65 46L70 45" fill="none" stroke="{LINE}" stroke-width="1.8"/>')
    # headwear, branded with the noxt! lettering
    if hat == "cap":  # black baseball cap: six panels, top button, curved bill
        add('<path d="M27 39C27 12 73 12 73 39Z" fill="#1a1a1a"/>')
        add('<path d="M50 14V38M50 14Q38 19 34.5 39M50 14Q62 19 65.5 39" fill="none" stroke="#333" stroke-width=".8"/>')
        add('<circle cx="50" cy="13.6" r="2.1" fill="#2e2e2e"/>')
        add('<path d="M23 39.5Q50 32 77 39.5Q79.5 45.5 71 46.5Q50 41.5 29 46.5Q20.5 45.5 23 39.5Z" fill="#0b0b0b"/>')
        add('<path d="M27 44.6Q50 39.6 73 44.6" fill="none" stroke="#3a3a3a" stroke-width=".7"/>')
        add(logo(50, 29, 16, "#fff"))
    elif hat == "beanie":  # neon green
        add('<path d="M26 42C26 11 74 11 74 42Z" fill="#39ff14"/>')
        add('<path d="M38 14Q36 28 37 38M50 11V38M62 14Q64 28 63 38" fill="none" stroke="#000" stroke-opacity=".1" stroke-width="1"/>')
        add('<rect x="24" y="34" width="52" height="11" rx="4" fill="#2ed60f"/>')
        add('<circle cx="50" cy="11" r="5.5" fill="#39ff14" stroke="#2ed60f" stroke-width="1.2"/>')
        add(logo(50, 39.5, 15, "#111"))
    elif hat == "headband":
        add('<path d="M29 37Q50 27 71 37L71 42Q50 32 29 42Z" fill="#ef4444"/>')
        add(logo(50, 34.5, 11, "#fff"))
    elif hat == "hairband":
        add('<path d="M28.5 46C26 21 74 21 71.5 46" fill="none" stroke="#ec4899" stroke-width="2.6" stroke-linecap="round"/>')
        add('<path d="M36 26L27.5 20.5L28.5 31.5ZM36 26L44.5 20.5L43.5 31.5Z" fill="#ec4899" stroke="#be185d" '
            'stroke-width=".9" stroke-linejoin="round"/>')
        add('<circle cx="36" cy="26" r="2.4" fill="#be185d"/>')
    elif hat == "turban":
        add('<path d="M25 43C20 12 40 5 50 7C60 5 80 12 75 43Q50 33 25 43Z" fill="#1e3a8a"/>')
        add('<path d="M27 30Q42 15 60 9M29 38Q48 24 73 22M26 41Q50 30 75 33" fill="none" stroke="#162c69" '
            'stroke-width="1.8" stroke-linecap="round"/>')
        add(logo(50, 25, 14, "#fff"))
    elif hat == "cowboy":
        add('<ellipse cx="50" cy="32" rx="38" ry="6.5" fill="#7c4a24"/>')
        add('<path d="M33 32C32 10 40 8 50 13C60 8 68 10 67 32Z" fill="#8b5a2b"/>')
        add('<path d="M33.5 26.5H66.5V31H33.5Z" fill="#3f2716"/>')
        add(logo(50, 28.8, 11, "#fff"))
    elif hat == "crown":
        add('<path d="M32 31L33 13L41.5 22L50 9L58.5 22L67 13L68 31Z" fill="#f4c430" stroke="#b48e14" stroke-width="1.5" '
            'stroke-linejoin="round"/>')
        add('<circle cx="50" cy="21" r="2.2" fill="#ef4444"/><circle cx="40.5" cy="25" r="1.6" fill="#3b82f6"/>'
            '<circle cx="59.5" cy="25" r="1.6" fill="#22c55e"/>')
        add(logo(50, 28.3, 10, "#7a5c0e"))
    if full:
        return ('<svg class="k-figure-svg" viewBox="6 2 88 200" xmlns="http://www.w3.org/2000/svg" '
                'aria-hidden="true" focusable="false">' + "".join(parts) + "</svg>")
    return ('<svg class="k-avatar-svg" viewBox="9 6 82 82" xmlns="http://www.w3.org/2000/svg" '
            'aria-hidden="true" focusable="false">' + "".join(parts) + "</svg>")
