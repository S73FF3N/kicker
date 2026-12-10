"""Explaining rating changes.

The displayed rating is ``1000 + 40 * (mu - 3 * sigma)``. A match changes it
in three ways, which add up exactly to the change shown:

* **Ergebnis** - the change of the skill estimate ``mu`` from winning or
  losing, as OpenSkill computes it from the win chance before the match.
* **Torabstand** - the margin factor (10:9 -> x0.80 ... 10:0 -> x1.25)
  scales that change; this part is the difference it makes.
* **Sicherheit** - every match makes the estimate more certain (``sigma``
  shrinks), and the cautious rating rises by three times that.

Everything here is computed from stored rating snapshots, so it always
matches the numbers shown elsewhere.
"""

from dataclasses import dataclass

from .rating import MU, SCALE, SIGMA, display_rating, margin_factor, rate_match

FAVOURITE = 0.6  # win chance from which a team counts as favourite
UNDERDOG = 0.4


@dataclass
class Breakdown:
    before: int
    after: int
    delta: int
    result: int  # points from winning/losing (without the margin factor)
    margin: int  # points from the margin factor
    certainty: int  # points from the smaller uncertainty
    p_win: float | None  # win chance of the player's team before the match
    won: bool
    factor: float
    first_match: bool = False
    score: str = ""  # own goals first

    @property
    def p_win_percent(self):
        return None if self.p_win is None else max(1, min(99, round(100 * self.p_win)))

    @property
    def role(self):
        if self.p_win is None:
            return ""
        if self.p_win >= FAVOURITE:
            return "als Favorit"
        if self.p_win <= UNDERDOG:
            return "als Außenseiter"
        return "im ausgeglichenen Spiel"

    @property
    def closeness(self):
        if self.factor <= 0.85:
            return "knapper " if self.won else "knappe "
        if self.factor >= 1.15:
            return "klarer " if self.won else "klare "
        return ""

    @property
    def reason(self):
        """Short reason, e.g. 'Knapper Sieg als Außenseiter'."""
        text = f"{self.closeness}{'Sieg' if self.won else 'Niederlage'} {self.role}".strip()
        return text[0].upper() + text[1:]

    @property
    def plus_despite_loss(self):
        return not self.won and self.delta > 0

    @property
    def summary(self):
        """One line for tooltips."""
        return (f"{self.reason}: Ergebnis {self.result:+d} · Torabstand {self.margin:+d} · "
                f"Sicherheit {self.certainty:+d} = {self.delta:+d}")


def breakdown(mu0, sigma0, mu1, sigma1, factor, p_win, won, first_match=False, score=""):
    before, after = display_rating(mu0, sigma0), display_rating(mu1, sigma1)
    delta = after - before
    raw = (mu1 - mu0) / factor if factor else 0.0
    exact = {
        "result": SCALE * raw,
        "margin": SCALE * raw * (factor - 1),
        "certainty": -3 * SCALE * (sigma1 - sigma0),
    }
    parts = {k: round(v) for k, v in exact.items()}
    # Rounding: put the remainder on the part with the largest rounding error,
    # so the three parts always add up to the change shown.
    rest = delta - sum(parts.values())
    if rest:
        key = max(exact, key=lambda k: abs(exact[k] - parts[k]) if (exact[k] - parts[k]) * rest > 0 else -1)
        parts[key] += rest
    return Breakdown(before=before, after=after, delta=delta, p_win=p_win, won=won, factor=factor,
                     first_match=first_match, score=score, **parts)


def _team_chance(match, team):
    forecast = getattr(match, "forecast", None)
    if forecast is None:
        return None
    return forecast.p_blue if team == "blue" else 1 - forecast.p_blue


def _score(match, team):
    own, other = (match.score_blue, match.score_red) if team == "blue" else (match.score_red, match.score_blue)
    return f"{own}:{other}"


def _factor(match):
    return margin_factor(max(match.score_blue, match.score_red), min(match.score_blue, match.score_red))


def match_breakdowns(match):
    """player_id -> Breakdown for a rated match ({} if it was not rated)."""
    from ..models import RatingSnapshot

    snaps = list(RatingSnapshot.objects.filter(match=match))
    result = {}
    for snap in snaps:
        prev = RatingSnapshot.objects.filter(player_id=snap.player_id, id__lt=snap.id).order_by("-id").first()
        mu0, sigma0 = (prev.mu, prev.sigma) if prev else (MU, SIGMA)
        team = match.team_of(snap.player_id)
        result[snap.player_id] = breakdown(
            mu0, sigma0, snap.mu, snap.sigma, _factor(match), _team_chance(match, team),
            match.winner == team, first_match=prev is None, score=_score(match, team),
        )
    return result


def player_history(player, limit=None):
    """[(match, Breakdown)] for a player's rated matches, newest first."""
    from ..models import RatingSnapshot

    snaps = list(
        RatingSnapshot.objects.filter(player=player).select_related(
            "match", "match__forecast", "match__blue_defender", "match__blue_attacker",
            "match__red_defender", "match__red_attacker",
        ).order_by("id")
    )
    rows = []
    mu0, sigma0 = MU, SIGMA
    for i, snap in enumerate(snaps):
        m = snap.match
        team = m.team_of(player.pk)
        rows.append((m, breakdown(mu0, sigma0, snap.mu, snap.sigma, _factor(m), _team_chance(m, team),
                                  m.winner == team, first_match=i == 0, score=_score(m, team))))
        mu0, sigma0 = snap.mu, snap.sigma
    rows.reverse()
    return rows[:limit] if limit else rows


# ------------------------------------------------------------------ uncertainty
@dataclass
class Spread:
    rating: int  # the cautious value that is shown (mu - 3 sigma)
    estimate: int  # the actual estimate (mu)
    high: int  # optimistic end (mu + 3 sigma)
    deduction: int  # safety deduction = estimate - rating
    certainty: int  # 0 % for a new player .. 100 % for a perfectly known one

    @property
    def text(self):
        return f"Geschätzte Stärke {self.estimate} − Sicherheitsabschlag {self.deduction} = Rating {self.rating}"


def spread(mu, sigma):
    rating = display_rating(mu, sigma)
    deduction = round(3 * SCALE * sigma)
    return Spread(rating=rating, estimate=rating + deduction, high=rating + 2 * deduction,
                  deduction=deduction, certainty=max(0, min(100, round(100 * (1 - sigma / SIGMA)))))


def current_spread(player):
    from ..models import RatingSnapshot

    snap = RatingSnapshot.objects.filter(player=player).order_by("-id").first()
    return spread(snap.mu, snap.sigma) if snap else spread(MU, SIGMA)


# ------------------------------------------------------------------ what-if
def simulate(skills, blue, red, score_blue, score_red):
    """Breakdowns for a hypothetical match. ``skills``: player_id -> (mu, sigma)."""
    from .teams import win_probability

    state = dict(skills)
    before = {pid: state.get(pid, (MU, SIGMA)) for pid in blue + red}
    p_blue = win_probability([before[p] for p in blue], [before[p] for p in red])
    after = rate_match(state, blue, red, score_blue, score_red)
    factor = margin_factor(max(score_blue, score_red), min(score_blue, score_red))
    result = {}
    for pid in blue + red:
        is_blue = pid in blue
        result[pid] = breakdown(*before[pid], *after[pid], factor, p_blue if is_blue else 1 - p_blue,
                                (score_blue > score_red) == is_blue, first_match=pid not in skills)
    return p_blue, result


def stakes(skills, blue, red, target=10):
    """player_id -> (gain on a win, loss on a defeat), each for a 'normal' win by half the target."""
    loser = target // 2
    _, blue_wins = simulate(skills, blue, red, target, loser)
    _, red_wins = simulate(skills, blue, red, loser, target)
    out = {}
    for pid in blue:
        out[pid] = (blue_wins[pid].delta, red_wins[pid].delta)
    for pid in red:
        out[pid] = (red_wins[pid].delta, blue_wins[pid].delta)
    return out


def current_skills(player_ids=None):
    """player_id -> (mu, sigma) after the latest rated match."""
    from ..models import RatingSnapshot

    qs = RatingSnapshot.objects.order_by("player_id", "-id")
    if player_ids is not None:
        qs = qs.filter(player_id__in=player_ids)
    skills = {}
    for pid, mu, sigma in qs.values_list("player_id", "mu", "sigma"):
        skills.setdefault(pid, (mu, sigma))
    return skills
