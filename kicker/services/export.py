"""Data export: CSV tables for spreadsheets and a complete JSON backup.

The CSV files use a semicolon as separator and start with a UTF-8 byte order
mark, so that a German Excel opens them correctly with a double click.
"""

import csv
import io

from django.utils import timezone

from ..constants import POSITION_LABELS, ROD_LABELS, SHOT_TYPES, TEAM_LABELS
from ..models import Match, MatchEvent, Player, RatingSnapshot, Season

DATE_FORMAT = "%Y-%m-%d %H:%M"


def _local(dt):
    return timezone.localtime(dt).strftime(DATE_FORMAT) if dt else ""


def _csv(header, rows):
    buf = io.StringIO()
    buf.write("﻿")
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue()


def _matches(season=None):
    qs = Match.objects.filter(status=Match.FINISHED).select_related(
        "blue_defender", "blue_attacker", "red_defender", "red_attacker"
    )
    if season is not None:
        qs = season.matches(qs)
    return qs.order_by("ended_at", "id")


def matches_csv(season=None):
    ratings = {
        (match_id, player_id): delta
        for match_id, player_id, delta in RatingSnapshot.objects.values_list("match_id", "player_id", "delta")
    }
    rows = []
    for m in _matches(season):
        winner = TEAM_LABELS.get(m.winner, "") if m.winner else "unentschieden"
        rows.append(
            [
                m.pk,
                _local(m.ended_at),
                m.get_mode_display(),
                m.get_confirmation_display(),
                *(p.display_name for p in m.players),
                m.score_blue,
                m.score_red,
                winner,
                "ja" if m.is_rated else "nein",
                *(ratings.get((m.pk, p.pk), "") for p in m.players),
            ]
        )
    header = [
        "Spiel", "Datum", "Erfassung", "Bestätigung",
        "Weiß hinten", "Weiß vorne", "Schwarz hinten", "Schwarz vorne",
        "Tore Weiß", "Tore Schwarz", "Sieger", "Gewertet",
        "Rating Weiß hinten", "Rating Weiß vorne", "Rating Schwarz hinten", "Rating Schwarz vorne",
    ]
    return _csv(header, rows)


def goals_csv(season=None):
    """One row per goal or voluntary swap of live-recorded matches."""
    matches = {m.pk: m for m in _matches(season).filter(mode=Match.MODE_LIVE)}
    events = (
        MatchEvent.objects.filter(match_id__in=matches.keys())
        .select_related("scorer")
        .order_by("match__ended_at", "match_id", "seq")
    )
    rows = []
    score = {}
    for e in events:
        m = matches[e.match_id]
        s = score.setdefault(m.pk, {"blue": 0, "red": 0})
        if e.kind == MatchEvent.GOAL:
            s[e.team] += 1
        rows.append(
            [
                m.pk,
                _local(m.ended_at),
                e.seq,
                e.get_kind_display(),
                TEAM_LABELS.get(e.team, e.team),
                e.scorer.display_name if e.scorer else "",
                SHOT_TYPES[e.shot_type][0] if e.shot_type in SHOT_TYPES else "",
                POSITION_LABELS.get(e.scorer_position, ""),
                ROD_LABELS.get(e.scorer_rod, ""),
                f"{s['blue']}:{s['red']}",
            ]
        )
    header = ["Spiel", "Datum", "Nr.", "Art", "Team", "Schütze", "Schussart", "Position", "Stange", "Spielstand"]
    return _csv(header, rows)


def leaderboard_csv(rows):
    header = ["Platz", "Spieler", "Rating", "Spiele", "Siege", "Siegquote %", "Level", "Vorläufig"]
    return _csv(
        header,
        [
            [
                "" if r["provisional"] else r["rank"],
                r["player"].display_name,
                r["rating"],
                r["matches"],
                r["wins"],
                r["win_rate"],
                r["level"],
                "ja" if r["provisional"] else "nein",
            ]
            for r in rows
        ],
    )


def full_backup():
    """Everything that is not derived: players, seasons, matches with their events.

    Ratings, XP and badges are left out because they are recomputed from the
    match history.
    """
    events = {}
    for e in MatchEvent.objects.order_by("match_id", "seq"):
        events.setdefault(e.match_id, []).append(
            {
                "seq": e.seq,
                "kind": e.kind,
                "team": e.team,
                "scorer": e.scorer_id,
                "shot_type": e.shot_type,
                "scorer_position": e.scorer_position,
                "scorer_rod": e.scorer_rod,
                "created_at": e.created_at.isoformat(),
            }
        )
    return {
        "exported_at": timezone.now().isoformat(),
        "players": [
            {"id": p.pk, "name": p.name, "nickname": p.nickname, "active": p.active,
             "created_at": p.created_at.isoformat()}
            for p in Player.objects.order_by("pk")
        ],
        "seasons": [
            {"id": s.pk, "name": s.name, "start_date": s.start_date.isoformat(),
             "end_date": s.end_date.isoformat(), "min_matches": s.min_matches}
            for s in Season.objects.order_by("start_date")
        ],
        "matches": [
            {
                "id": m.pk,
                "status": m.status,
                "mode": m.mode,
                "confirmation": m.confirmation,
                "blue_defender": m.blue_defender_id,
                "blue_attacker": m.blue_attacker_id,
                "red_defender": m.red_defender_id,
                "red_attacker": m.red_attacker_id,
                "target_score": m.target_score,
                "score_blue": m.score_blue,
                "score_red": m.score_red,
                "started_at": m.started_at.isoformat(),
                "ended_at": m.ended_at.isoformat() if m.ended_at else None,
                "events": events.get(m.pk, []),
            }
            for m in Match.objects.order_by("pk")
        ],
    }
