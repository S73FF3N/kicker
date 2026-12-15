"""Shared constants for the kicker league."""

# The keys are stored in the database and used in the API and CSS classes;
# the teams are shown to players as white and black (TEAM_LABELS).
BLUE = "blue"
RED = "red"
TEAMS = (BLUE, RED)
TEAM_LABELS = {BLUE: "Weiß", RED: "Schwarz"}

DEFENSE = "defense"
ATTACK = "attack"
POSITION_LABELS = {DEFENSE: "Hinten", ATTACK: "Vorne"}

# Goals on the scoreboard (own goals of the opponent included) after which a team swaps positions.
SWAP_AFTER_GOALS = 5

DEFAULT_TARGET_SCORE = 10

OWN_GOAL = "own"
OTHER = "other"

# Each player operates two rods: the defense player the goalkeeper and the
# defender rod, the attack player the midfield and the striker rod.
GOALIE = "goalie"
DEFENDER = "defender"
MIDFIELD = "midfield"
STRIKER = "striker"
# key -> (label, position of the player who operates it)
RODS = {
    GOALIE: ("Torwart", DEFENSE),
    DEFENDER: ("Verteidiger", DEFENSE),
    MIDFIELD: ("Mittelfeld", ATTACK),
    STRIKER: ("Sturm", ATTACK),
}
ROD_LABELS = {key: label for key, (label, _) in RODS.items()}
ROD_CHOICES = list(ROD_LABELS.items())
# Rod preselected on the live screen when a player of this position scores.
DEFAULT_ROD = {DEFENSE: DEFENDER, ATTACK: STRIKER}


def rods_of(position):
    return [key for key, (_, pos) in RODS.items() if pos == position]


ALL_RODS = tuple(RODS)
DEFENSE_RODS = (GOALIE, DEFENDER)
ATTACK_RODS = (MIDFIELD, STRIKER)

# key -> (label, rods from which this shot can be scored). Adjust here if the
# house rules differ; positions are derived from the rods.
SHOT_RODS = {
    "push": ("Push-Shot", (GOALIE, DEFENDER, STRIKER)),
    "pull": ("Pull-Shot", (GOALIE, DEFENDER, STRIKER)),
    "bandino": ("Bandino", DEFENSE_RODS),
    "frontpin": ("Front-Pin", (GOALIE, DEFENDER, STRIKER)),
    "backpin": ("Back-Pin", (DEFENDER, MIDFIELD, STRIKER)),
    "snake": ("Snake-Shot", (GOALIE, DEFENDER, STRIKER)),
    "block": ("Block", ATTACK_RODS),
    "johnwayne": ("John Wayne", (STRIKER,)),
    "dribbling": ("Dribbling", (STRIKER,)),
    "slingshot": ("Slingshot", (STRIKER,)),
    OTHER: ("Sonstiges", ALL_RODS),
    OWN_GOAL: ("Eigentor", ALL_RODS),
}

# key -> (label, positions from which this shot can be scored)
SHOT_TYPES = {
    key: (label, tuple(p for p in (DEFENSE, ATTACK) if any(RODS[r][1] == p for r in rods)))
    for key, (label, rods) in SHOT_RODS.items()
}
SHOT_TYPE_CHOICES = [(key, label) for key, (label, _) in SHOT_TYPES.items()]


def infer_rod(shot_type, position):
    """The rod a goal must have come from, if the shot and position leave only one."""
    rods = [r for r in SHOT_RODS.get(shot_type, ("", ()))[1] if RODS[r][1] == position]
    return rods[0] if len(rods) == 1 else None

# A rating is shown as "vorläufig" until a player has this many rated matches.
PROVISIONAL_MATCHES = 8


def other_team(team):
    return RED if team == BLUE else BLUE
