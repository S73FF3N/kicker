"""Tischpflege: one player looks after the table, once per calendar week.

The session itself is source data (:class:`TableCare`); the Kickcoins
(``coins.COIN_TABLE_CARE``), badges and XP follow from it when the progress is
recomputed.
"""

from collections import Counter

from django.db import IntegrityError, transaction
from django.utils import timezone

from .lineup import RuleError
from .progress import recompute_progress
from ..tenancy import is_kicker_admin


def this_week():
    """The table care of the running calendar week, or None."""
    from ..models import TableCare

    return TableCare.objects.select_related("player").filter(week_start=TableCare.week_of(timezone.now())).first()


def record(player, note=""):
    from ..models import TableCare

    if player is None:
        raise RuleError("Verknüpfe zuerst dein Konto mit einem Spieler.")
    done = this_week()
    if done:
        raise RuleError(f"Diese Woche hat {done.player} den Tisch schon gepflegt. Nächste Woche bist du dran!")
    try:
        with transaction.atomic():
            care = TableCare.objects.create(player=player, done_at=timezone.now(), note=note.strip())
    except IntegrityError:  # two people at the same moment
        raise RuleError("Diese Woche wurde der Tisch gerade schon gepflegt.") from None
    recompute_progress()
    return care


def can_withdraw(care, user):
    """The player who entered it may undo it during the same week; the organisation's admins always."""
    if care is None or not user.is_authenticated:
        return False
    if is_kicker_admin(user, care.organization_id):
        return True
    return care.player.user_id == user.pk and care.week_start == care.week_of(timezone.now())


def withdraw(care, user):
    if not can_withdraw(care, user):
        raise RuleError("Diese Tischpflege kannst du nicht zurücknehmen.")
    care.delete()
    recompute_progress()


def history(limit=12):
    from ..models import TableCare

    return list(TableCare.objects.select_related("player").order_by("-done_at")[:limit])


def ranking():
    """[(player, count)] most table care sessions first."""
    from ..models import Player, TableCare

    counts = Counter(TableCare.objects.values_list("player_id", flat=True))
    players = Player.objects.in_bulk(counts)
    return [(players[pid], n) for pid, n in counts.most_common()]


def player_counters(player):
    """Values of the badge counters ``cares`` and ``care_streak`` (run of consecutive weeks)."""
    weeks = list(player.table_cares.order_by("week_start").values_list("week_start", flat=True))
    streak = 0
    for i, week in enumerate(weeks):
        streak = streak + 1 if i and (week - weeks[i - 1]).days == 7 else 1
    return {"cares": len(weeks), "care_streak": streak}
