"""Kickcoin shop catalogue: avatar frames and backgrounds, profile motto and
name colour. Pure data; buying is in :mod:`services.wallet`.

Everything is cosmetic: nothing here touches rating, XP or badges. The
chosen items live in ``Player.cosmetics`` and are drawn with CSS classes
(``k-frame-*``, ``k-bg-*``, ``k-nc-*`` in kicker.css), so only keys from this
catalogue ever reach the page.
"""

from dataclasses import dataclass

from . import avatar


@dataclass(frozen=True)
class Item:
    key: str
    name: str
    price: int
    slot: str  # "frame", "background", or an outfit slot ("top", "bottom", "shoes")


FRAMES = [
    Item("bronze", "Bronze", 100, "frame"),
    Item("silver", "Silber", 200, "frame"),
    Item("neon", "noxt!-Neon", 250, "frame"),
    Item("gold", "Gold", 350, "frame"),
    Item("rainbow", "Regenbogen", 400, "frame"),
    Item("flame", "Flammen", 500, "frame"),
]

# Plain colours are cheap, motifs cost more.
BACKGROUNDS = [
    Item("red", "Rot", 50, "background"),
    Item("orange", "Orange", 50, "background"),
    Item("yellow", "Gelb", 50, "background"),
    Item("green", "Grün", 50, "background"),
    Item("teal", "Türkis", 50, "background"),
    Item("blue", "Blau", 50, "background"),
    Item("purple", "Lila", 50, "background"),
    Item("pink", "Pink", 50, "background"),
    Item("sunset", "Sonnenuntergang", 200, "background"),
    Item("stadium", "Stadion", 250, "background"),
    Item("night", "Nachthimmel", 250, "background"),
    Item("noxt", "noxt!-Streifen", 250, "background"),
]

# Name colours: one unlock, then the colour can be changed for free.
NAME_COLOR_PRICE = 150
NAME_COLORS = [
    ("gold", "Gold"), ("red", "Rot"), ("orange", "Orange"), ("green", "Grün"), ("neon", "Neongrün"),
    ("teal", "Türkis"), ("blue", "Blau"), ("purple", "Lila"), ("pink", "Pink"),
]

MOTTO_PRICE = 50  # unlock, including the first text
MOTTO_CHANGE_PRICE = 20
MOTTO_MAX_LENGTH = 60

# Avatar outfit: the first piece of each slot is the free standard (noxt!-Shirt,
# neon shorts, barefoot); everything else is bought once and then worn freely.
OUTFIT_SLOTS = {"top": "Oberteil", "bottom": "Hose", "shoes": "Schuhe"}
OUTFIT_PRICES = {
    "top": {"shirtless": 30, "bikini": 60, "stripes": 60, "office": 100, "hawaii": 120, "jersey": 150,
            "hoodie": 150, "goalie": 150, "xmas": 150, "leather": 200, "tux": 300, "gold": 500},
    "bottom": {"jeans": 60, "joggers": 60, "bikini_bottom": 60, "swim": 80, "suit": 100, "kilt": 120,
               "golf": 150, "lederhose": 200},
    "shoes": {"slides": 50, "sneakers": 80, "boots": 80, "slippers": 100, "cleats": 120, "patent": 150,
              "cowboy_boots": 150, "rollerskates": 250},
}


def _outfit(slot):
    return sorted((Item(value, label, OUTFIT_PRICES[slot][value], slot)
                   for value, label, _ in avatar.OPTIONS[slot][1][1:]), key=lambda i: i.price)


TOPS, BOTTOMS, SHOES = _outfit("top"), _outfit("bottom"), _outfit("shoes")

ITEMS = {f"{i.slot}:{i.key}": i for i in FRAMES + BACKGROUNDS + TOPS + BOTTOMS + SHOES}
UNLOCK_NAME_COLOR = "unlock:name_color"
UNLOCK_MOTTO = "unlock:motto"


def item(slot, key):
    return ITEMS.get(f"{slot}:{key}")


def outfit_allowed(owned, slot, key):
    """May a player with these bought items wear this outfit piece?"""
    return key == avatar.DEFAULT[slot] or f"{slot}:{key}" in owned


def avatar_classes(cosmetics):
    c = cosmetics or {}
    out = []
    if item("frame", c.get("frame")):
        out.append(f"k-frame k-frame-{c['frame']}")
    if item("background", c.get("background")):
        out.append(f"k-bg k-bg-{c['background']}")
    return " ".join(out)


def name_class(cosmetics):
    colour = (cosmetics or {}).get("name_color")
    return f"k-nc k-nc-{colour}" if colour in dict(NAME_COLORS) else ""
