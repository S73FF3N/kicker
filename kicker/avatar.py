"""Avatar drawing: lives in the shared app ``avatars`` (repo noxt-avatars) since the quiz uses it too.

This module keeps the old import path (``from kicker import avatar``). The Kickerliga stores a
player's outfit in ``Player.avatar``; the look (face, hair, build, animal …) is shared with the
other noxt! apps through ``avatars.services`` (see ``Player.avatar_config``).
"""

from avatars.drawing import *  # noqa: F401,F403
from avatars.drawing import (  # noqa: F401  (names used across the Kickerliga)
    DEFAULT, HUMAN_ONLY, MULTI, NEON, NUMBER_DEFAULT, OPTIONS, OUTFIT, choices, clean, colour, render,
)

CONTEXT = "kicker"

# The Kickerliga's name in the shared avatars app (its own look, if the player wants one).
AVATAR_CONTEXT = "kicker"
