"""Kickcoins, the in-game currency.

Like XP, Kickcoins are derived from the match history and rebuilt by
``recompute_all``; nothing can be spent yet. Sources:

* **Spielen** - per counted match 3, a win +2, the first match of the day +2
  (only the first ``DAILY_MATCH_LIMIT`` matches of a day), and 10 x the new
  level on every level-up.
* **Badges** - a new badge 10 / 25 / 50 (common / rare / epic), a repeat of a
  repeatable badge 2 / 5 / 10.
* **Für die Liga** - recording a match live +2 (whoever operated the live
  screen), confirming a result someone else entered +1, a new pairing +3,
  playing a matchmaker "Bewährungsprobe" +10 for the challenged player (+2 for
  the other three) and a game from the matchmaker queue +2 for everyone.
* **Tischpflege** - cleaning the surface and the balls, oiling the rods and
  levelling the table: +20, once per calendar week for the whole table.
"""

from collections import defaultdict

from django.utils import timezone

from ..gamification import BADGES_BY_KEY

COIN_MATCH = 3
COIN_WIN = 2
COIN_FIRST_OF_DAY = 2
COIN_PER_LEVEL = 10  # x the level reached
COIN_BADGE_NEW = {"common": 10, "rare": 25, "epic": 50}
COIN_BADGE_REPEAT = {"common": 2, "rare": 5, "epic": 10}
COIN_LIVE_RECORDED = 2
COIN_CONFIRMED = 1
COIN_NEW_PAIRING = 3
COIN_PROOF = 10
COIN_PROOF_OTHERS = 2
COIN_QUEUE = 2
COIN_TABLE_CARE = 20
DAILY_MATCH_LIMIT = 5

PLAY, LEVEL, BADGE, LEAGUE, CARE = "play", "level", "badge", "league", "care"

RULES = [  # for the explanation in the profile
    ("Gewertetes Spiel", f"{COIN_MATCH}"),
    ("Sieg", f"+{COIN_WIN}"),
    ("Erstes Spiel des Tages", f"+{COIN_FIRST_OF_DAY}"),
    ("Level-Aufstieg", f"{COIN_PER_LEVEL} × neues Level"),
    ("Neues Badge (gewöhnlich / selten / episch)", "{common} / {rare} / {epic}".format(**COIN_BADGE_NEW)),
    ("Badge wiederholt", "{common} / {rare} / {epic}".format(**COIN_BADGE_REPEAT)),
    ("Spiel live erfasst (wer den Live-Bildschirm bedient)", f"+{COIN_LIVE_RECORDED}"),
    ("Ergebnis eines anderen bestätigt", f"+{COIN_CONFIRMED}"),
    ("Neue Paarung (erstes Spiel mit einem Partner)", f"+{COIN_NEW_PAIRING}"),
    ("Bewährungsprobe des Matchmakers gespielt", f"+{COIN_PROOF} (Mitspieler +{COIN_PROOF_OTHERS})"),
    ("Spiel aus dem Matchmaker-Spielplan", f"+{COIN_QUEUE}"),
    ("Tischpflege (einmal pro Woche für den ganzen Tisch)", f"+{COIN_TABLE_CARE}"),
]


def build_entries(xp_entries):
    """CoinEntry field dicts from the replayed XP entries (see progress.replay_history)."""
    from ..models import Match, Player, TableCare

    user_player = dict(Player.objects.exclude(user=None).values_list("user_id", "pk"))
    entries = []

    def add(pid, match, kind, reason, amount, at, care=None):
        entries.append({"player_id": pid, "match": match, "care": care, "kind": kind, "reason": reason,
                        "amount": amount, "earned_at": at})

    per_day = defaultdict(int)  # (player, local date) -> counted matches so far
    for e in xp_entries:
        pid, match, at = e["player_id"], e["match"], e["earned_at"]
        care = e.get("care")
        labels = {item["label"] for item in e["breakdown"]}
        if "Spiel" in labels:  # the player took part (not only the "Platz 1" award)
            day = timezone.localtime(at).date()
            per_day[pid, day] += 1
            if per_day[pid, day] <= DAILY_MATCH_LIMIT:
                add(pid, match, PLAY, "Spiel", COIN_MATCH, at, care)
                if "Sieg" in labels:
                    add(pid, match, PLAY, "Sieg", COIN_WIN, at, care)
                if "Erstes Spiel des Tages" in labels:
                    add(pid, match, PLAY, "Erstes Spiel des Tages", COIN_FIRST_OF_DAY, at, care)
            elif per_day[pid, day] == DAILY_MATCH_LIMIT + 1:
                add(pid, match, PLAY, f"Tageslimit: ab dem {DAILY_MATCH_LIMIT + 1}. Spiel keine Spiel-Kickcoins", 0, at, care)
        for item in e["breakdown"]:
            key = item.get("badge")
            if not key:
                continue
            badge = BADGES_BY_KEY[key]
            if item.get("repeat"):
                add(pid, match, BADGE, f"Badge {badge.name} ({item['count']}×)", COIN_BADGE_REPEAT[badge.rarity], at, care)
            else:
                add(pid, match, BADGE, f"Badge {badge.name} (neu)", COIN_BADGE_NEW[badge.rarity], at, care)
            if key == "first_contact":
                add(pid, match, LEAGUE, "Neue Paarung", COIN_NEW_PAIRING, at, care)
        for level in range(e["level_before"] + 1, e["level_after"] + 1):
            add(pid, match, LEVEL, f"Level {level} erreicht", COIN_PER_LEVEL * level, at, care)

    for match in Match.objects.counted().order_by("ended_at", "id"):
        at = match.ended_at
        if match.mode == Match.MODE_LIVE and match.created_by_id in user_player:
            add(user_player[match.created_by_id], match, LEAGUE, "Spiel live erfasst", COIN_LIVE_RECORDED, at)
        if (match.confirmed_by_id in user_player and match.confirmed_by_id != match.created_by_id):
            add(user_player[match.confirmed_by_id], match, LEAGUE, "Ergebnis bestätigt", COIN_CONFIRMED,
                match.confirmed_at or at)
        if match.origin == Match.ORIGIN_PROOF and match.proof_player_id in match.lineup:
            for pid in match.lineup:
                if pid == match.proof_player_id:
                    add(pid, match, LEAGUE, "Bewährungsprobe gespielt", COIN_PROOF, at)
                else:
                    add(pid, match, LEAGUE, "Bei einer Bewährungsprobe mitgespielt", COIN_PROOF_OTHERS, at)
        elif match.origin == Match.ORIGIN_QUEUE:
            for pid in match.lineup:
                add(pid, match, LEAGUE, "Spiel aus dem Matchmaker-Spielplan", COIN_QUEUE, at)
    for care in TableCare.objects.all():
        add(care.player_id, None, CARE, "Tischpflege", COIN_TABLE_CARE, care.done_at, care)
    return entries


def balances(player_ids=None):
    """player_id -> Kickcoins: earned (derived) plus spent / won (CoinTransaction)."""
    from django.db.models import Sum

    from ..models import CoinEntry, CoinTransaction

    totals = defaultdict(int)
    for model in (CoinEntry, CoinTransaction):
        qs = model.objects.all()
        if player_ids is not None:
            qs = qs.filter(player_id__in=player_ids)
        for r in qs.values("player_id").annotate(total=Sum("amount")):
            totals[r["player_id"]] += r["total"] or 0
    return dict(totals)


def balance(player):
    return balances([player.pk]).get(player.pk, 0)


def match_coins(match):
    """player_id -> Kickcoins earned in this match."""
    from django.db.models import Sum

    return {r["player_id"]: r["total"] for r in
            match.coin_entries.values("player_id").annotate(total=Sum("amount"))}


TRANSACTION_ICONS = {"shop": "🛒", "motto": "💬", "challenge": "⚔️", "bounty": "🎯", "bet": "🎲"}


def ledger(player, limit=None):
    """[{title, url, earned_at, total, items}] newest first.

    Earned Kickcoins are grouped per match (or table care); purchases, stakes
    and winnings are one row each.
    """
    from django.urls import reverse

    from ..models import CoinEntry, CoinTransaction

    groups = {}
    qs = CoinEntry.objects.filter(player=player).select_related(
        "match", "care", "match__blue_defender", "match__blue_attacker", "match__red_defender", "match__red_attacker",
    ).order_by("-earned_at", "-id")
    for entry in qs:
        key = entry.match_id or (f"c{entry.care_id}" if entry.care_id else f"e{entry.pk}")
        group = groups.get(key)
        if group is None:
            if entry.match:
                m = entry.match
                title = (f"{m.blue_defender.display_name} & {m.blue_attacker.display_name} {m.score_blue}:{m.score_red} "
                         f"{m.red_defender.display_name} & {m.red_attacker.display_name}")
                url = reverse("kicker:match", args=[m.pk])
            elif entry.care:
                title, url = f"🧹 Tischpflege {entry.care.week_label}", reverse("kicker:care")
            elif entry.kind == BADGE:
                title, url = "🏅 Badge", reverse("kicker:badges")
            else:
                title, url = "Bonus", ""
            group = groups[key] = {"title": title, "url": url, "earned_at": entry.earned_at, "total": 0, "items": []}
        group["total"] += entry.amount
        group["items"].append(entry)
    rows = list(groups.values())
    for row in rows:
        row["items"].reverse()  # in the order they were earned
    for t in CoinTransaction.objects.filter(player=player):
        url = reverse("kicker:shop") if t.kind in ("shop", "motto") else reverse("kicker:wagers")
        rows.append({"title": f"{TRANSACTION_ICONS.get(t.kind, '')} {t.get_kind_display()}", "url": url,
                     "earned_at": t.created_at, "total": t.amount, "items": [t]})
    rows.sort(key=lambda r: r["earned_at"], reverse=True)
    return rows[:limit] if limit else rows
