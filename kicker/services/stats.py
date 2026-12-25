"""Read-only statistics: leaderboard and player profiles."""

from collections import defaultdict
from datetime import timedelta

from django.utils import timezone

from django.db.models import Q

from ..constants import OWN_GOAL, PROVISIONAL_MATCHES, SHOT_TYPES
from ..models import Match, MatchEvent, Player, RatingSnapshot
from . import care, roles
from .rating import DEFAULT_RATING, SCALE as RATING_SCALE


def current_ratings():
    """player_id -> latest RatingSnapshot."""
    latest = {}
    for snap in RatingSnapshot.objects.order_by("played_at", "id"):
        latest[snap.player_id] = snap
    return latest


def _player_matches(player):
    return (
        Match.objects.counted()
        .involving(player)
        .select_related("blue_defender", "blue_attacker", "red_defender", "red_attacker")
    )


def _counts():
    return defaultdict(lambda: {"matches": 0, "wins": 0, "trend": 0})


def _count(counts, pid, match, delta, since):
    c = counts[pid]
    c["matches"] += 1
    if match.winner == match.team_of(pid):
        c["wins"] += 1
    if match.ended_at >= since:
        c["trend"] += delta


def _board_rows(ratings, counts, min_matches):
    """Leaderboard rows from player_id -> displayed rating and the match counts."""
    from ..gamification import level_for_xp

    xp = player_xp()
    rows = []
    for player in Player.objects.filter(active=True, pk__in=ratings.keys()):
        c = counts[player.pk]
        rows.append(
            {
                "player": player,
                "rating": ratings[player.pk],
                "matches": c["matches"],
                "wins": c["wins"],
                "win_rate": round(100 * c["wins"] / c["matches"]) if c["matches"] else 0,
                "trend": c["trend"],
                "trend_abs": abs(c["trend"]),
                "level": level_for_xp(xp.get(player.pk, 0)),
                "provisional": c["matches"] < min_matches,
            }
        )
    rows.sort(key=lambda r: (r["provisional"], -r["rating"]))
    for i, row in enumerate(rows, start=1):
        row["rank"] = i
    return rows


def leaderboard(trend_days=7):
    """All-time leaderboard based on the stored rating snapshots."""
    latest = current_ratings()
    since = timezone.now() - timedelta(days=trend_days)
    counts = _counts()
    for snap in RatingSnapshot.objects.select_related("match"):
        _count(counts, snap.player_id, snap.match, snap.delta, since)
    ratings = {pid: snap.rating for pid, snap in latest.items()}
    return _board_rows(ratings, counts, PROVISIONAL_MATCHES)


def season_leaderboard(season, trend_days=7):
    """Leaderboard of one season: the season's matches rated from scratch.

    Everyone starts the season at the default rating, so the season ranking
    is not decided by the all-time rating carried over from earlier years.
    """
    from .rating import display_rating, rate_match, rated_matches

    since = timezone.now() - timedelta(days=trend_days)
    state, ratings, counts = {}, {}, _counts()
    for match in season.matches(rated_matches()):
        blue = [match.blue_defender_id, match.blue_attacker_id]
        red = [match.red_defender_id, match.red_attacker_id]
        before = {pid: display_rating(*state[pid]) if pid in state else DEFAULT_RATING for pid in blue + red}
        for pid, (mu, sigma) in rate_match(state, blue, red, match.score_blue, match.score_red).items():
            ratings[pid] = display_rating(mu, sigma)
            _count(counts, pid, match, ratings[pid] - before[pid], since)
    return _board_rows(ratings, counts, season.min_matches)


def season_state(season):
    """(player_id -> (mu, sigma), player_id -> rated matches) of a season so far."""
    from .rating import rate_match, rated_matches

    state, counts = {}, defaultdict(int)
    for match in season.matches(rated_matches()):
        blue = [match.blue_defender_id, match.blue_attacker_id]
        red = [match.red_defender_id, match.red_attacker_id]
        rate_match(state, blue, red, match.score_blue, match.score_red)
        for pid in blue + red:
            counts[pid] += 1
    return state, counts


def season_podium(season):
    """The three best placed (non-provisional) players of a season."""
    return [r for r in season_leaderboard(season) if not r["provisional"]][:3]


def season_titles(player):
    """Finished seasons that ``player`` won."""
    from ..models import Season

    return [s for s in Season.objects.filter(end_date__lt=timezone.localdate())
            if (podium := season_podium(s)) and podium[0]["player"].pk == player.pk]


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
        kind=MatchEvent.GOAL, scorer=player, match__status=Match.FINISHED, match__confirmation=Match.CONFIRMED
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
            {"date": s.played_at.isoformat(), "rating": s.rating, "match": s.match_id,
             "estimate": s.rating + round(3 * RATING_SCALE * s.sigma)} for s in snaps
        ],
        "peak_rating": max((s.rating for s in snaps), default=rating),
    }


def rating_changes(match):
    """player_id -> RatingSnapshot for one match."""
    return {s.player_id: s for s in match.ratings.all()}


# ------------------------------------------------------------------ gamification
def player_xp(player_ids=None):
    """player_id -> total XP."""
    from django.db.models import Sum

    from ..models import XPEntry

    qs = XPEntry.objects.all()
    if player_ids is not None:
        qs = qs.filter(player_id__in=player_ids)
    return {row["player_id"]: row["total"] for row in qs.values("player_id").annotate(total=Sum("xp"))}


def shot_counts(player_ids=None):
    """player_id -> Counter(shot_type) of live goals in finished matches (no own goals)."""
    qs = MatchEvent.objects.filter(kind=MatchEvent.GOAL, match__status=Match.FINISHED, match__confirmation=Match.CONFIRMED).exclude(
        shot_type=OWN_GOAL
    )
    if player_ids is not None:
        qs = qs.filter(scorer_id__in=player_ids)
    counts = defaultdict(lambda: defaultdict(int))
    for pid, shot in qs.values_list("scorer_id", "shot_type"):
        counts[pid][shot] += 1
    return counts


def _counted_goals():
    return MatchEvent.objects.filter(
        kind=MatchEvent.GOAL, match__status=Match.FINISHED, match__confirmation=Match.CONFIRMED
    ).exclude(shot_type=OWN_GOAL)


def rod_counts(player_ids=None):
    """player_id -> Counter(rod) of goals with a recorded rod (no own goals)."""
    qs = _counted_goals().exclude(scorer_rod="")
    if player_ids is not None:
        qs = qs.filter(scorer_id__in=player_ids)
    counts = defaultdict(lambda: defaultdict(int))
    for pid, rod in qs.values_list("scorer_id", "scorer_rod"):
        counts[pid][rod] += 1
    return counts


def crowns():
    """Crowns for the most goals per shot type and per rod.

    Returns key -> {"player", "count", "name", "kind"}, keyed by shot type
    (e.g. "snake") or rod (e.g. "goalie"). The first player to reach the
    leading count keeps the crown on a tie.
    """
    from ..gamification import CROWN_MIN_GOALS, CROWN_NAMES, ROD_CROWN_NAMES, SKILL_KEYS

    running = defaultdict(lambda: defaultdict(int))
    leader = {}

    def count(key, pid):
        running[key][pid] += 1
        n = running[key][pid]
        if n >= CROWN_MIN_GOALS and (key not in leader or n > leader[key][1]):
            leader[key] = (pid, n)

    goals = _counted_goals().order_by("match__ended_at", "match_id", "seq")
    for pid, shot, rod in goals.values_list("scorer_id", "shot_type", "scorer_rod"):
        if shot in SKILL_KEYS:
            count(shot, pid)
        if rod:
            count(rod, pid)
    players = Player.objects.in_bulk([pid for pid, _ in leader.values()])
    names = {**CROWN_NAMES, **ROD_CROWN_NAMES}
    return {
        key: {
            "player": players[pid],
            "count": count_,
            "name": names[key],
            "kind": "shot" if key in CROWN_NAMES else "rod",
        }
        for key, (pid, count_) in leader.items()
    }


def visible_badges(player, viewer):
    """Badges of ``player`` that ``viewer`` may see (private ones only for the owner)."""
    from ..gamification import BADGES_BY_KEY
    from ..models import PlayerBadge

    from .settings import shots_shown

    own = viewer is not None and viewer.pk == player.pk
    hidden = set() if shots_shown(player.organization_id) else {"shots"}
    out = []
    for pb in PlayerBadge.objects.filter(player=player).order_by("-unlocked_at"):
        badge = BADGES_BY_KEY.get(pb.key)
        if badge and badge.category not in hidden and (own or not badge.private):
            out.append({"badge": badge, "unlocked_at": pb.unlocked_at, "match_id": pb.match_id, "count": pb.count})
    return out


def player_counters(player):
    """Values of the badge counters (see Badge.counter) for one player.

    Computed directly from the player's own matches, which is much cheaper
    than replaying the whole history.
    """
    from collections import Counter

    from ..gamification import ROD_KEYS, SKILL_KEYS

    matches = list(_player_matches(player).order_by("ended_at", "id"))
    wins = streak = close_wins = 0
    partners_won, duo = set(), Counter()
    for m in matches:
        team = m.team_of(player)
        if m.winner is None:
            continue
        if m.winner == team:
            wins += 1
            streak += 1
            mates = m.blue_players if team == "blue" else m.red_players
            partner = next(p for p in mates if p.pk != player.pk)
            partners_won.add(partner.pk)
            duo[partner.pk] += 1
            if abs(m.score_blue - m.score_red) == 1:
                close_wins += 1
        else:
            streak = 0
    shots = shot_counts([player.pk]).get(player.pk, {})
    rods = rod_counts([player.pk]).get(player.pk, {})
    last = RatingSnapshot.objects.filter(player=player).order_by("-played_at", "-id").first()
    return {
        "matches": len(matches),
        "wins": wins,
        "streak": streak,
        "close_wins": close_wins,
        "partners_won": len(partners_won),
        "best_duo": max(duo.values(), default=0),
        "shot_kinds": sum(1 for k in SKILL_KEYS if shots.get(k)),
        "goalie_goals": rods.get("goalie", 0),
        "rods_used": sum(1 for k in ROD_KEYS if rods.get(k)),
        "rating": last.rating if last else None,
        **roles.player_role_counters(player),
        **care.player_counters(player),
        **_tip_counters(player),
        **_wager_counters(player),
    }


def _wager_counters(player):
    """Badge counters of challenges and bounties (see progress.replay_history)."""
    from ..models import Bounty, Challenge
    from . import wagers

    pid = player.pk
    decided = issued = won = 0
    for c in Challenge.objects.filter(Q(created_by=pid) | Q(partner=pid) | Q(opponent_1=pid) | Q(opponent_2=pid)):
        if c.created_by_id == pid and set(c.accepted) >= set(c.player_ids):
            issued += 1
        if c.status == Challenge.WON and c.match_id:
            decided += 1
            won += pid in c.winners
    claimed = sum(1 for w in Bounty.objects.filter(status=Bounty.CLAIMED, match__isnull=False)
                  .values_list("winners", flat=True) if pid in w)
    return {"challenges": decided, "challenges_won": won, "challenges_issued": issued,
            "bounties_placed": Bounty.objects.filter(placed_by=pid).count(), "bounties_claimed": claimed,
            **wagers.bounty_survival(pid)}


def _tip_counters(player):
    """Badge counters of the tipping game: settled tips, tips won, current winning run."""
    from ..models import Bet

    results = list(Bet.objects.filter(player=player, status__in=[Bet.WON, Bet.LOST], match__isnull=False)
                   .order_by("match__ended_at", "id").values_list("status", flat=True))
    streak = 0
    for status in results:
        streak = streak + 1 if status == Bet.WON else 0
    return {"bets": len(results), "bets_won": results.count(Bet.WON), "bet_streak": streak}


def badge_progress(player):
    """Counter-based badges not yet unlocked, with progress, best first."""
    from ..gamification import BADGES
    from ..models import PlayerBadge

    owned = set(PlayerBadge.objects.filter(player=player).values_list("key", flat=True))
    counters = player_counters(player)
    out = []
    for badge in BADGES:
        if not badge.counter or badge.hidden or badge.key in owned:
            continue
        value = counters[badge.counter]
        if value is None:  # e.g. no rating yet
            continue
        current = min(value, badge.target)
        out.append({"badge": badge, "current": current, "target": badge.target,
                    "progress": round(100 * current / badge.target)})
    out.sort(key=lambda r: -r["progress"])
    return out


def player_gamification(player, viewer):
    from ..gamification import ROD_KEYS, SKILL_KEYS, level_info, rod_skill_info, skill_info
    from .settings import shots_shown

    shots = shots_shown(player.organization_id)  # off: no running competition records shot types

    xp = player_xp([player.pk]).get(player.pk, 0)
    counts = shot_counts([player.pk]).get(player.pk, {})
    skills = [skill_info(k, counts.get(k, 0)) for k in SKILL_KEYS]
    rods = rod_counts([player.pk]).get(player.pk, {})
    rod_skills = [rod_skill_info(k, rods.get(k, 0)) for k in ROD_KEYS]
    rod_total = sum(r["count"] for r in rod_skills)
    for r in rod_skills:
        r["share"] = round(100 * r["count"] / rod_total) if rod_total else 0
    held = [c for c in crowns().values() if c["player"].pk == player.pk]
    return {
        "level": level_info(xp),
        "skills": skills if shots else [],
        "skills_any": shots and any(s["count"] for s in skills),
        "radar": {"labels": [s["label"] for s in skills], "values": [s["radar"] for s in skills]},
        "rod_skills": rod_skills,
        "rods_any": rod_total > 0,
        "favourite_rod": max(rod_skills, key=lambda r: r["count"]) if rod_total else None,
        "badges": visible_badges(player, viewer),
        "crowns": held if shots else [],
        "shots_shown": shots,
        "attributes": player_attributes(player),
    }


def player_attributes(player):
    """Derived play-style values: nerves (close games) and teamplay."""
    matches = list(_player_matches(player))
    close = [m for m in matches if m.winner and abs(m.score_blue - m.score_red) <= 2]
    close_wins = sum(1 for m in close if m.winner == m.team_of(player))
    partners, partners_won = set(), set()
    for m in matches:
        team = m.team_of(player)
        mates = m.blue_players if team == "blue" else m.red_players
        partner = next(p for p in mates if p.pk != player.pk)
        partners.add(partner.pk)
        if m.winner == team:
            partners_won.add(partner.pk)
    others = Player.objects.filter(active=True).exclude(pk=player.pk).count()
    return {
        "nerves": round(100 * close_wins / len(close)) if len(close) >= 3 else None,
        "close_games": len(close),
        "partners": len(partners),
        "partners_won": len(partners_won),
        "teamplay": round(100 * len(partners_won) / others) if others else 0,
    }


def _leader_text(top, limit=3):
    if not top:
        return ""
    names = top["names"]
    shown = ", ".join(names[:limit])
    if len(names) > limit:
        shown += f" und {len(names) - limit} weitere"
    return f"Am häufigsten: {shown} ({top['count']}×)"


def badge_gallery(viewer):
    from ..gamification import BADGES, CATEGORIES
    from ..models import PlayerBadge

    owners = defaultdict(dict)  # key -> player_id -> count
    for pid, key, count in PlayerBadge.objects.values_list("player_id", "key", "count"):
        owners[key][pid] = count
    mine = {key: pids[viewer.pk] for key, pids in owners.items() if viewer is not None and viewer.pk in pids}
    total = Player.objects.filter(active=True).count() or 1
    names = {p.pk: p.display_name for p in Player.objects.all()}

    def leaders(badge):
        """Players who earned ``badge`` most often: (names, count) or None."""
        counts = owners[badge.key]
        if not counts or badge.private or not badge.repeatable:
            return None
        best = max(counts.values())
        return {"names": sorted(names[pid] for pid, c in counts.items() if c == best), "count": best}

    categories = []
    from .settings import shots_shown

    hidden = set() if shots_shown() else {"shots"}  # no competition records shot types any more
    for cat, label in CATEGORIES:
        if cat in hidden:
            continue
        items = []
        for badge in BADGES:
            if badge.category != cat:
                continue
            owned = badge.key in mine
            top = leaders(badge)
            items.append(
                {
                    "badge": badge,
                    "owned": owned,
                    "count": mine.get(badge.key, 0),
                    "secret": badge.hidden and not owned,
                    "share": round(100 * len(owners[badge.key]) / total),
                    "leaders": top,
                    "leader_text": _leader_text(top),
                }
            )
        categories.append({"key": cat, "label": label, "items": items})
    return {"categories": categories, "owned": len(mine), "total": len(BADGES)}


def match_rewards(match):
    """player_id -> {"xp", "breakdown", "level_up", "level", "title", "badges", "awards"}.

    ``badges``: badges unlocked for the first time in this match.
    ``awards``: all badges earned in this match, as {"badge", "count", "repeat"}.
    """
    from ..gamification import BADGES_BY_KEY, title_for_level

    from .coins import match_coins

    earned = match_coins(match)
    rewards = {}
    for entry in match.xp_entries.all():
        awards = [
            {"badge": BADGES_BY_KEY[b["badge"]], "count": b.get("count", 1), "repeat": b.get("repeat", False)}
            for b in entry.breakdown if b.get("badge") in BADGES_BY_KEY
        ]
        badges = [a["badge"] for a in awards if not a["repeat"]]
        rewards[entry.player_id] = {
            "xp": entry.xp,
            "breakdown": entry.breakdown,
            "level_up": entry.level_after > entry.level_before,
            "level": entry.level_after,
            "title": title_for_level(entry.level_after),
            "badges": badges,
            "awards": awards,
            "coins": earned.get(entry.player_id, 0),
        }
    return rewards
