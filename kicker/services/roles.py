"""Defense and attack statistics, derived from live-recorded matches.

A live match is split into *phases* per player: stretches during which the
player stands at the same position (usually one phase before and one after
the swap). For each phase we count the goals for and against the player's
team and who scored them. Phases have different lengths, so most values are
scaled to 10 goals ("je 10 Tore"), which keeps players comparable.

Only live matches carry positions; manually entered results are ignored.
"""

from collections import defaultdict
from dataclasses import dataclass, field

from ..constants import ATTACK, BLUE, DEFENSE, OWN_GOAL, RED, other_team
from . import lineup

# Rankings need enough goals in a position's phases to be meaningful.
MIN_RANK_GOALS = 30
# Partner and opponent breakdowns need at least this many goals.
MIN_PAIR_GOALS = 10
# A favourite role is only named when both positions have this many goals.
MIN_ROLE_GOALS = 10
# Attack phases count for the "Abfangjäger" badge from this many goals.
MIN_INTERCEPT_PHASE_GOALS = 3

POSITIONS = (DEFENSE, ATTACK)


@dataclass
class Phase:
    match_id: int
    player: int
    team: str
    position: str
    partner: int
    index: int = 0  # 0 = first phase of the player in this match, 1 = after the swap
    goals_for: int = 0
    goals_against: int = 0
    my_goals: int = 0  # goals of the player himself (no own goals)
    by_opp_attacker: int = 0  # conceded from the opponent's attacker
    by_opp_defender: int = 0  # conceded from the opponent's defender
    own_goals_against: int = 0  # own goals by the player's team
    # opponent attacker -> [goals conceded from him, all goals] (the opponent may swap mid-phase)
    vs_attacker: dict = field(default_factory=lambda: defaultdict(lambda: [0, 0]))

    @property
    def total(self):
        return self.goals_for + self.goals_against


def match_phases(match_id, lineup_ids, events, target=10, head_start=(0, 0)):
    """All phases of one live match: list of :class:`Phase`.

    ``lineup_ids`` is ``(blue_defender, blue_attacker, red_defender, red_attacker)``.
    The goal that triggers a swap still belongs to the phase before it.
    """
    state = lineup.GameState(*lineup_ids, target=target, lenient=True, head_start=head_start)
    open_phase = {}  # player -> current Phase
    done = []
    count = defaultdict(int)

    def current(pid, team, position, partner):
        phase = open_phase.get(pid)
        if phase is None or phase.position != position:
            if phase is not None:
                done.append(phase)
            phase = Phase(
                match_id=match_id, player=pid, team=team, position=position, partner=partner,
                index=count[pid],
            )
            count[pid] += 1
            open_phase[pid] = phase
        return phase

    for event in events:
        if event.kind == lineup.GOAL:
            # Lineup *before* the goal: it decides who was where.
            snapshot = {team: (ts.defender, ts.attacker) for team, ts in state.teams.items()}
            phases = {}
            for team in (BLUE, RED):
                defender, attacker = snapshot[team]
                phases[defender] = current(defender, team, DEFENSE, attacker)
                phases[attacker] = current(attacker, team, ATTACK, defender)
            try:
                state.apply(event)
            except lineup.RuleError:
                continue
            credited = event.team
            own_goal = event.shot_type == OWN_GOAL
            opp_def, opp_att = snapshot[credited]
            for pid, phase in phases.items():
                vs = phase.vs_attacker[snapshot[other_team(phase.team)][1]]
                vs[1] += 1
                if phase.team == credited:
                    phase.goals_for += 1
                    if not own_goal and event.scorer == pid:
                        phase.my_goals += 1
                else:
                    phase.goals_against += 1
                    if own_goal:
                        phase.own_goals_against += 1
                    elif event.scorer == opp_att:
                        phase.by_opp_attacker += 1
                        vs[0] += 1
                    elif event.scorer == opp_def:
                        phase.by_opp_defender += 1
        else:
            try:
                state.apply(event)
            except lineup.RuleError:
                continue
    done.extend(open_phase.values())
    return [p for p in done if p.total > 0]


def phases_for_matches(matches, events_by_match):
    """Phases of all live ``matches`` (events from ``events_by_match``)."""
    from ..models import Match

    out = []
    for m in matches:
        if m.mode != Match.MODE_LIVE:
            continue
        out.extend(match_phases(m.pk, m.lineup, events_by_match.get(m.pk, []), m.target_score, m.head_start))
    return out


def load_phases(matches=None, player_ids=None):
    """Phases of the counted live matches (optionally a subset), grouped by nothing."""
    from ..models import Match
    from .progress import _events_by_match

    qs = Match.objects.counted().filter(mode=Match.MODE_LIVE) if matches is None else matches.filter(mode=Match.MODE_LIVE)
    matches = list(qs.order_by("ended_at", "id"))
    phases = phases_for_matches(matches, _events_by_match([m.pk for m in matches]))
    if player_ids is not None:
        phases = [p for p in phases if p.player in player_ids]
    return phases


# --------------------------------------------------------------------- aggregation
def _per10(value, total):
    return round(10 * value / total, 1) if total else None


@dataclass
class RoleLine:
    """Aggregated values of one player at one position."""

    position: str
    phases: int = 0
    goals_for: int = 0
    goals_against: int = 0
    my_goals: int = 0
    by_opp_attacker: int = 0
    by_opp_defender: int = 0
    clean: int = 0  # defense: phases without a goal against; attack: without a goal of the opp. defender
    extra: dict = field(default_factory=dict)

    def add(self, p):
        self.phases += 1
        self.goals_for += p.goals_for
        self.goals_against += p.goals_against
        self.my_goals += p.my_goals
        self.by_opp_attacker += p.by_opp_attacker
        self.by_opp_defender += p.by_opp_defender
        if self.position == DEFENSE and p.goals_against == 0 and p.goals_for > 0:
            self.clean += 1
        if self.position == ATTACK and p.by_opp_defender == 0 and p.total >= MIN_INTERCEPT_PHASE_GOALS:
            self.clean += 1

    @property
    def total(self):
        return self.goals_for + self.goals_against

    def as_dict(self):
        t = self.total
        return {
            "position": self.position,
            "phases": self.phases,
            "goals": t,
            "goals_for": self.goals_for,
            "goals_against": self.goals_against,
            "plus_minus": self.goals_for - self.goals_against,
            "for10": _per10(self.goals_for, t),
            "against10": _per10(self.goals_against, t),
            "my10": _per10(self.my_goals, t),
            "by_attacker10": _per10(self.by_opp_attacker, t),
            "by_defender10": _per10(self.by_opp_defender, t),
            "share": round(100 * self.my_goals / self.goals_for) if self.goals_for else None,
            "clean": self.clean,
            "enough": t >= MIN_RANK_GOALS,
        }


def role_lines(phases):
    """player_id -> {DEFENSE: RoleLine, ATTACK: RoleLine}."""
    lines = defaultdict(lambda: {pos: RoleLine(pos) for pos in POSITIONS})
    for p in phases:
        lines[p.player][p.position].add(p)
    return lines


def _score_rows(phases, key, min_goals):
    groups = defaultdict(lambda: [0, 0])
    for p in phases:
        g = groups[key(p)]
        g[0] += p.goals_for
        g[1] += p.goals_against
    rows = []
    for k, (gf, ga) in groups.items():
        if gf + ga >= min_goals:
            rows.append({"key": k, "goals": gf + ga, "for10": _per10(gf, gf + ga), "against10": _per10(ga, gf + ga)})
    return rows


def player_roles(player, viewer=None):
    """Everything for the profile card "Hinten & Vorne"."""
    from ..models import Match, Player

    matches = Match.objects.counted().involving(player)
    phases = load_phases(matches, {player.pk})
    lines = role_lines(phases)[player.pk]
    defense, attack = lines[DEFENSE].as_dict(), lines[ATTACK].as_dict()

    favourite = None
    if defense["goals"] >= MIN_ROLE_GOALS and attack["goals"] >= MIN_ROLE_GOALS:
        diff = round(defense["for10"] - attack["for10"], 1)
        if diff:
            favourite = {"position": DEFENSE if diff > 0 else ATTACK, "diff": abs(diff)}

    # Partners per role: my position + partner
    combos = _score_rows(phases, lambda p: (p.position, p.partner), MIN_PAIR_GOALS)
    combos.sort(key=lambda r: (-r["for10"], -r["goals"]))
    # Toughest attacker against me while I defend (only shown to the player himself)
    rivals = []
    if viewer is not None and viewer.pk == player.pk:
        groups = defaultdict(lambda: [0, 0])
        for p in phases:
            if p.position == DEFENSE:
                for opp, (conceded, total) in p.vs_attacker.items():
                    groups[opp][0] += conceded
                    groups[opp][1] += total
        rivals = [
            {"key": pid, "goals": total, "conceded10": _per10(conceded, total)}
            for pid, (conceded, total) in groups.items()
            if total >= MIN_PAIR_GOALS and conceded
        ]
        rivals.sort(key=lambda r: (-r["conceded10"], -r["goals"]))
    ids = {r["key"][1] for r in combos} | {r["key"] for r in rivals}
    players = Player.objects.in_bulk(ids)
    best_combos = []
    for r in combos[:3]:
        position, partner = r["key"]
        best_combos.append({**r, "position": position, "partner": players.get(partner)})
    toughest = [{**r, "player": players.get(r["key"])} for r in rivals[:3]]

    return {
        "roles_any": bool(phases),
        "role_defense": defense,
        "role_attack": attack,
        "favourite_role": favourite,
        "role_combos": best_combos,
        "role_rivals": toughest,
        "role_min_goals": MIN_RANK_GOALS,
        "role_min_pair": MIN_PAIR_GOALS,
    }


def role_rankings(season=None):
    """Rankings "Beste Abwehr" and "Bester Sturm" (players with enough goals)."""
    from ..models import Match, Player

    matches = Match.objects.counted()
    if season is not None:
        matches = season.matches(matches)
    lines = role_lines(load_phases(matches))
    players = Player.objects.filter(active=True).in_bulk(list(lines))
    out = {}
    for position, sort_key in ((DEFENSE, lambda r: (r["against10"], -r["goals"])),
                               (ATTACK, lambda r: (-r["for10"], -r["goals"]))):
        ranked, pending = [], []
        for pid, by_pos in lines.items():
            if pid not in players:
                continue
            row = by_pos[position].as_dict()
            if not row["goals"]:
                continue
            row["player"] = players[pid]
            (ranked if row["enough"] else pending).append(row)
        ranked.sort(key=sort_key)
        for i, row in enumerate(ranked, start=1):
            row["rank"] = i
        pending.sort(key=lambda r: -r["goals"])
        out[position] = {"ranked": ranked, "pending": pending}
    return out


def player_role_counters(player):
    """Badge counters derived from phases (see progress.PlayerProgress)."""
    from ..models import Match

    phases = load_phases(Match.objects.counted().involving(player), {player.pk})
    return {"intercept_phases": role_lines(phases)[player.pk][ATTACK].clean}
