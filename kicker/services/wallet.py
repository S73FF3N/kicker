"""Spending Kickcoins: shop purchases and bookings for stakes and winnings.

Earned Kickcoins are derived (:mod:`coins`); everything here is stored as a
:class:`CoinTransaction`, survives ``kicker_recompute`` and counts into the
balance. A later correction of a match can push a balance below zero; nothing
is taken back then, the player just cannot spend until it is positive again.
"""

from django.db import transaction

from .. import shop
from .coins import balance
from .lineup import RuleError


def book(player, amount, kind, reason, item="", match=None):
    from ..models import CoinTransaction

    return CoinTransaction.objects.create(player=player, amount=amount, kind=kind, reason=reason, item=item,
                                          match=match)


@transaction.atomic
def spend(player, amount, kind, reason, item="", match=None):
    """Book ``-amount`` if the player can afford it, else raise RuleError."""
    from ..models import Player

    if player is None:
        raise RuleError("Verknüpfe zuerst dein Konto mit einem Spieler.")
    Player.objects.select_for_update().filter(pk=player.pk).first()  # one purchase at a time per player
    have = balance(player)
    if amount > have:
        raise RuleError(f"Dafür fehlen dir {amount - have} Kickcoins (Kontostand: {have}).")
    return book(player, -amount, kind, reason, item, match)


WARDROBE_SOURCE = "kicker_shop"


def _wardrobe(player):
    from avatars.services import wardrobe

    return wardrobe(player.user) if player and player.user_id else set()


def owned(player):
    """Keys of bought shop items ("frame:gold", "unlock:motto", ...)."""
    from ..models import CoinTransaction

    if player is None:
        return set()
    return set(CoinTransaction.objects.filter(player=player, kind=CoinTransaction.SHOP)
               .exclude(item="").values_list("item", flat=True))


def _save_cosmetics(player, **changes):
    cosmetics = dict(player.cosmetics or {})
    for key, value in changes.items():
        if value:
            cosmetics[key] = value
        else:
            cosmetics.pop(key, None)
    player.cosmetics = cosmetics
    player.save(update_fields=["cosmetics"])


def _wear_outfit(player, slot, key):
    from .. import avatar

    config = avatar.clean(player.avatar_config)
    config[slot] = key or avatar.DEFAULT[slot]
    player.avatar = config
    player.save(update_fields=["avatar"])


SLOT_LABELS = {"frame": "Rahmen", "background": "Hintergrund", **shop.OUTFIT_SLOTS}


@transaction.atomic
def buy(player, slot, key):
    """Buy a frame, background or outfit piece and wear it right away."""
    from ..models import CoinTransaction

    it = shop.item(slot, key)
    if it is None:
        raise RuleError("Diesen Artikel gibt es nicht.")
    code = f"{slot}:{key}"
    if code in owned(player) or (slot in shop.OUTFIT_SLOTS and code in _wardrobe(player)):
        raise RuleError("Den hast du schon.")
    spend(player, it.price, CoinTransaction.SHOP, f"{SLOT_LABELS[slot]} {it.name}", item=code)
    if slot in shop.OUTFIT_SLOTS:
        if player.user_id:  # the shared wardrobe: wearable in the other noxt! apps too
            from avatars.services import add_to_wardrobe

            add_to_wardrobe(player.user, code, WARDROBE_SOURCE)
        _wear_outfit(player, slot, key)
    else:
        _save_cosmetics(player, **{slot: key})


def wear(player, slot, key):
    """Put on a bought item, or take it off (key ""; outfit: back to the standard piece)."""
    from .unlocks import unlocked

    if slot not in ("frame", "background", *shop.OUTFIT_SLOTS):
        raise RuleError("Unbekannte Auswahl.")
    if slot in shop.OUTFIT_SLOTS:
        if key and not shop.outfit_allowed(unlocked(player), slot, key):
            raise RuleError(shop.EARNED.get((slot, key), "Das musst du erst kaufen."))
        _wear_outfit(player, slot, key)
        return
    if key and f"{slot}:{key}" not in owned(player):
        raise RuleError("Den musst du erst kaufen.")
    _save_cosmetics(player, **{slot: key})


@transaction.atomic
def set_name_color(player, colour):
    from ..models import CoinTransaction

    if colour and colour not in dict(shop.NAME_COLORS):
        raise RuleError("Diese Farbe gibt es nicht.")
    if shop.UNLOCK_NAME_COLOR not in owned(player):
        if not colour:
            return
        spend(player, shop.NAME_COLOR_PRICE, CoinTransaction.SHOP, "Namensfarbe freigeschaltet",
              item=shop.UNLOCK_NAME_COLOR)
    _save_cosmetics(player, name_color=colour)


@transaction.atomic
def set_motto(player, text):
    """First motto: unlock price; every later change: change price. Removing is free."""
    from ..models import CoinTransaction

    text = " ".join((text or "").split())[: shop.MOTTO_MAX_LENGTH]
    if text == player.motto:
        return
    if text:
        if shop.UNLOCK_MOTTO not in owned(player):
            spend(player, shop.MOTTO_PRICE, CoinTransaction.SHOP, "Profil-Spruch freigeschaltet",
                  item=shop.UNLOCK_MOTTO)
        else:
            spend(player, shop.MOTTO_CHANGE_PRICE, CoinTransaction.MOTTO, "Profil-Spruch geändert")
    _save_cosmetics(player, motto=text)
