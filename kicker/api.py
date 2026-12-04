"""JSON endpoints used by the live match screen."""

import json

from django.shortcuts import get_object_or_404
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from .access import kicker_api_required
from .constants import TEAMS
from .models import Match
from .services import matches as svc
from .services.lineup import RuleError


def _body(request):
    try:
        return json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return {}


def _state_response(match, state=None, status=200):
    match.refresh_from_db()
    return JsonResponse(svc.state_to_dict(match, state), status=status)


def _run(request, pk, action):
    match = get_object_or_404(Match, pk=pk)
    try:
        result = action(_body(request))
    except svc.StaleState:
        data = svc.state_to_dict(match)
        data["error"] = "Der Spielstand hat sich inzwischen geändert – bitte noch einmal prüfen."
        return JsonResponse(data, status=409)
    except RuleError as exc:
        data = svc.state_to_dict(match) if match.status == Match.LIVE else {}
        data["error"] = str(exc)
        return JsonResponse(data, status=400)
    return result


@require_GET
@kicker_api_required
def state(request, pk):
    match = get_object_or_404(Match, pk=pk)
    return JsonResponse(svc.state_to_dict(match))


@require_POST
@kicker_api_required
def goal(request, pk):
    def action(body):
        match, st = svc.add_goal(
            pk,
            scorer_id=body.get("scorer"),
            shot_type=body.get("shot_type"),
            rod=body.get("rod"),
            user=request.user,
            expected_seq=body.get("seq"),
        )
        return _state_response(match, st)

    return _run(request, pk, action)


@require_POST
@kicker_api_required
def swap(request, pk):
    def action(body):
        team = body.get("team")
        if team not in TEAMS:
            raise RuleError("Unbekanntes Team.")
        match, st = svc.add_swap(pk, team=team, user=request.user, expected_seq=body.get("seq"))
        return _state_response(match, st)

    return _run(request, pk, action)


@require_POST
@kicker_api_required
def undo(request, pk):
    def action(body):
        match, st = svc.undo(pk, expected_seq=body.get("seq"))
        return _state_response(match, st)

    return _run(request, pk, action)


@require_POST
@kicker_api_required
def finish(request, pk):
    def action(body):
        match = svc.finish(pk, expected_seq=body.get("seq"))
        return JsonResponse({"status": match.status, "redirect": reverse("kicker:match", args=[pk]) + "?neu=1"})

    return _run(request, pk, action)


@require_POST
@kicker_api_required
def abort(request, pk):
    def action(body):
        svc.abort(pk)
        return JsonResponse({"status": "aborted", "redirect": reverse("kicker:dashboard")})

    return _run(request, pk, action)
