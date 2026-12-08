"""Match forecasts: win probability, expected score and head starts.

Win probability
---------------
See :mod:`kicker.services.teams` (``win_probability``): the TrueSkill
performance model applied to the OpenSkill ratings.

Expected score
--------------
A match is modelled as a race of independent goals: each goal goes to
white with probability ``q``. White wins if it reaches the target first:

    P(white wins) = sum_{k=0}^{T-1} C(T-1+k, k) * q^T * (1-q)^k

We solve this for ``q`` (bisection) so that it matches the win probability
of the rating model. The expected score is then: the favourite reaches the
target, the underdog scores its expected number of goals *given* that the
favourite wins.

Head start
----------
If even the best split is clearly unbalanced, the same goal model tells how
many goals of head start make the match roughly even again.
"""

from math import comb

from .lineup import MAX_HEAD_START

# A split counts as unbalanced from this win probability of the favourite on.
HANDICAP_FROM = 0.70
# An upset: the winner had less than this chance before the match.
UPSET_BELOW = 0.30


def race(q, need_blue, need_red):
    """Chance that white scores ``need_blue`` goals before black scores ``need_red``."""
    if need_blue <= 0:
        return 1.0
    if need_red <= 0:
        return 0.0
    return sum(comb(need_blue - 1 + k, k) * q**need_blue * (1 - q) ** k for k in range(need_red))


def goal_probability(p_blue, target=10):
    """Per-goal probability ``q`` of white that gives white the win probability ``p_blue``."""
    lo, hi = 1e-6, 1 - 1e-6
    for _ in range(60):
        mid = (lo + hi) / 2
        if race(mid, target, target) < p_blue:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _expected_loser_goals(q, target):
    """Expected goals of the loser, given that the side with per-goal chance ``q`` wins."""
    weights = [comb(target - 1 + k, k) * q**target * (1 - q) ** k for k in range(target)]
    total = sum(weights)
    return sum(k * w for k, w in enumerate(weights)) / total if total else 0.0


def expected_score(p_blue, target=10):
    """Expected final score ``(white, black)`` as floats, e.g. ``(10, 6.8)``."""
    q = goal_probability(p_blue, target)
    if p_blue >= 0.5:
        return float(target), _expected_loser_goals(q, target)
    return _expected_loser_goals(1 - q, target), float(target)


def format_score(score):
    blue, red = score
    return f"{round(blue)}:{round(red)}"


def suggest_head_start(p_blue, target=10):
    """Head start for the underdog if the match is clearly unbalanced.

    Returns ``None`` or a dict ``{"team", "goals", "p_blue"}`` with the win
    probability of white after the head start.
    """
    favourite = max(p_blue, 1 - p_blue)
    if favourite < HANDICAP_FROM:
        return None
    q = goal_probability(p_blue, target)
    underdog = "red" if p_blue > 0.5 else "blue"
    best = None
    for goals in range(1, min(MAX_HEAD_START, target - 1) + 1):
        if underdog == "red":
            p = race(q, target, target - goals)
        else:
            p = race(q, target - goals, target)
        if best is None or abs(p - 0.5) < abs(best["p_blue"] - 0.5):
            best = {"team": underdog, "goals": goals, "p_blue": p}
    return best


def accuracy(forecasts):
    """How good were the forecasts? ``forecasts``: Forecast objects with their match.

    Returns hit rate of the favourite, Brier score, mean absolute error of the
    goal difference and a calibration table.
    """
    rows = []
    for f in forecasts:
        m = f.match
        blue_won = m.score_blue > m.score_red
        fav_p = max(f.p_blue, 1 - f.p_blue)
        fav_won = blue_won == (f.p_blue >= 0.5)
        rows.append((f, blue_won, fav_p, fav_won))
    if not rows:
        return None
    clear = [r for r in rows if r[2] >= 0.55]
    buckets = []
    for lo, hi, label in ((0.5, 0.6, "50–60 %"), (0.6, 0.7, "60–70 %"), (0.7, 0.8, "70–80 %"), (0.8, 1.01, "ab 80 %")):
        sel = [r for r in rows if lo <= r[2] < hi]
        if sel:
            buckets.append({
                "label": label,
                "count": len(sel),
                "expected": round(100 * sum(r[2] for r in sel) / len(sel)),
                "actual": round(100 * sum(1 for r in sel if r[3]) / len(sel)),
            })
    brier = sum((r[0].p_blue - (1 if r[1] else 0)) ** 2 for r in rows) / len(rows)
    diff_error = sum(
        abs((r[0].expected_blue - r[0].expected_red) - (r[0].match.score_blue - r[0].match.score_red)) for r in rows
    ) / len(rows)
    return {
        "count": len(rows),
        "hit_rate": round(100 * sum(1 for r in clear if r[3]) / len(clear)) if clear else None,
        "clear_count": len(clear),
        "brier": round(brier, 3),
        "diff_error": round(diff_error, 1),
        "buckets": buckets,
        "upsets": sum(1 for r in rows if r[2] > 1 - UPSET_BELOW and not r[3]),
    }


# --------------------------------------------------------------------- with data
def month_range(dt):
    """Start and end (exclusive) of the local calendar month of ``dt``."""
    from datetime import date, datetime, time

    from django.utils import timezone

    first = timezone.localtime(dt).date().replace(day=1)
    nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return (timezone.make_aware(datetime.combine(first, time.min)),
            timezone.make_aware(datetime.combine(nxt, time.min)))


def month_surprise(dt):
    """The forecast of the biggest upset in the month of ``dt`` (or None)."""
    from ..models import Forecast

    start, end = month_range(dt)
    best = None
    for f in Forecast.objects.filter(match__ended_at__gte=start, match__ended_at__lt=end).select_related("match"):
        pw = f.p_winner
        if pw is not None and pw < 0.5 and (best is None or pw < best.p_winner):
            best = f
    return best


def match_check(match):
    """Forecast vs. result of one match for the result page, or None."""
    from ..models import Forecast

    try:
        f = match.forecast
    except Forecast.DoesNotExist:
        return None
    pw = f.p_winner
    surprise = month_surprise(match.ended_at)
    if surprise is not None and surprise.pk == f.pk:
        verdict = "Überraschung des Monats"
    elif pw is not None and pw < UPSET_BELOW:
        verdict = "Überraschung"
    elif pw is not None and pw < 0.5:
        verdict = "Leichte Überraschung"
    else:
        verdict = "Wie erwartet"
    return {
        "expected": f.expected_text,
        "actual": f"{match.score_blue}:{match.score_red}",
        "p_blue": round(100 * f.p_blue),
        "p_red": 100 - round(100 * f.p_blue),
        "p_winner": max(1, round(100 * pw)) if pw is not None else None,
        "verdict": verdict,
        "is_surprise": pw is not None and pw < 0.5,
    }


def overview(limit=10):
    """Data for the forecast page: accuracy, surprises of the months, biggest upsets."""
    from ..models import Forecast

    forecasts = list(Forecast.objects.select_related(
        "match", "match__blue_defender", "match__blue_attacker", "match__red_defender", "match__red_attacker"
    ).order_by("match__ended_at"))
    upsets = sorted((f for f in forecasts if f.p_winner is not None and f.p_winner < 0.5), key=lambda f: f.p_winner)
    months = {}
    for f in upsets:
        start, _ = month_range(f.match.ended_at)
        months.setdefault(start, f)  # sorted by p_winner -> first one is the biggest upset
    recent = forecasts[-limit:][::-1]
    return {
        "stats": accuracy(forecasts),
        "upsets": [{"f": f, "p": round(100 * f.p_winner)} for f in upsets[:limit]],
        "months": [{"month": m, "f": f, "p": round(100 * f.p_winner)} for m, f in sorted(months.items(), reverse=True)[:6]],
        "recent": [{"f": f, "p_blue": round(100 * f.p_blue)} for f in recent],
    }
