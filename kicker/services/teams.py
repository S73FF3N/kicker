"""Fair team generator: who plays, and who plays with whom.

Out of the players present, the generator picks four and splits them into
two teams so that both have about the same chance to win.

Win probability
---------------
Each team's performance is modelled as normally distributed around the sum of
its players' skill ``mu`` with variance ``sum(sigma^2) + n*beta^2``. The
chance that blue performs better is then

    P(blue) = Phi((mu_blue - mu_red) / sqrt(4*beta^2 + sum of all sigma^2))

which follows from the performance model of Herbrich, Minka & Graepel (2006),
"TrueSkill: A Bayesian Skill Rating System", NIPS. ``beta`` is the OpenSkill
default ``sigma/2``. The skill estimate ``mu`` is used rather than the
displayed conservative rating, so that newcomers count as average players
instead of weak ones.

Choice
------
1. Players with the fewest matches today play first, so nobody sits out twice
   while others play on.
2. Among those, the most balanced split wins. Splits whose partnerships have
   already played together today get a small penalty, so a rematch of the
   same four mixes the teams up.
"""

import math
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, time
from itertools import combinations

from django.utils import timezone

from ..models import Match
from .rating import MU, SIGMA

BETA = SIGMA / 2

# Each partnership that already played together today adds this much to the
# imbalance |P(blue) - 0.5|. 0.05 means a repeat is accepted only if the
# alternative would be more than 5 percentage points less balanced.
REPEAT_PENALTY = 0.05

MAX_PLAYERS = 12


@dataclass
class Proposal:
    blue: tuple  # (player, player)
    red: tuple
    p_blue: float
    repeats: int
    games_today: int

    @property
    def imbalance(self):
        return abs(self.p_blue - 0.5)

    @property
    def score(self):
        return self.imbalance + REPEAT_PENALTY * self.repeats

    @property
    def blue_percent(self):
        return round(100 * self.p_blue)

    @property
    def red_percent(self):
        return 100 - self.blue_percent

    @property
    def players(self):
        return self.blue + self.red


def _phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def win_probability(blue, red):
    """``blue``/``red``: lists of (mu, sigma). Returns the chance that blue wins."""
    mu_diff = sum(mu for mu, _ in blue) - sum(mu for mu, _ in red)
    variance = len(blue + red) * BETA**2 + sum(s**2 for _, s in blue + red)
    return _phi(mu_diff / math.sqrt(variance))


def _today_stats():
    """(games per player id today, games per partnership today)."""
    today = timezone.localdate()
    start = timezone.make_aware(datetime.combine(today, time.min))
    games, pairs = Counter(), Counter()
    for m in Match.objects.counted().filter(ended_at__gte=start):
        for team in (m.lineup[:2], m.lineup[2:]):
            pairs[frozenset(team)] += 1
            for pid in team:
                games[pid] += 1
    return games, pairs


def propose(players, skills, games_today=None, pairs_today=None):
    """Rank all line-ups for the given players, best first.

    ``skills``: player id -> (mu, sigma); unknown players count as new.
    ``games_today``/``pairs_today``: Counters as returned by ``_today_stats``.
    """
    players = list(players)
    if len(players) < 4:
        raise ValueError("Mindestens vier Spieler nötig.")
    games_today = games_today or Counter()
    pairs_today = pairs_today or Counter()

    def skill(p):
        return skills.get(p.pk, (MU, SIGMA))

    # Who plays: the four with the fewest games today. Ties are broken by
    # considering every group of four that achieves the minimum.
    groups = list(combinations(players, 4))
    least = min(sum(games_today[p.pk] for p in g) for g in groups)
    groups = [g for g in groups if sum(games_today[p.pk] for p in g) == least]

    proposals = []
    for a, b, c, d in groups:
        # The three ways to split four players into two pairs.
        for blue, red in (((a, b), (c, d)), ((a, c), (b, d)), ((a, d), (b, c))):
            proposals.append(
                Proposal(
                    blue=blue,
                    red=red,
                    p_blue=win_probability([skill(p) for p in blue], [skill(p) for p in red]),
                    repeats=sum(pairs_today[frozenset(p.pk for p in t)] for t in (blue, red)),
                    games_today=least,
                )
            )
    proposals.sort(key=lambda pr: (pr.score, pr.imbalance))
    return proposals


def generate(players):
    """Ranked proposals for ``players`` based on current ratings and today's games."""
    from .stats import current_ratings

    skills = {pid: (snap.mu, snap.sigma) for pid, snap in current_ratings().items()}
    games, pairs = _today_stats()
    return propose(players, skills, games, pairs)
