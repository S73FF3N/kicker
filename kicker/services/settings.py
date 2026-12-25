"""Settings of a competition (games per match day, shot types) and what follows from them.

Without a competition (an organisation that uses the Kickerliga as a whole) the defaults apply:
2 games per match day, shot types on.
"""

from ..tenancy import current_competition_id, current_org_id

DEFAULT_GAMES_PER_DAY = 2
MAX_GAMES_PER_DAY = 8


class Defaults:
    games_per_day = DEFAULT_GAMES_PER_DAY
    track_shots = True


def for_competition(competition_id=None):
    """The settings of a competition (default: the one in scope); defaults if it has none."""
    from ..models import CompetitionSettings

    competition_id = getattr(competition_id, "pk", competition_id) or current_competition_id()
    if competition_id is None:
        return Defaults()
    return CompetitionSettings.objects.filter(competition_id=competition_id).first() or Defaults()


def games_per_day():
    return for_competition().games_per_day


def tracks_shots(competition_id=None):
    """Shot types are recorded in this competition (default: the one in scope)."""
    return for_competition(competition_id).track_shots


def shots_shown(org_id=None):
    """Shot skills, skill crowns and shot badges are shown for the organisation: unless none of its
    running Kickerliga competitions records shot types any more."""
    from organizations.models import KICKER, Competition

    from ..models import CompetitionSettings

    org_id = getattr(org_id, "pk", org_id) or current_org_id()
    if org_id is None:
        return True
    running = Competition.objects.filter(organization=org_id, app=KICKER, archived=False)
    if not running.exists():
        return True
    off = CompetitionSettings.objects.filter(competition__in=running, track_shots=False).count()
    return off < running.count()


def shots_shown_here():
    """On pages of the competition in scope: its own setting; elsewhere the organisation's."""
    return tracks_shots() if current_competition_id() else shots_shown()
