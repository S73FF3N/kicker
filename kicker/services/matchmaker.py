"""Matchmaker: who should play with whom, and what is at stake.

Replaces the old fair team generator (:mod:`kicker.services.teams` keeps the
win probability model). Three modes weigh the candidate line-ups:

* ``fair`` (default): win chances as close to 50:50 as possible.
* ``proof`` ("Bewährung"): test players whose rating may be carried by
  strong partners ("Rückenwind") in a new constellation.
* ``variety`` ("Abwechslung"): prefer partnerships that rarely or never
  played together.

With exactly four players the matchmaker analyses all three splits: expected
result, possible rating and rank changes, badges that only this line-up makes
possible, and recommended starting positions. With more players it plans a
queue of the next games so that everybody plays equally often.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations

from ..constants import ATTACK, BLUE, DEFENSE, PROVISIONAL_MATCHES, RED, TEAM_LABELS
from . import forecast, roles
from .rating import MU, SCALE, SIGMA, display_rating, rate_match, rated_matches
from .teams import REPEAT_PENALTY, win_probability

MODES = [("fair", "Fair"), ("proof", "Bewährung"), ("variety", "Abwechslung")]
MODE_LABELS = dict(MODES)
DEFAULT_MODE = "fair"

QUEUE_LENGTH = 3
# Rückenwind: weight of a match decays by this factor per later match of the player.
RECENCY = 0.95
# Players need this many rated matches before their Rückenwind is judged.
MIN_PROOF_MATCHES = 5
# From this need on a player is a candidate for a "Bewährungsprobe".
PROOF_NEED = 0.25
# In proof mode, line-ups with a favourite above this chance are not proposed.
PROOF_MAX_IMBALANCE = 0.2


# --------------------------------------------------------------------- context
@dataclass
class Context:
    """Everything the matchmaker needs, loaded once per request."""

    players: dict  # pid -> Player
    skills: dict  # pid -> (mu, sigma)
    rated: Counter  # pid -> rated matches
    today_games: Counter
    today_pairs: Counter
    pairs: Counter  # frozenset({a, b}) -> matches together (all time)
    partners_played: dict  # pid -> set of partner ids
    partners_won: dict  # pid -> set of partner ids
    duo_wins: Counter  # frozenset -> wins together
    owned: dict  # pid -> set of badge keys
    tailwind: dict  # pid -> Tailwind
    role_lines: dict  # pid -> {DEFENSE: RoleLine, ATTACK: RoleLine}
    season: object = None
    season_skills: dict = field(default_factory=dict)
    season_rated: Counter = field(default_factory=Counter)
    family: set = field(default_factory=set)  # active players with at least one match

    def skill(self, pid):
        return self.skills.get(pid, (MU, SIGMA))

    def rating(self, pid):
        return display_rating(*self.skill(pid))

    def name(self, pid):
        return self.players[pid].display_name if pid in self.players else "?"


@dataclass
class Tailwind:
    """How much a player's results may be carried by partners."""

    matches: int = 0
    weight: float = 0.0
    sum_partner: float = 0.0  # weighted partner mu
    sum_diff: float = 0.0  # weighted (partner mu - mean opponent mu)
    partners: Counter = field(default_factory=Counter)
    need: float = 0.0
    rank_factor: float = 1.0

    @property
    def points(self):
        """Partners were on average this many rating points stronger than the opponents."""
        return round(SCALE * self.sum_diff / self.weight) if self.weight else 0

    @property
    def partner_mu(self):
        return self.sum_partner / self.weight if self.weight else MU

    @property
    def top_partner(self):
        return self.partners.most_common(1)[0] if self.partners else (None, 0)

    @property
    def top_share(self):
        _, n = self.top_partner
        return n / self.matches if self.matches else 0.0

    def share_with(self, pid):
        return self.partners[pid] / self.matches if self.matches else 0.0


def _tailwinds():
    """Replay the rated matches and measure partner vs. opponent strength."""
    state = {}
    per_player = defaultdict(list)  # pid -> [(partner, partner mu, diff)]
    for m in rated_matches():
        blue = [m.blue_defender_id, m.blue_attacker_id]
        red = [m.red_defender_id, m.red_attacker_id]
        mu = {pid: state.get(pid, (MU, SIGMA))[0] for pid in blue + red}
        for team, opp in ((blue, red), (red, blue)):
            opp_mu = (mu[opp[0]] + mu[opp[1]]) / 2
            for pid in team:
                partner = team[1] if pid == team[0] else team[0]
                per_player[pid].append((partner, mu[partner], mu[partner] - opp_mu))
        rate_match(state, blue, red, m.score_blue, m.score_red)
    out = {}
    for pid, rows in per_player.items():
        tw = Tailwind(matches=len(rows))
        for age, (partner, partner_mu, diff) in enumerate(reversed(rows)):
            w = RECENCY**age
            tw.weight += w
            tw.sum_partner += w * partner_mu
            tw.sum_diff += w * diff
            tw.partners[partner] += 1
        out[pid] = tw
    return out


def load_context(season="current", with_roles=True):
    from ..models import Match, Player, PlayerBadge, Season
    from .stats import current_ratings, season_state
    from .teams import _today_stats

    players = Player.objects.filter(active=True).in_bulk()
    snaps = current_ratings()
    skills = {pid: (s.mu, s.sigma) for pid, s in snaps.items()}
    rated = Counter()
    for m in rated_matches():
        for pid in m.lineup:
            rated[pid] += 1
    games, today_pairs = _today_stats()

    pairs, duo_wins = Counter(), Counter()
    partners_played, partners_won = defaultdict(set), defaultdict(set)
    played = set()
    for m in Match.objects.counted():
        for team, ids in ((BLUE, m.lineup[:2]), (RED, m.lineup[2:])):
            a, b = ids
            pairs[frozenset(ids)] += 1
            partners_played[a].add(b)
            partners_played[b].add(a)
            played.update(ids)
            if m.winner == team:
                duo_wins[frozenset(ids)] += 1
                partners_won[a].add(b)
                partners_won[b].add(a)
    owned = defaultdict(set)
    for pid, key in PlayerBadge.objects.values_list("player_id", "key"):
        owned[pid].add(key)

    tailwind = _tailwinds()
    ctx = Context(
        players=players, skills=skills, rated=rated, today_games=games, today_pairs=today_pairs,
        pairs=pairs, partners_played=partners_played, partners_won=partners_won, duo_wins=duo_wins,
        owned=owned, tailwind=tailwind, role_lines=roles.role_lines(roles.load_phases()) if with_roles else {},
        family=played & set(players),
    )
    if season == "current":
        season = Season.current()
    if season is not None:
        ctx.season = season
        ctx.season_skills, ctx.season_rated = season_state(season)
    _rate_need(ctx)
    return ctx


def _rate_need(ctx):
    """Prüfbedarf: high for well placed players with Rückenwind and few partners."""
    board = sorted(
        (pid for pid in ctx.players if ctx.rated[pid] >= PROVISIONAL_MATCHES),
        key=lambda pid: -ctx.rating(pid),
    )
    top_half = set(board[: max(1, (len(board) + 1) // 2)])
    for pid, tw in ctx.tailwind.items():
        if tw.matches < MIN_PROOF_MATCHES or pid not in ctx.players:
            tw.need = 0.0
            continue
        tw.rank_factor = 1.0 if pid in top_half else 0.5
        tw.need = round(tw.rank_factor * (max(0, tw.points) / 100 + max(0.0, tw.top_share - 0.35)), 2)


def public_reason(ctx, pid):
    """Why a player is up for a test, without the private Rückenwind value."""
    tw = ctx.tailwind[pid]
    top, n = tw.top_partner
    if top is not None and tw.top_share >= 0.4:
        return f"spielt sonst meist mit {ctx.name(top)} ({round(100 * tw.top_share)} % der Spiele)"
    return "soll sich in einer neuen Konstellation beweisen"


def proof_candidates(ctx, player_ids=None):
    """Players who should prove their ranking, highest need first."""
    ids = ctx.players.keys() if player_ids is None else player_ids
    rows = [(pid, ctx.tailwind[pid]) for pid in ids if pid in ctx.tailwind and ctx.tailwind[pid].need >= PROOF_NEED]
    rows.sort(key=lambda r: -r[1].need)
    return rows


# --------------------------------------------------------------------- line-ups
@dataclass
class Lineup:
    """One split of four players into two teams (team = (defender, attacker))."""

    blue: tuple
    red: tuple
    p_blue: float
    score: float = 0.0
    reasons: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    head_start: dict | None = None

    @property
    def ids(self):
        return self.blue + self.red

    @property
    def blue_percent(self):
        return round(100 * self.p_blue)

    @property
    def red_percent(self):
        return 100 - self.blue_percent

    @property
    def imbalance(self):
        return abs(self.p_blue - 0.5)

    @property
    def head_start_blue(self):
        return self.head_start["goals"] if self.head_start and self.head_start["team"] == BLUE else 0

    @property
    def head_start_red(self):
        return self.head_start["goals"] if self.head_start and self.head_start["team"] == RED else 0


def splits(four):
    a, b, c, d = four
    return [((a, b), (c, d)), ((a, c), (b, d)), ((a, d), (b, c))]


def _proof_value(ctx, team):
    """How much this partnership tells about players with Rückenwind (0 = nothing)."""
    value, notes = 0.0, []
    for pid in team:
        tw = ctx.tailwind.get(pid)
        if not tw or tw.need < PROOF_NEED:
            continue
        partner = team[1] if pid == team[0] else team[0]
        novelty = 1 - tw.share_with(partner)
        weaker = min(1.5, max(0.0, (tw.partner_mu - ctx.skill(partner)[0]) / SIGMA + 0.5))
        gain = tw.need * novelty * weaker
        if gain > 0.05:
            value += gain
            top, n = tw.top_partner
            if top is not None and top != partner and tw.top_share >= 0.4:
                notes.append(f"{ctx.name(pid)} muss sich ohne {ctx.name(top)} beweisen (sonst {round(100 * tw.top_share)} % der Spiele)")
            else:
                notes.append(f"{ctx.name(pid)} spielt mit einem schwächeren Partner als sonst")
    return value, notes


def evaluate(ctx, blue, red, mode=DEFAULT_MODE, extra_pairs=None, target=10):
    """Score one line-up (lower is better) and collect the reasons."""
    p = win_probability([ctx.skill(x) for x in blue], [ctx.skill(x) for x in red])
    lu = Lineup(blue=tuple(blue), red=tuple(red), p_blue=p)
    teams = (frozenset(blue), frozenset(red))
    repeats = sum(ctx.today_pairs[t] for t in teams) + sum((extra_pairs or Counter())[t] for t in teams)
    new_pairs = [t for t in teams if ctx.pairs[t] == 0]
    score = lu.imbalance + REPEAT_PENALTY * repeats

    if lu.imbalance <= 0.05:
        lu.reasons.append(f"ausgeglichen ({lu.blue_percent} : {lu.red_percent})")
    for t in new_pairs:
        a, b = sorted(t, key=ctx.name)
        lu.reasons.append(f"neue Paarung: {ctx.name(a)} + {ctx.name(b)}")
    if repeats:
        lu.warnings.append("Paarung hat heute schon zusammen gespielt" if repeats == 1 else "Paarungen haben heute schon zusammen gespielt")

    if mode == "variety":
        score += 0.02 * sum(min(ctx.pairs[t], 5) for t in teams) - 0.08 * len(new_pairs)
    elif mode == "proof":
        value = 0.0
        for team in (blue, red):
            v, notes = _proof_value(ctx, team)
            value += v
            lu.reasons.extend(notes)
        score -= 0.15 * value
        if lu.imbalance > PROOF_MAX_IMBALANCE:
            score += 1  # never prefer a clearly unfair test
    lu.score = score
    lu.head_start = forecast.suggest_head_start(p, target)
    return lu


def best_lineups(ctx, four, mode=DEFAULT_MODE, extra_pairs=None, target=10):
    lineups = [evaluate(ctx, b, r, mode, extra_pairs, target) for b, r in splits(four)]
    lineups.sort(key=lambda lu: (lu.score, lu.imbalance))
    return lineups


def plan_queue(ctx, present, mode=DEFAULT_MODE, games=QUEUE_LENGTH, target=10):
    """The next ``games`` matches for the ``present`` player ids.

    Who plays: the players with the fewest matches today (plus those already
    planned). Among those groups, the best line-up by the mode wins; pairings
    already planned in the queue count like pairings played today.
    """
    present = list(present)
    if len(present) < 4:
        raise ValueError("Mindestens vier Spieler nötig.")
    planned = Counter()
    planned_pairs = Counter()
    queue = []
    for _ in range(games if len(present) > 4 else 1):
        load = {pid: ctx.today_games[pid] + planned[pid] for pid in present}
        groups = list(combinations(sorted(present, key=ctx.name), 4))
        # Never plan exactly the same four twice in a row if there is an alternative.
        fresh = [g for g in groups if not queue or set(g) != set(queue[-1].ids)]
        groups = fresh or groups
        least = min(sum(load[p] for p in g) for g in groups)
        candidates = []
        for g in groups:
            if sum(load[p] for p in g) == least:
                candidates.extend(best_lineups(ctx, g, mode, planned_pairs, target))
        candidates.sort(key=lambda lu: (lu.score, lu.imbalance))
        best = candidates[0]
        queue.append(best)
        for pid in best.ids:
            planned[pid] += 1
        for t in (best.blue, best.red):
            planned_pairs[frozenset(t)] += 1
    sitting = []
    for lu in queue:
        sitting.append([ctx.players[p] for p in present if p not in lu.ids and p in ctx.players])
    return queue, sitting


# --------------------------------------------------------------------- analysis
def _start_positions(ctx, team):
    """Order a team as (defender, attacker) by their Hinten & Vorne record."""
    a, b = team
    la, lb = ctx.role_lines.get(a), ctx.role_lines.get(b)

    def value(line, pos):
        if not line:
            return None
        d = line[pos].as_dict()
        return d["for10"] if d["goals"] >= roles.MIN_ROLE_GOALS else None

    vals = [value(la, DEFENSE), value(la, ATTACK), value(lb, DEFENSE), value(lb, ATTACK)]
    if any(v is None for v in vals):
        return team, None
    a_back = vals[0] + vals[3]
    b_back = vals[2] + vals[1]
    if abs(a_back - b_back) < 0.3:
        return team, None
    if a_back > b_back:
        return (a, b), f"{ctx.name(a)} beginnt hinten (+{a_back - b_back:.1f} Tore je 10)"
    return (b, a), f"{ctx.name(b)} beginnt hinten (+{b_back - a_back:.1f} Tore je 10)"


def _board(skills, rated, ids):
    """Ranks of established players: pid -> rank."""
    est = [pid for pid in ids if rated.get(pid, 0) >= PROVISIONAL_MATCHES]
    est.sort(key=lambda pid: -display_rating(*skills.get(pid, (MU, SIGMA))))
    return {pid: i for i, pid in enumerate(est, start=1)}


def _outcomes(target):
    close, clear = max(0, target - 2), max(0, target - 6)
    return [
        (BLUE, target, close, "knapper Sieg"),
        (BLUE, target, clear, "klarer Sieg"),
        (RED, close, target, "knapper Sieg"),
        (RED, clear, target, "klarer Sieg"),
    ]


def rank_impact(ctx, lu, target=10):
    """Rating and rank changes for the possible outcomes of a line-up."""
    blue, red = list(lu.blue), list(lu.red)
    ids = set(ctx.players)
    boards = [("Gesamt", ctx.skills, ctx.rated)]
    if ctx.season is not None:
        boards.append((f"Saison {ctx.season.name}", ctx.season_skills, ctx.season_rated))
    out = []
    for board_name, skills, rated in boards:
        before = _board(skills, rated, ids)
        table = {
            "name": board_name,
            "players": [ctx.players.get(pid) for pid in blue + red],
            "now": [{"rating": display_rating(*skills.get(pid, (MU, SIGMA))), "rank": before.get(pid)} for pid in blue + red],
            "rows": [],
        }
        for winner, sb, sr, label in _outcomes(target):
            after_skills = dict(skills)
            rate_match(after_skills, blue, red, sb, sr)
            after_rated = Counter(rated)
            for pid in blue + red:
                after_rated[pid] += 1
            after = _board(after_skills, after_rated, ids)
            cells = []
            for pid in blue + red:
                old = display_rating(*skills.get(pid, (MU, SIGMA)))
                new = display_rating(*after_skills[pid])
                rb, ra = before.get(pid), after.get(pid)
                cells.append({
                    "delta": new - old,
                    "rating": new,
                    "rank_before": rb,
                    "rank_after": ra,
                    "rank_change": (rb - ra) if rb and ra else None,
                    "established_now": ra is not None and rb is None,
                })
            table["rows"].append({"winner": winner, "winner_label": TEAM_LABELS[winner], "label": label,
                                  "score": f"{sb}:{sr}", "cells": cells})
        out.append(table)
    return out


def lineup_badges(ctx, lu, target=10):
    """Badges that only this line-up makes possible, per player.

    Returns a list of {"player", "badge", "chance", "note"}; ``chance`` is the
    probability of the required outcome in percent (100 = just by playing).
    """
    from ..gamification import BADGES_BY_KEY
    from .progress import GIANT_KILLER_GAP

    out = []
    blue, red = list(lu.blue), list(lu.red)
    p_team = {BLUE: lu.p_blue, RED: 1 - lu.p_blue}
    # Best case rating after a clear win, per player
    after_win = {}
    for winner, sb, sr in ((BLUE, target, max(0, target - 6)), (RED, max(0, target - 6), target)):
        sk = dict(ctx.skills)
        rate_match(sk, blue, red, sb, sr)
        for pid in (blue if winner == BLUE else red):
            after_win[pid] = sk
    avg = {BLUE: sum(ctx.rating(p) for p in blue) / 2, RED: sum(ctx.rating(p) for p in red) / 2}

    def add(pid, key, chance, note=""):
        out.append({"player": ctx.players.get(pid), "badge": BADGES_BY_KEY[key], "chance": round(100 * chance), "note": note})

    for team, ids, opp in ((BLUE, blue, RED), (RED, red, BLUE)):
        win = p_team[team]
        for pid in ids:
            partner = ids[1] if pid == ids[0] else ids[0]
            owned = ctx.owned.get(pid, set())
            won_with = ctx.partners_won.get(pid, set())
            played_with = ctx.partners_played.get(pid, set())
            pair = frozenset((pid, partner))
            if partner not in played_with:
                add(pid, "first_contact", 1.0, f"erstes Spiel mit {ctx.name(partner)}")
                family = ctx.family - {pid}
                if "full_house" not in owned and len(family) >= 4 and family <= played_with | {partner}:
                    add(pid, "full_house", 1.0, f"{ctx.name(partner)} fehlt noch in der Sammlung")
            if partner not in won_with:
                if "teamplayer" not in owned and len(won_with) == 4:
                    add(pid, "teamplayer", win, f"5. Partner mit Sieg: {ctx.name(partner)}")
                if "everyones_friend" not in owned and len(won_with) == 7:
                    add(pid, "everyones_friend", win, f"8. Partner mit Sieg: {ctx.name(partner)}")
            if "dream_team" not in owned and ctx.duo_wins[pair] == 9:
                add(pid, "dream_team", win, f"10. Sieg mit {ctx.name(partner)}")
            if avg[opp] - avg[team] >= GIANT_KILLER_GAP:
                add(pid, "giant_killer", win, f"Gegner im Schnitt {round(avg[opp] - avg[team])} Punkte stärker")
            if win < forecast.UPSET_BELOW:
                add(pid, "upset", win, "Siegchance unter 30 %")
            new_rating = display_rating(*after_win[pid][pid])
            for key, threshold in (("rating_1200", 1200), ("rating_1400", 1400)):
                if key not in owned and ctx.rating(pid) < threshold <= new_rating:
                    add(pid, key, win, f"bei klarem Sieg {new_rating}")
            if "number_one" not in owned and ctx.rated[pid] + 1 >= PROVISIONAL_MATCHES:
                rated = Counter(ctx.rated)
                for x in ids + (blue if team == RED else red):
                    rated[x] += 1
                board = _board(after_win[pid], rated, set(ctx.players))
                if board.get(pid) == 1:
                    add(pid, "number_one", win, "Platz 1 bei klarem Sieg")
    out.sort(key=lambda r: (-r["chance"], r["player"].display_name if r["player"] else ""))
    return out


def analyse(ctx, four, mode=DEFAULT_MODE, target=10):
    """Full analysis of the three splits of four players, recommendation first."""
    lineups = best_lineups(ctx, four, mode, target=target)
    out = []
    for i, lu in enumerate(lineups):
        blue, blue_note = _start_positions(ctx, lu.blue)
        red, red_note = _start_positions(ctx, lu.red)
        lu.blue, lu.red = blue, red
        exp = forecast.expected_score(lu.p_blue, target)
        hs = lu.head_start
        if hs:
            hs = dict(hs, label=f"Team {TEAM_LABELS[hs['team']]} startet mit "
                                  + (f"{hs['goals']}:0" if hs["team"] == BLUE else f"0:{hs['goals']}"),
                      percent=round(100 * hs["p_blue"]), percent_red=100 - round(100 * hs["p_blue"]))
        out.append({
            "lineup": lu,
            "recommended": i == 0,
            "expected": forecast.format_score(exp),
            "positions": [n for n in (blue_note, red_note) if n],
            "impact": rank_impact(ctx, lu, target),
            "badges": lineup_badges(ctx, lu, target),
            "head_start": hs,
        })
        out[-1].update(present(ctx, lu))
    return out


@dataclass
class StartLink:
    """Line-up as players, as expected by the start link template."""

    blue: tuple
    red: tuple
    head_start_blue: int = 0
    head_start_red: int = 0


def present(ctx, lu):
    """Template helpers for a line-up: teams with players and start links."""
    blue = tuple(ctx.players[p] for p in lu.blue)
    red = tuple(ctx.players[p] for p in lu.red)
    teams = [
        {"key": BLUE, "label": TEAM_LABELS[BLUE], "percent": lu.blue_percent, "defender": blue[0], "attacker": blue[1]},
        {"key": RED, "label": TEAM_LABELS[RED], "percent": lu.red_percent, "defender": red[0], "attacker": red[1]},
    ]
    return {
        "teams": teams,
        "blue_players": blue,
        "red_players": red,
        "start": StartLink(blue, red),
        "start_hs": StartLink(blue, red, lu.head_start_blue, lu.head_start_red),
    }


# --------------------------------------------------------------------- pairings
def pairing_matrix(viewer=None):
    """Who played with whom how often (as partners), plus the collection challenge."""
    from ..models import Match, Player

    players = list(Player.objects.filter(active=True).order_by("name"))
    ids = {p.pk for p in players}
    games, wins = Counter(), Counter()
    played = set()
    for m in Match.objects.counted():
        for team, pair in ((BLUE, m.lineup[:2]), (RED, m.lineup[2:])):
            key = frozenset(pair)
            games[key] += 1
            played.update(pair)
            if m.winner == team:
                wins[key] += 1
    players = [p for p in players if p.pk in played]
    rows = []
    gaps = []
    for p in players:
        cells = []
        for q in players:
            if p.pk == q.pk:
                cells.append(None)
                continue
            key = frozenset((p.pk, q.pk))
            n = games[key]
            cells.append({"games": n, "rate": round(100 * wins[key] / n) if n else None, "other": q})
        done = sum(1 for c in cells if c and c["games"])
        rows.append({"player": p, "cells": cells, "done": done, "total": len(players) - 1})
    for a, b in combinations(players, 2):
        if not games[frozenset((a.pk, b.pk))]:
            gaps.append((a, b))
    mine = next((r for r in rows if viewer is not None and r["player"].pk == viewer.pk), None)
    return {
        "players": players,
        "rows": rows,
        "gaps": gaps,
        "mine": mine,
        "max_games": max(games.values(), default=0),
        "ids": ids,
    }


# --------------------------------------------------------------------- dashboard
def proof_suggestion(ctx=None):
    """A "Bewährungsprobe" for the dashboard: the top candidate in a test match
    against all active players, or None."""
    ctx = ctx or load_context(season=None, with_roles=False)
    candidates = proof_candidates(ctx)
    if not candidates:
        return None
    pid, tw = candidates[0]
    others = [p for p in ctx.players if p != pid and ctx.rated[p] >= 1]
    if len(others) < 3:
        return None
    best = None
    for trio in combinations(others, 3):
        for lu in best_lineups(ctx, (pid,) + trio, "proof"):
            if pid in lu.ids and (best is None or lu.score < best.score):
                best = lu
    if best is None or best.imbalance > PROOF_MAX_IMBALANCE:
        return None
    return {"player": ctx.players[pid], "lineup": best, "reason": public_reason(ctx, pid), **present(ctx, best)}


def cached_proof_suggestion():
    """:func:`proof_suggestion`, cached until the next counted match changes."""
    from django.core.cache import cache
    from django.db.models import Count, Max

    from ..models import Match, Player

    agg = Match.objects.counted().aggregate(n=Count("id"), last=Max("ended_at"), last_id=Max("id"))
    players = Player.objects.filter(active=True).aggregate(n=Count("id"), last=Max("id"))
    key = f"kicker:proof:{agg['n']}:{agg['last'].timestamp() if agg['last'] else 0}:{agg['last_id']}:{players['n']}:{players['last']}"
    result = cache.get(key)
    if result is None:
        result = proof_suggestion() or {}
        cache.set(key, result, 3600)
    return result or None


def player_tailwind(player):
    """Rückenwind of one player (shown only to the player himself)."""
    ctx = load_context(season=None, with_roles=False)
    tw = ctx.tailwind.get(player.pk)
    if not tw or tw.matches < MIN_PROOF_MATCHES:
        return None
    top, n = tw.top_partner
    return {
        "points": tw.points,
        "top_partner": ctx.players.get(top),
        "top_share": round(100 * tw.top_share),
        "partners": len(tw.partners),
        "need": tw.need,
        "is_candidate": tw.need >= PROOF_NEED,
    }
