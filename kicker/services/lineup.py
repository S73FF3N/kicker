"""Pure game engine: score, positions and swap rules of a live match.

The engine is independent of Django models so it can be unit tested in
isolation. A match is fully described by its starting lineup and the ordered
list of events (goals and voluntary swaps). Forced swaps are *derived*: they
happen automatically when a team reaches 5 goals on the scoreboard.

House rules
-----------
* As soon as a team has 5 goals on the scoreboard, its two players swap
  positions. Own goals of the opponent count, too: the score decides.
* The trailing team may swap earlier, but not before the opponent has
  5 goals on the scoreboard.
* Each team swaps at most once per match.
* Each player operates two rods (defense: goalkeeper and defender, attack:
  midfield and striker). A goal may name the rod it was scored from.
* Own goals count for the opponent's score (and so towards its swap).
* A head start ("Vorgabe", e.g. 2:0) is part of the score from the start
  and counts towards the target and the swap like any other goal.

Finished matches are replayed *leniently*: they may have been recorded under
older rules (e.g. the swap used to ignore own goals), so rule violations there
are tolerated instead of raised.
"""

from dataclasses import dataclass, field

from ..constants import (
    ATTACK,
    BLUE,
    DEFENSE,
    OWN_GOAL,
    RED,
    RODS,
    SHOT_RODS,
    SHOT_TYPES,
    SWAP_AFTER_GOALS,
    TEAM_LABELS,
    other_team,
)

GOAL = "goal"
SWAP = "swap"
# Larger head starts would skip the swap at 5 goals.
MAX_HEAD_START = 4


class RuleError(ValueError):
    """Raised when an event violates the rules of the game."""


@dataclass
class Event:
    kind: str  # GOAL or SWAP
    team: str  # GOAL: team the goal counts for; SWAP: team that swaps
    scorer: int | None = None
    shot_type: str | None = None
    rod: str | None = None  # rod the goal was scored from (None for old goals)


@dataclass
class TeamState:
    defender: int
    attacker: int
    score: int = 0
    swapped: bool = False
    swap_forced: bool | None = None

    @property
    def players(self):
        return (self.defender, self.attacker)

    def position_of(self, player_id):
        if player_id == self.defender:
            return DEFENSE
        if player_id == self.attacker:
            return ATTACK
        return None

    def swap(self, forced):
        self.defender, self.attacker = self.attacker, self.defender
        self.swapped = True
        self.swap_forced = forced


@dataclass
class Record:
    """An applied event plus the information derived while applying it."""

    event: Event
    position: str | None = None  # position of the scorer at the time
    rod: str | None = None  # rod the goal was scored from, if recorded
    forced_swap: bool = False  # this goal triggered the team's forced swap
    score: dict = field(default_factory=dict)  # score after this event


class GameState:
    def __init__(self, blue_defender, blue_attacker, red_defender, red_attacker, target=10, lenient=False,
                 head_start=(0, 0)):
        players = [blue_defender, blue_attacker, red_defender, red_attacker]
        if len(set(players)) != 4:
            raise RuleError("Ein Spiel braucht vier verschiedene Spieler.")
        if target < 1:
            raise RuleError("Das Torziel muss mindestens 1 sein.")
        self.target = target
        self.lenient = lenient
        start_blue, start_red = head_start
        if min(start_blue, start_red) < 0 or max(start_blue, start_red) >= min(target, MAX_HEAD_START + 1):
            raise RuleError(f"Die Vorgabe muss zwischen 0 und {MAX_HEAD_START} Toren und unter dem Torziel liegen.")
        self.teams = {
            BLUE: TeamState(blue_defender, blue_attacker, score=start_blue),
            RED: TeamState(red_defender, red_attacker, score=start_red),
        }
        self.records: list[Record] = []

    # ------------------------------------------------------------------ queries
    @property
    def score(self):
        return {team: state.score for team, state in self.teams.items()}

    @property
    def decided(self):
        return any(state.score >= self.target for state in self.teams.values())

    @property
    def winner(self):
        blue, red = self.teams[BLUE].score, self.teams[RED].score
        if blue == red:
            return None
        return BLUE if blue > red else RED

    def team_of(self, player_id):
        for team, state in self.teams.items():
            if player_id in state.players:
                return team
        return None

    def can_swap(self, team):
        """Return ``(allowed, reason)`` for a voluntary swap of ``team``."""
        own, opp = self.teams[team], self.teams[other_team(team)]
        if self.decided:
            return False, "Das Spiel ist bereits entschieden."
        if own.swapped:
            return False, "Dieses Team hat bereits gewechselt."
        if opp.score < SWAP_AFTER_GOALS:
            return False, f"Wechsel erst, wenn der Gegner {SWAP_AFTER_GOALS} Tore geschossen hat."
        if own.score >= opp.score:
            return False, "Nur das zurückliegende Team darf vorzeitig wechseln."
        return True, ""

    def allowed_shot_types(self, position, rod=None):
        if rod is not None:
            return [key for key, (_, rods) in SHOT_RODS.items() if rod in rods]
        return [key for key, (_, positions) in SHOT_TYPES.items() if position in positions]

    # ---------------------------------------------------------------- mutations
    def apply(self, event):
        if event.kind == GOAL:
            return self._apply_goal(event)
        if event.kind == SWAP:
            return self._apply_swap(event)
        raise RuleError(f"Unbekanntes Ereignis: {event.kind}")

    def _apply_goal(self, event):
        if event.team not in self.teams:
            raise RuleError("Unbekanntes Team.")
        if self.decided:
            raise RuleError("Das Spiel ist bereits entschieden.")
        if event.shot_type not in SHOT_TYPES:
            raise RuleError("Unbekannte Schussart.")

        credited = self.teams[event.team]
        own_goal = event.shot_type == OWN_GOAL
        # The scorer plays for the credited team, except for own goals.
        scorer_team = other_team(event.team) if own_goal else event.team
        position = self.teams[scorer_team].position_of(event.scorer)
        if position is None:
            raise RuleError(
                f"Der Schütze spielt nicht für Team {TEAM_LABELS[scorer_team]}."
            )
        label, positions = SHOT_TYPES[event.shot_type]
        if position not in positions and not self.lenient:
            raise RuleError(f"{label} ist von dieser Position aus nicht möglich.")
        if event.rod is not None and not self.lenient:
            if event.rod not in RODS:
                raise RuleError("Unbekannte Stange.")
            rod_label, rod_position = RODS[event.rod]
            if rod_position != position:
                raise RuleError(f"Der Schütze steht gerade nicht an der Stange „{rod_label}“.")
            if event.rod not in SHOT_RODS[event.shot_type][1]:
                raise RuleError(f"{label} ist von der Stange „{rod_label}“ aus nicht möglich.")

        credited.score += 1
        record = Record(event=event, position=position, rod=event.rod)
        if credited.score == SWAP_AFTER_GOALS and not credited.swapped and not self.decided:
            credited.swap(forced=True)
            record.forced_swap = True
        record.score = self.score
        self.records.append(record)
        return record

    def _apply_swap(self, event):
        if event.team not in self.teams:
            raise RuleError("Unbekanntes Team.")
        allowed, reason = self.can_swap(event.team)
        if not allowed and not self.lenient:
            raise RuleError(reason)
        if self.teams[event.team].swapped:
            # Lenient replay: the team already swapped under the current rules.
            record = Record(event=event, score=self.score)
            self.records.append(record)
            return record
        self.teams[event.team].swap(forced=False)
        record = Record(event=event, score=self.score)
        self.records.append(record)
        return record


def replay(lineup, events, target=10, lenient=False, head_start=(0, 0)):
    """Build a :class:`GameState` from a lineup tuple and a list of events.

    ``lineup`` is ``(blue_defender, blue_attacker, red_defender, red_attacker)``
    with the players' *starting* positions.
    """
    state = GameState(*lineup, target=target, lenient=lenient, head_start=head_start)
    for event in events:
        state.apply(event)
    return state
