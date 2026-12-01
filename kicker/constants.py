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

# Number of own goals after which a team has to swap positions.
SWAP_AFTER_GOALS = 5

DEFAULT_TARGET_SCORE = 10

OWN_GOAL = "own"
OTHER = "other"

# key -> (label, positions from which this shot can be scored)
SHOT_TYPES = {
    "push": ("Push-Shot", (DEFENSE, ATTACK)),
    "pull": ("Pull-Shot", (DEFENSE, ATTACK)),
    "bandino": ("Bandino", (DEFENSE,)),
    "frontpin": ("Front-Pin", (DEFENSE, ATTACK)),
    "snake": ("Snake-Shot", (ATTACK,)),
    OTHER: ("Sonstiges", (DEFENSE, ATTACK)),
    OWN_GOAL: ("Eigentor", (DEFENSE, ATTACK)),
}
SHOT_TYPE_CHOICES = [(key, label) for key, (label, _) in SHOT_TYPES.items()]

# A rating is shown as "vorläufig" until a player has this many rated matches.
PROVISIONAL_MATCHES = 8


def other_team(team):
    return RED if team == BLUE else BLUE
