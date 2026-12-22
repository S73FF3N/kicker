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
OUTFIT_SLOTS = {"top": "Oberteil", "bottom": "Hose", "shoes": "Schuhe", "acc_hand": "Accessoire",
                "acc_neck": "Accessoire", "acc_body": "Accessoire", "acc_pet": "Begleiter", "species": "Tier-Avatar"}
OUTFIT_PRICES = {
    "top": {"shirtless": 30, "bikini": 60, "stripes": 60, "office": 100, "hawaii": 120, "jersey": 150,
            "hoodie": 150, "goalie": 150, "xmas": 150, "leather": 200, "tux": 300, "gold": 500},
    "bottom": {"jeans": 60, "joggers": 60, "bikini_bottom": 60, "swim": 80, "suit": 100, "kilt": 120,
               "golf": 150, "lederhose": 200},
    "shoes": {"slides": 50, "sneakers": 80, "boots": 80, "slippers": 100, "cleats": 120, "patent": 150,
              "cowboy_boots": 150, "rollerskates": 250},
    "acc_hand": {"ball": 50, "mug": 50, "foam_finger": 150, "mic": 150, "trophy": 400},
    "acc_neck": {"scarf": 80, "whistle": 80, "armband": 100, "cape": 300},
    "acc_body": {"sweatbands": 40, "bumbag": 60, "shinguards": 60, "backpack": 80},
    "acc_pet": {"duck": 100, "cat": 250, "dog": 250},
    "species": {"squirrel": 600, "lizard": 600, "panda": 800, "snake": 800, "giraffe": 1000},
}
FREE = {("acc_neck", "necklace")}  # was part of "Gesicht" before the accessories came
# Not for sale: unlocked by playing (services.unlocks); value = how to get it.
EARNED = {
    ("acc_hand", "oilcan"): "Badge „Tischflüsterer“ (20-mal Tischpflege)",
    ("acc_hand", "scepter"): "Level 20",
    ("acc_hand", "wanted"): "Badge „Meistgesucht“",
    ("acc_neck", "medal"): "Platz 1 der Rangliste – nur solange du oben stehst",
}
# Sold in another noxt! app (the Buzzinga quiz shop): not for Kickcoins, but wearable here once
# owned (shared wardrobe, see the app "avatars").
ELSEWHERE = {
    ("top", "labcoat"), ("top", "quiz_jacket"), ("top", "robe"),
    ("acc_hand", "buzzer"), ("acc_hand", "cards"), ("acc_hand", "magnifier"), ("acc_hand", "golden_mic"),
    ("acc_hand", "golden_buzzer"),
    ("acc_neck", "bowtie"), ("acc_neck", "crown_pin"),
    ("acc_pet", "owl"), ("acc_pet", "parrot"),
}
ACCESSORY_SLOTS = ("acc_hand", "acc_neck", "acc_body", "acc_pet")


def _outfit(slot):
    return sorted((Item(value, label, OUTFIT_PRICES[slot][value], slot)
                   for value, label, _ in avatar.OPTIONS[slot][1][1:] if value in OUTFIT_PRICES[slot]),
                  key=lambda i: i.price)


TOPS, BOTTOMS, SHOES = _outfit("top"), _outfit("bottom"), _outfit("shoes")
ACCESSORIES = [i for slot in ACCESSORY_SLOTS for i in _outfit(slot)]
ANIMALS = _outfit("species")
EARNED_ITEMS = [{"slot": slot, "key": key, "name": dict(avatar.choices(slot))[key], "requires": text}
                for (slot, key), text in EARNED.items()]

ITEMS = {f"{i.slot}:{i.key}": i for i in FRAMES + BACKGROUNDS + TOPS + BOTTOMS + SHOES + ACCESSORIES + ANIMALS}
UNLOCK_NAME_COLOR = "unlock:name_color"
UNLOCK_MOTTO = "unlock:motto"


def item(slot, key):
    return ITEMS.get(f"{slot}:{key}")


def outfit_allowed(unlocked, slot, key):
    """May a player with these bought or earned items (``"slot:key"`` codes) wear this piece?"""
    return key == avatar.DEFAULT[slot] or (slot, key) in FREE or f"{slot}:{key}" in unlocked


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
