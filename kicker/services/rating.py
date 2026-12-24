"""Player ratings with OpenSkill (Weng-Lin, Plackett-Luce).

Ratings are derived data: :func:`recompute_ratings` replays every rated match
in chronological order and rebuilds all :class:`RatingSnapshot` rows. With a
few hundred matches per year this takes milliseconds, and it keeps ratings
correct when a match is corrected or deleted.

Displayed rating
----------------
OpenSkill keeps a skill estimate ``mu`` and an uncertainty ``sigma`` per
player. We show the conservative estimate ``mu - 3*sigma`` scaled so that a
new player starts at 1000. New players move fast, established ones slowly.

Goal difference
---------------
The change in ``mu`` is scaled by how clear the win was, relative to the
winner's score so that shortened games are treated fairly:
10:9 -> x0.80, 10:5 -> x1.00, 10:0 -> x1.25, 6:4 -> x0.92.
"""

from django.db import transaction
from django.db.models import F
from openskill.models import PlackettLuce
from ..tenancy import per_org, sum_results

MU = 25.0
SIGMA = MU / 3
BASE = 1000
SCALE = 40

# Uncertainty added before every match. The OpenSkill default (25/300) makes
# established ratings nearly frozen after a few hundred games (about 5 points
# per game); 0.3 keeps them responsive (about 12 points per game).
TAU = 0.3

_model = PlackettLuce(mu=MU, sigma=SIGMA, tau=TAU)


def display_rating(mu, sigma):
    return round(BASE + SCALE * (mu - 3 * sigma))


DEFAULT_RATING = display_rating(MU, SIGMA)


def margin_factor(winner_score, loser_score):
    if winner_score <= 0:
        return 1.0
    diff = (winner_score - loser_score) / winner_score  # 0 .. 1
    return 0.75 + 0.5 * diff


def rate_match(ratings, blue, red, score_blue, score_red):
    """Update ``ratings`` (dict player_id -> (mu, sigma)) in place.

    ``blue``/``red`` are lists of two player ids. Returns the new ratings of
    the four players as dict player_id -> (mu, sigma).
    """
    def current(pid):
        mu, sigma = ratings.get(pid, (MU, SIGMA))
        return _model.rating(mu=mu, sigma=sigma)

    teams = [[current(p) for p in blue], [current(p) for p in red]]
    blue_won = score_blue > score_red
    ranks = [0, 1] if blue_won else [1, 0]
    new_teams = _model.rate(teams, ranks=ranks)

    factor = margin_factor(max(score_blue, score_red), min(score_blue, score_red))
    result = {}
    for ids, old, new in zip((blue, red), teams, new_teams):
        for pid, before, after in zip(ids, old, new):
            mu = before.mu + (after.mu - before.mu) * factor
            result[pid] = (mu, after.sigma)
    ratings.update(result)
    return result


def rated_matches():
    from ..models import Match

    return (
        Match.objects.counted()
        .exclude(score_blue=F("score_red"))
        .filter(head_start_blue=0, head_start_red=0)  # matches with a head start count only for XP
        .order_by("ended_at", "id")
    )


@per_org(sum_results)
@transaction.atomic
def recompute_ratings():
    """Rebuild all rating snapshots from the match history."""
    from ..models import Forecast, RatingOrigin, RatingSnapshot
    from .forecast import expected_score
    from .teams import win_probability

    RatingSnapshot.objects.all().delete()
    Forecast.objects.all().delete()
    ratings = {}
    snapshots = []
    forecasts = []
    for match in rated_matches():
        blue = [match.blue_defender_id, match.blue_attacker_id]
        red = [match.red_defender_id, match.red_attacker_id]
        p_blue = win_probability(
            [ratings.get(p, (MU, SIGMA)) for p in blue], [ratings.get(p, (MU, SIGMA)) for p in red]
        )
        exp_blue, exp_red = expected_score(p_blue, match.target_score)
        forecasts.append(Forecast(match=match, p_blue=p_blue, expected_blue=exp_blue, expected_red=exp_red))
        before = {pid: display_rating(*ratings.get(pid, (MU, SIGMA))) for pid in blue + red}
        updated = rate_match(ratings, blue, red, match.score_blue, match.score_red)
        for pid, (mu, sigma) in updated.items():
            rating = display_rating(mu, sigma)
            snapshots.append(
                RatingSnapshot(
                    player_id=pid,
                    match=match,
                    mu=mu,
                    sigma=sigma,
                    rating=rating,
                    delta=rating - before[pid],
                    played_at=match.ended_at,
                )
            )
    RatingSnapshot.objects.bulk_create(snapshots)
    Forecast.objects.bulk_create(forecasts)
    # first computation of each change is kept (existing rows are left alone)
    RatingOrigin.objects.bulk_create(
        [RatingOrigin(player_id=s.player_id, match_id=s.match_id, rating=s.rating, delta=s.delta) for s in snapshots],
        ignore_conflicts=True,
    )
    return len(snapshots)
