"""Read-only statistics: leaderboard and player profiles."""

from collections import defaultdict
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from ..constants import OWN_GOAL, PROVISIONAL_MATCHES, SHOT_TYPES
from ..models import Match, MatchEvent, Player, RatingSnapshot
from .rating import DEFAULT_RATING


def current_ratings():
    """player_id -> latest RatingSnapshot."""
    latest = {}
    for snap in RatingSnapshot.objects.order_by("played_at", "id"):
        latest[snap.player_id] = snap
    return latest


def _player_matches(player):
    return Match.objects.filter(
        Q(blue_defender=player) | Q(blue_attacker=player) | Q(red_defender=player) | Q(red_attacker=player),
        status=Match.FINISHED,
    ).select_related("blue_defender", "blue_attacker", "red_defender", "red_attacker")


def leaderboard(trend_days=7):
    latest = current_ratings()
    since = timezone.now() - timedelta(days=trend_days)
    counts = defaultdict(lambda: {"matches": 0, "wins": 0, "trend": 0})
    for snap in RatingSnapshot.objects.select_related("match"):
        c = counts[snap.player_id]
        c["matches"] += 1
        if snap.match.winner == snap.match.team_of(snap.player_id):
            c["wins"] += 1
        if snap.played_at >= since:
            c["trend"] += snap.delta

    rows = []
    for player in Player.objects.filter(active=True, pk__in=latest.keys()):
        c = counts[player.pk]
        rows.append(
            {
                "player": player,
                "rating": latest[player.pk].rating,
                "matches": c["matches"],
                "wins": c["wins"],
                "win_rate": round(100 * c["wins"] / c["matches"]) if c["matches"] else 0,
                "trend": c["trend"],
                "trend_abs": abs(c["trend"]),
                "provisional": c["matches"] < PROVISIONAL_MATCHES,
            }
        )
    rows.sort(key=lambda r: (r["provisional"], -r["rating"]))
    for i, row in enumerate(rows, start=1):
        row["rank"] = i
    return rows


def player_profile(player):
    snaps = list(RatingSnapshot.objects.filter(player=player).select_related("match"))
    rating = snaps[-1].rating if snaps else DEFAULT_RATING

    matches = list(_player_matches(player).order_by("-ended_at", "-id"))
    wins = losses = draws = 0
    partners = defaultdict(lambda: {"games": 0, "wins": 0})
    opponents = defaultdict(lambda: {"games": 0, "losses": 0})
    for m in matches:
        team = m.team_of(player)
        mates = m.blue_players if team == "blue" else m.red_players
        opps = m.red_players if team == "blue" else m.blue_players
        partner = next(p for p in mates if p.pk != player.pk)
        won = m.winner == team
        if m.winner is None:
            draws += 1
        elif won:
            wins += 1
        else:
            losses += 1
        partners[partner]["games"] += 1
        partners[partner]["wins"] += int(won)
        for o in opps:
            opponents[o]["games"] += 1
            opponents[o]["losses"] += int(m.winner is not None and not won)

    goals = MatchEvent.objects.filter(
        kind=MatchEvent.GOAL, scorer=player, match__status=Match.FINISHED
    )
    shot_counts = {key: 0 for key in SHOT_TYPES}
    for shot in goals.values_list("shot_type", flat=True):
        if shot in shot_counts:
            shot_counts[shot] += 1
    own_goals = shot_counts.pop(OWN_GOAL)
    shots = [
        {"key": key, "label": SHOT_TYPES[key][0], "count": count}
        for key, count in shot_counts.items()
    ]

    def ranked(items, key):
        out = [{"player": p, **v} for p, v in items.items() if v["games"] >= 2]
        return sorted(out, key=key)[:3]

    best_partners = ranked(partners, key=lambda r: (-r["wins"] / r["games"], -r["games"]))
    for r in best_partners:
        r["rate"] = round(100 * r["wins"] / r["games"])
    nemeses = ranked(opponents, key=lambda r: (-r["losses"] / r["games"], -r["games"]))
    for r in nemeses:
        r["rate"] = round(100 * r["losses"] / r["games"])

    # current winning/losing streak
    streak = 0
    for m in matches:
        if m.winner is None:
            continue
        won = m.winner == m.team_of(player)
        if streak == 0:
            streak = 1 if won else -1
        elif (streak > 0) == won:
            streak += 1 if won else -1
        else:
            break

    played = wins + losses
    return {
        "player": player,
        "rating": rating,
        "provisional": len(snaps) < PROVISIONAL_MATCHES,
        "matches": matches,
        "match_count": len(matches),
        "wins": wins,
        "losses": losses,
        "draws": draws,
        "win_rate": round(100 * wins / played) if played else 0,
        "goals": sum(shot_counts.values()),
        "own_goals": own_goals,
        "shots": shots,
        "best_partners": best_partners,
        "nemeses": nemeses,
        "streak": streak,
        "rating_history": [
            {"date": s.played_at.isoformat(), "rating": s.rating, "match": s.match_id} for s in snaps
        ],
        "peak_rating": max((s.rating for s in snaps), default=rating),
    }


def rating_changes(match):
    """player_id -> RatingSnapshot for one match."""
    return {s.player_id: s for s in match.ratings.all()}
