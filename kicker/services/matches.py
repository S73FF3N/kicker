"""Database operations on matches, built on the pure engine in ``lineup``."""

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from ..constants import (
    BLUE,
    POSITION_LABELS,
    RED,
    SHOT_TYPES,
    TEAM_LABELS,
)
from ..models import Match, MatchEvent, Player
from . import lineup
from .rating import recompute_ratings


class StaleState(Exception):
    """The client acted on an outdated state (e.g. a double tap)."""


def _engine_events(match):
    return [
        lineup.Event(kind=e.kind, team=e.team, scorer=e.scorer_id, shot_type=e.shot_type or None)
        for e in match.events.all().order_by("seq")
    ]


def build_state(match):
    return lineup.replay(match.lineup, _engine_events(match), target=match.target_score)


def last_seq(match):
    return match.events.aggregate(m=Max("seq"))["m"] or 0


def _lock(match_id):
    return Match.objects.select_for_update().get(pk=match_id)


def _check(match, expected_seq):
    if match.status != Match.LIVE:
        raise lineup.RuleError("Das Spiel ist bereits beendet.")
    if expected_seq is not None and int(expected_seq) != last_seq(match):
        raise StaleState()


def _sync_score(match, state):
    match.score_blue = state.teams[BLUE].score
    match.score_red = state.teams[RED].score
    match.save(update_fields=["score_blue", "score_red"])


# --------------------------------------------------------------------- create
def create_live_match(*, blue_defender, blue_attacker, red_defender, red_attacker, target_score, user):
    lineup.GameState(  # validates the lineup
        blue_defender.pk, blue_attacker.pk, red_defender.pk, red_attacker.pk, target=target_score
    )
    return Match.objects.create(
        mode=Match.MODE_LIVE,
        status=Match.LIVE,
        blue_defender=blue_defender,
        blue_attacker=blue_attacker,
        red_defender=red_defender,
        red_attacker=red_attacker,
        target_score=target_score,
        created_by=user,
    )


@transaction.atomic
def create_manual_match(*, blue, red, score_blue, score_red, played_at, user, target_score=10):
    ids = [p.pk for p in blue + red]
    if len(set(ids)) != 4:
        raise lineup.RuleError("Ein Spiel braucht vier verschiedene Spieler.")
    match = Match.objects.create(
        mode=Match.MODE_MANUAL,
        status=Match.FINISHED,
        blue_defender=blue[0],
        blue_attacker=blue[1],
        red_defender=red[0],
        red_attacker=red[1],
        target_score=max(target_score, score_blue, score_red),
        score_blue=score_blue,
        score_red=score_red,
        started_at=played_at,
        ended_at=played_at,
        created_by=user,
    )
    recompute_ratings()
    return match


# ----------------------------------------------------------------- live play
@transaction.atomic
def add_goal(match_id, *, scorer_id, shot_type, user, expected_seq=None):
    match = _lock(match_id)
    _check(match, expected_seq)
    state = build_state(match)
    scorer_team = state.team_of(int(scorer_id)) if scorer_id is not None else None
    if scorer_team is None:
        raise lineup.RuleError("Der Schütze spielt nicht in diesem Spiel.")
    team = lineup.other_team(scorer_team) if shot_type == "own" else scorer_team
    record = state.apply(
        lineup.Event(kind=lineup.GOAL, team=team, scorer=int(scorer_id), shot_type=shot_type)
    )
    MatchEvent.objects.create(
        match=match,
        seq=last_seq(match) + 1,
        kind=MatchEvent.GOAL,
        team=team,
        scorer_id=int(scorer_id),
        shot_type=shot_type,
        scorer_position=record.position or "",
        created_by=user,
    )
    _sync_score(match, state)
    return match, state


@transaction.atomic
def add_swap(match_id, *, team, user, expected_seq=None):
    match = _lock(match_id)
    _check(match, expected_seq)
    state = build_state(match)
    state.apply(lineup.Event(kind=lineup.SWAP, team=team))
    MatchEvent.objects.create(
        match=match, seq=last_seq(match) + 1, kind=MatchEvent.SWAP, team=team, created_by=user
    )
    return match, state


@transaction.atomic
def undo(match_id, *, expected_seq=None):
    match = _lock(match_id)
    _check(match, expected_seq)
    last = match.events.order_by("-seq").first()
    if last is None:
        raise lineup.RuleError("Es gibt nichts rückgängig zu machen.")
    last.delete()
    state = build_state(match)
    _sync_score(match, state)
    return match, state


@transaction.atomic
def finish(match_id, *, expected_seq=None):
    match = _lock(match_id)
    _check(match, expected_seq)
    state = build_state(match)
    if not state.records or sum(state.score.values()) == 0:
        raise lineup.RuleError("Ein Spiel ohne Tore kann nicht beendet werden – breche es stattdessen ab.")
    _sync_score(match, state)
    match.status = Match.FINISHED
    match.ended_at = timezone.now()
    match.save(update_fields=["status", "ended_at"])
    recompute_ratings()
    return match


@transaction.atomic
def abort(match_id):
    match = _lock(match_id)
    if match.status != Match.LIVE:
        raise lineup.RuleError("Beendete Spiele können nur im Admin gelöscht werden.")
    match.delete()


@transaction.atomic
def delete_match(match):
    match.delete()
    recompute_ratings()


# ---------------------------------------------------------------- serialise
def _player(players, pid):
    p = players[pid]
    return {"id": p.pk, "name": p.display_name, "initials": p.initials}


def state_to_dict(match, state=None):
    state = state or build_state(match)
    players = {p.pk: p for p in Player.objects.filter(pk__in=match.lineup)}
    seq = last_seq(match)

    teams = {}
    for team, ts in state.teams.items():
        allowed, reason = state.can_swap(team)
        teams[team] = {
            "label": TEAM_LABELS[team],
            "score": ts.score,
            "own_scored": ts.own_scored,
            "defender": _player(players, ts.defender),
            "attacker": _player(players, ts.attacker),
            "swapped": ts.swapped,
            "can_swap": allowed,
            "swap_hint": reason,
        }

    db_events = {e.seq: e for e in match.events.all()}
    events = []
    for seq_no, record in zip(sorted(db_events), state.records):
        ev = record.event
        events.append(
            {
                "seq": seq_no,
                "kind": ev.kind,
                "team": ev.team,
                "team_label": TEAM_LABELS[ev.team],
                "scorer": _player(players, ev.scorer) if ev.scorer else None,
                "shot_type": ev.shot_type,
                "shot_label": SHOT_TYPES[ev.shot_type][0] if ev.shot_type else None,
                "position": record.position,
                "position_label": POSITION_LABELS.get(record.position),
                "forced_swap": record.forced_swap,
                "score": record.score,
            }
        )

    return {
        "id": match.pk,
        "status": match.status,
        "target": match.target_score,
        "seq": seq,
        "version": f"{match.status}:{seq}",
        "score": state.score,
        "decided": state.decided,
        "winner": state.winner,
        "teams": teams,
        "events": events,
        "shot_types": [
            {"key": key, "label": label, "positions": list(positions)}
            for key, (label, positions) in SHOT_TYPES.items()
        ],
        "url": match.get_absolute_url(),
    }
