"""Tournaments: competitions of kind "Turnier" (plan section 6, no. 7).

- Fixed teams of two players who take part in the competition; the leads (or the organisation's
  admins) put them in while the tournament is open for entries.
- **Draw:** teams are seeded by the sum of their players' ratings (Kickerliga rating of the
  organisation; new players count as 1000). Knock-out: a bracket of the next power of two, the best
  seeds get the byes. Group stage: teams go into the groups in a snake by seed, everyone plays
  everyone in the group; afterwards the best ``advance`` of each group play the knock-out rounds
  (group winners seeded first, so the winner of A meets the runner-up of B).
- **Games** are ordinary matches of the competition: "Spiel starten" fills in the line-up, and
  :func:`sync` links every counted match between the two teams of an open fixture to it (the
  earliest one after the draw), whether played live or entered afterwards. Winners move on to the
  next round; the winner of the final wins the tournament. A deleted or unconfirmed match frees the
  fixture again.
- Group table: 2 points per win, then goal difference, goals scored.
"""

import math
import random

from django.db import transaction
from django.utils import timezone

from ..models import Fixture, Match, Tournament, TournamentTeam


class TournamentError(Exception):
    pass


BASE_RATING = 1000


# ------------------------------------------------------------------------------------ set-up
def tournament_for(competition):
    """The competition's tournament (created on first use)."""
    tournament, _ = Tournament.objects.get_or_create(competition=competition)
    return tournament


def add_team(tournament, name, player_1, player_2):
    if tournament.status != Tournament.SETUP:
        raise TournamentError("Das Turnier ist schon ausgelost.")
    if player_1 == player_2:
        raise TournamentError("Ein Team braucht zwei verschiedene Spieler.")
    taken = {pid for team in tournament.teams.all() for pid in team.player_ids}
    if player_1.pk in taken or player_2.pk in taken:
        raise TournamentError("Ein Spieler steht schon in einem anderen Team.")
    name = (name or "").strip() or f"{player_1.display_name} & {player_2.display_name}"
    if tournament.teams.filter(name__iexact=name).exists():
        raise TournamentError("Diesen Teamnamen gibt es schon.")
    return TournamentTeam.objects.create(tournament=tournament, name=name[:40], player_1=player_1, player_2=player_2)


def remove_team(tournament, team):
    if tournament.status != Tournament.SETUP:
        raise TournamentError("Das Turnier ist schon ausgelost.")
    team.delete()


def seeding(teams):
    """Teams sorted by the sum of their players' current ratings (best first)."""
    from .stats import current_ratings

    ratings = {pid: snap.rating for pid, snap in current_ratings().items()}
    return sorted(teams, key=lambda t: (-(ratings.get(t.player_1_id, BASE_RATING)
                                          + ratings.get(t.player_2_id, BASE_RATING)), t.name.lower()))


def bracket_order(size):
    """Seed numbers (1-based) in bracket order, so 1 and 2 can only meet in the final:
    4 -> [1, 4, 2, 3], 8 -> [1, 8, 4, 5, 2, 7, 3, 6]."""
    order = [1]
    while len(order) < size:
        n = len(order) * 2
        order = [x for seed in order for x in (seed, n + 1 - seed)]
    return order


@transaction.atomic
def draw(tournament, rng=None):
    """Seed the teams and create the fixtures."""
    rng = rng or random.Random()
    teams = list(tournament.teams.all())
    if tournament.status != Tournament.SETUP:
        raise TournamentError("Das Turnier ist schon ausgelost.")
    if len(teams) < 2:
        raise TournamentError("Es braucht mindestens zwei Teams.")
    ordered = seeding(teams)
    for seed, team in enumerate(ordered, start=1):
        team.seed = seed
        team.save(update_fields=["seed"])
    tournament.fixtures.all().delete()
    if tournament.format == Tournament.GROUPS:
        groups = max(1, min(tournament.groups, len(teams) // 2))
        if groups * max(1, tournament.advance) < 2:
            raise TournamentError("Aus den Gruppen müssen mindestens zwei Teams weiterkommen.")
        _build_groups(tournament, ordered, groups)
    else:
        _build_ko(tournament, ordered)
    tournament.status = Tournament.RUNNING
    tournament.started_at = timezone.now()
    tournament.save(update_fields=["status", "started_at"])
    sync(tournament)
    return tournament


def _build_groups(tournament, ordered, groups):
    for index, team in enumerate(ordered):  # snake: 1 2 3 3 2 1 …
        lap, pos = divmod(index, groups)
        team.group = pos + 1 if lap % 2 == 0 else groups - pos
        team.save(update_fields=["group"])
    for group in range(1, groups + 1):
        members = [t for t in ordered if t.group == group]
        slot = 0
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                Fixture.objects.create(tournament=tournament, stage=Fixture.GROUP, group=group, round=1, slot=slot,
                                       team_a=a, team_b=b)
                slot += 1


def _build_ko(tournament, ordered):
    size = 2 ** math.ceil(math.log2(max(2, len(ordered))))
    order = bracket_order(size)
    rounds = int(math.log2(size))
    for round_ in range(1, rounds + 1):
        for slot in range(size // 2 ** round_):
            a = b = None
            if round_ == 1:
                seed_a, seed_b = order[2 * slot], order[2 * slot + 1]
                a = ordered[seed_a - 1] if seed_a <= len(ordered) else None
                b = ordered[seed_b - 1] if seed_b <= len(ordered) else None
            Fixture.objects.create(tournament=tournament, stage=Fixture.KO, round=round_, slot=slot, team_a=a, team_b=b)


# ------------------------------------------------------------------------------------ results
def _sides(match):
    return (frozenset((match.blue_defender_id, match.blue_attacker_id)),
            frozenset((match.red_defender_id, match.red_attacker_id)))


def _winner_of(fixture, match):
    """The team that won ``match`` (a counted match between the fixture's teams), or ``None``."""
    if match.score_blue == match.score_red:
        return None
    blue, _ = _sides(match)
    blue_won = match.score_blue > match.score_red
    a_is_blue = fixture.team_a.player_ids == blue
    return fixture.team_a if a_is_blue == blue_won else fixture.team_b


def _link_matches(tournament):
    open_fixtures = [f for f in tournament.fixtures.select_related("team_a", "team_b")
                     if f.match_id is None and f.team_a_id and f.team_b_id]
    if not open_fixtures:
        return
    candidates = list(Match.objects.counted().filter(competition=tournament.competition_id, fixture__isnull=True,
                                                    ended_at__gte=tournament.started_at).order_by("ended_at", "id"))
    for fixture in open_fixtures:
        teams = {fixture.team_a.player_ids, fixture.team_b.player_ids}
        for match in candidates:
            if set(_sides(match)) == teams:
                fixture.match = match
                fixture.save(update_fields=["match"])
                candidates.remove(match)
                break


@transaction.atomic
def sync(tournament):
    """Link played matches, set winners, move them on, build the knock-out stage after the groups."""
    if tournament.status == Tournament.SETUP:
        return tournament
    _link_matches(tournament)
    fixtures = list(tournament.fixtures.select_related("team_a", "team_b", "match"))
    counted = set(Match.objects.counted().filter(pk__in=[f.match_id for f in fixtures if f.match_id])
                  .values_list("pk", flat=True))
    for fixture in fixtures:
        changed = []
        if fixture.match_id and fixture.match_id not in counted:
            fixture.match = None  # deleted, unconfirmed or disputed: the fixture is open again
            changed.append("match")
        if fixture.stage == Fixture.KO and fixture.round == 1 and (fixture.team_a_id is None) != (fixture.team_b_id is None):
            winner = fixture.team_a or fixture.team_b  # bye
        elif fixture.match_id:
            winner = _winner_of(fixture, fixture.match)
        else:
            winner = None
        if (winner.pk if winner else None) != fixture.winner_id:
            fixture.winner = winner
            changed.append("winner")
        if changed:
            fixture.save(update_fields=changed)
    ko = sorted((f for f in fixtures if f.stage == Fixture.KO), key=lambda f: (f.round, f.slot))
    if not ko and fixtures and all(f.winner_id for f in fixtures):  # group stage done
        advancers = advancing_teams(tournament)
        _build_ko(tournament, advancers)
        return sync(tournament)
    by_pos = {(f.round, f.slot): f for f in ko}
    for fixture in ko:
        nxt = by_pos.get((fixture.round + 1, fixture.slot // 2))
        if nxt is None or nxt.match_id:
            continue
        field = "team_a" if fixture.slot % 2 == 0 else "team_b"
        if getattr(nxt, f"{field}_id") != fixture.winner_id:
            setattr(nxt, field, fixture.winner)
            nxt.winner = None
            nxt.save(update_fields=[field, "winner"])
    champion = ko[-1].winner if ko else None  # the final is the last knock-out fixture
    status = Tournament.FINISHED if champion else Tournament.RUNNING
    if tournament.winner_id != (champion.pk if champion else None) or tournament.status != status:
        tournament.winner = champion
        tournament.status = status
        tournament.save(update_fields=["winner", "status"])
    return tournament


def sync_all():
    """After every recompute (in the scope of an organisation): bring all running tournaments up to date."""
    for tournament in Tournament.objects.exclude(status=Tournament.SETUP):
        sync(tournament)


# ------------------------------------------------------------------------------------ reading
def standings(tournament, group):
    """Group table: dicts with team, played, won, lost, goals, against, diff, points; best first."""
    rows = {t.pk: {"team": t, "played": 0, "won": 0, "lost": 0, "goals": 0, "against": 0}
            for t in tournament.teams.filter(group=group)}
    for fixture in tournament.fixtures.filter(stage=Fixture.GROUP, group=group).select_related("match"):
        match, winner = fixture.match, fixture.winner_id
        if not (match and winner):
            continue
        blue, _ = _sides(match)
        a_goals, b_goals = ((match.score_blue, match.score_red) if fixture.team_a.player_ids == blue
                            else (match.score_red, match.score_blue))
        for team_id, mine, theirs in ((fixture.team_a_id, a_goals, b_goals), (fixture.team_b_id, b_goals, a_goals)):
            row = rows[team_id]
            row["played"] += 1
            row["goals"] += mine
            row["against"] += theirs
            row["won" if team_id == winner else "lost"] += 1
    out = list(rows.values())
    for row in out:
        row["diff"] = row["goals"] - row["against"]
        row["points"] = 2 * row["won"]
    out.sort(key=lambda r: (-r["points"], -r["diff"], -r["goals"], r["team"].seed or 99, r["team"].name.lower()))
    return out


def advancing_teams(tournament):
    """The teams that reach the knock-out stage, in seeding order: all group winners first (by
    group), then all runners-up, …"""
    groups = sorted(set(tournament.teams.exclude(group=None).values_list("group", flat=True)))
    tables = {g: [row["team"] for row in standings(tournament, g)] for g in groups}
    out = []
    for rank in range(tournament.advance):
        for group in groups:
            if rank < len(tables[group]):
                out.append(tables[group][rank])
    return out


ROUND_NAMES = {1: "Finale", 2: "Halbfinale", 3: "Viertelfinale", 4: "Achtelfinale"}


def bracket(tournament):
    """Knock-out rounds for display: ``[{"name", "fixtures"}]``."""
    ko = list(tournament.fixtures.filter(stage=Fixture.KO).select_related("team_a", "team_b", "match", "winner"))
    if not ko:
        return []
    rounds = max(f.round for f in ko)
    return [{"name": ROUND_NAMES.get(rounds - r + 1, f"Runde {r}"),
             "fixtures": [f for f in ko if f.round == r]} for r in range(1, rounds + 1)]
