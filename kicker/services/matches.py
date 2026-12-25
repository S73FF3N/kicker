"""Database operations on matches, built on the pure engine in ``lineup``."""

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from ..constants import (
    BLUE,
    DEFAULT_ROD,
    POSITION_LABELS,
    RED,
    ROD_LABELS,
    RODS,
    SHOT_RODS,
    SHOT_TYPES,
    TEAM_LABELS,
    infer_rod,
)
from ..models import Match, MatchEvent, Player
from . import lineup
from .recompute import recompute_all
from ..tenancy import is_kicker_admin
from .settings import tracks_shots


class StaleState(Exception):
    """The client acted on an outdated state (e.g. a double tap)."""


def _engine_events(match):
    return [
        lineup.Event(
            kind=e.kind, team=e.team, scorer=e.scorer_id, shot_type=e.shot_type or None,
            rod=e.scorer_rod or None,
        )
        for e in match.events.all().order_by("seq")
    ]


def build_state(match, strict_next=False):
    """Replay the stored events. They were validated when they were entered, so
    they are replayed leniently (older matches may follow older rules).
    ``strict_next`` makes the returned state validate the next event again."""
    state = lineup.replay(
        match.lineup, _engine_events(match), target=match.target_score, lenient=True, head_start=match.head_start
    )
    state.lenient = not strict_next
    return state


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
def create_live_match(*, blue_defender, blue_attacker, red_defender, red_attacker, target_score, user,
                      head_start_blue=0, head_start_red=0, origin="", proof_player_id=None):
    head_start_blue, head_start_red = head_start_blue or 0, head_start_red or 0
    if head_start_blue and head_start_red:
        raise lineup.RuleError("Nur ein Team kann eine Vorgabe bekommen.")
    lineup.GameState(  # validates the lineup and the head start
        blue_defender.pk, blue_attacker.pk, red_defender.pk, red_attacker.pk, target=target_score,
        head_start=(head_start_blue, head_start_red),
    )
    return Match.objects.create(
        mode=Match.MODE_LIVE,
        status=Match.LIVE,
        blue_defender=blue_defender,
        blue_attacker=blue_attacker,
        red_defender=red_defender,
        red_attacker=red_attacker,
        target_score=target_score,
        head_start_blue=head_start_blue,
        head_start_red=head_start_red,
        score_blue=head_start_blue,
        score_red=head_start_red,
        created_by=user,
        origin=origin,
        proof_player_id=proof_player_id,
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
    if confirmers(match):
        match.confirmation = Match.PENDING
        match.save(update_fields=["confirmation"])
    else:
        recompute_all()
    return match


# --------------------------------------------------------------- confirmation
def _creator_team(match):
    from ..models import Player

    player = (Player.objects.filter(organization=match.organization_id, user=match.created_by).first()
              if match.created_by_id else None)
    return match.team_of(player) if player else None


def confirmers(match):
    """Players whose user accounts may confirm a manually entered result.

    These are the players of the team opposing the person who entered it. If
    that person did not play, any other participant may confirm; a staff
    member who did not play needs no confirmation at all, since staff may
    confirm any result anyway. Players without a user account cannot
    confirm; if nobody is left, the result counts without confirmation.
    """
    creator_team = _creator_team(match)
    if creator_team is None and match.created_by is not None and is_kicker_admin(match.created_by, match.organization_id):
        return []
    if creator_team == BLUE:
        candidates = match.red_players
    elif creator_team == RED:
        candidates = match.blue_players
    else:
        candidates = match.players
    return [
        p for p in candidates if p.user_id is not None and p.user_id != match.created_by_id
    ]


def can_confirm(match, user):
    if match.status != Match.FINISHED or match.confirmation == Match.CONFIRMED:
        return False
    if is_kicker_admin(user, match.organization_id):
        return True
    # A disputed result may only be confirmed by staff.
    if match.confirmation == Match.DISPUTED:
        return False
    return any(p.user_id == user.pk for p in confirmers(match))


def can_withdraw(match, user):
    """The person who entered an unconfirmed result may take it back."""
    return (
        match.status == Match.FINISHED
        and match.confirmation != Match.CONFIRMED
        and (is_kicker_admin(user, match.organization_id) or match.created_by_id == user.pk)
    )


@transaction.atomic
def confirm(match, user):
    match = _lock(match.pk)
    if not can_confirm(match, user):
        raise lineup.RuleError("Du kannst dieses Ergebnis nicht bestätigen.")
    match.confirmation = Match.CONFIRMED
    match.confirmed_by = user
    match.confirmed_at = timezone.now()
    match.save(update_fields=["confirmation", "confirmed_by", "confirmed_at"])
    recompute_all()
    return match


@transaction.atomic
def dispute(match, user, reason=""):
    match = _lock(match.pk)
    if match.confirmation != Match.PENDING or not can_confirm(match, user):
        raise lineup.RuleError("Du kannst dieses Ergebnis nicht ablehnen.")
    match.confirmation = Match.DISPUTED
    match.confirmed_by = user
    match.confirmed_at = timezone.now()
    match.dispute_reason = reason.strip()[:200]
    match.save(update_fields=["confirmation", "confirmed_by", "confirmed_at", "dispute_reason"])
    return match


@transaction.atomic
def withdraw(match, user):
    match = _lock(match.pk)
    if not can_withdraw(match, user):
        raise lineup.RuleError("Du kannst dieses Ergebnis nicht zurückziehen.")
    # Unconfirmed matches never entered the derived data, so no recompute is needed.
    match.delete()


def awaiting_confirmation(user):
    """Unconfirmed results ``user`` is asked to confirm."""
    pending = Match.objects.filter(status=Match.FINISHED, confirmation=Match.PENDING).select_related(
        "blue_defender", "blue_attacker", "red_defender", "red_attacker", "created_by"
    )
    return [m for m in pending if any(p.user_id == user.pk for p in confirmers(m))]


# ----------------------------------------------------------------- live play
@transaction.atomic
def add_goal(match_id, *, scorer_id, shot_type, user, rod=None, expected_seq=None):
    """Record a goal. ``rod`` is the rod it was scored from; when omitted it is
    filled in if the shot type and the scorer's position allow only one rod."""
    match = _lock(match_id)
    _check(match, expected_seq)
    state = build_state(match, strict_next=True)
    try:
        scorer_id = int(scorer_id)
    except (TypeError, ValueError):
        raise lineup.RuleError("Der Schütze spielt nicht in diesem Spiel.")
    scorer_team = state.team_of(scorer_id)
    if scorer_team is None:
        raise lineup.RuleError("Der Schütze spielt nicht in diesem Spiel.")
    if shot_type not in UNTRACKED_KINDS and not tracks_shots(match.competition_id):
        raise lineup.RuleError("In diesem Wettbewerb werden keine Schussarten erfasst.")
    if rod in ("", None):
        rod = infer_rod(shot_type, state.teams[scorer_team].position_of(scorer_id))
    team = lineup.other_team(scorer_team) if shot_type == "own" else scorer_team
    record = state.apply(
        lineup.Event(kind=lineup.GOAL, team=team, scorer=scorer_id, shot_type=shot_type, rod=rod)
    )
    MatchEvent.objects.create(
        match=match,
        seq=last_seq(match) + 1,
        kind=MatchEvent.GOAL,
        team=team,
        scorer_id=scorer_id,
        shot_type=shot_type,
        scorer_position=record.position or "",
        scorer_rod=record.rod or "",
        created_by=user,
    )
    _sync_score(match, state)
    return match, state


@transaction.atomic
def add_swap(match_id, *, team, user, expected_seq=None):
    match = _lock(match_id)
    _check(match, expected_seq)
    state = build_state(match, strict_next=True)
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
    recompute_all()
    return match


@transaction.atomic
def abort(match_id):
    match = _lock(match_id)
    if match.status != Match.LIVE:
        raise lineup.RuleError("Beendete Spiele können nur im Admin gelöscht werden.")
    match.delete()
    from .wagers import settle

    settle()  # refund the tips on this match


@transaction.atomic
def delete_match(match):
    match.delete()
    recompute_all()


# ---------------------------------------------------------------- serialise
def _player(players, pid):
    p = players[pid]
    return {"id": p.pk, "name": p.display_name, "real_name": p.real_name, "initials": p.initials, "avatar": str(p.avatar_svg)}


def shot_types_for(match):
    """The goal kinds the live screen offers: every shot type, or only "Tor" and "Eigentor" in a
    competition that does not record shot types."""
    tracked = tracks_shots(match.competition_id)
    labels = {} if tracked else {"other": "Tor"}
    return [{"key": key, "label": labels.get(key, label), "positions": list(SHOT_TYPES[key][1]), "rods": list(rods)}
            for key, (label, rods) in SHOT_RODS.items() if tracked or key in UNTRACKED_KINDS]


UNTRACKED_KINDS = ("other", "own")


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
                "rod": record.rod,
                # Where the goal came from: the rod if recorded, else front/back.
                "position_label": ROD_LABELS.get(record.rod) or POSITION_LABELS.get(record.position),
                "forced_swap": record.forced_swap,
                "score": record.score,
            }
        )

    return {
        "id": match.pk,
        "status": match.status,
        "target": match.target_score,
        "head_start": {"blue": match.head_start_blue, "red": match.head_start_red},
        "seq": seq,
        "version": f"{match.status}:{seq}",
        "score": state.score,
        "decided": state.decided,
        "winner": state.winner,
        "teams": teams,
        "events": events,
        "shot_types": shot_types_for(match),
        "rods": [
            {"key": key, "label": label, "position": position, "default": DEFAULT_ROD[position] == key}
            for key, (label, position) in RODS.items()
        ],
        "url": match.get_absolute_url(),
    }
