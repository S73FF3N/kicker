from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .access import current_player, kicker_required
from .constants import TEAM_LABELS
from .forms import ClaimPlayerForm, ManualMatchForm, NewMatchForm
from .models import Match, Player
from .services import matches as match_service
from .services import stats
from .services.lineup import RuleError

_MATCH_RELATED = ("blue_defender", "blue_attacker", "red_defender", "red_attacker")


@kicker_required
def dashboard(request):
    from .gamification import level_info

    board = stats.leaderboard()
    me = current_player(request.user)
    progress = None
    if me:
        progress = {
            "level": level_info(stats.player_xp([me.pk]).get(me.pk, 0)),
            "next_badges": stats.badge_progress(me)[:2],
        }
    return render(
        request,
        "kicker/dashboard.html",
        {
            "me": me,
            "progress": progress,
            "crowns": sorted(stats.crowns().values(), key=lambda c: c["name"]),
            "top": board[:5],
            "live_matches": Match.objects.filter(status=Match.LIVE).select_related(*_MATCH_RELATED),
            "recent": Match.objects.filter(status=Match.FINISHED)
            .select_related(*_MATCH_RELATED)
            .order_by("-ended_at")[:5],
        },
    )


@kicker_required
def new_match(request):
    form = NewMatchForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            match = match_service.create_live_match(user=request.user, **form.cleaned_data)
        except RuleError as exc:
            form.add_error(None, str(exc))
        else:
            return redirect("kicker:live", match.pk)
    return render(request, "kicker/match_new.html", {"form": form})


@kicker_required
def manual_match(request):
    form = ManualMatchForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            match = match_service.create_manual_match(
                blue=[d["blue_1"], d["blue_2"]],
                red=[d["red_1"], d["red_2"]],
                score_blue=d["score_blue"],
                score_red=d["score_red"],
                played_at=d["played_at"],
                user=request.user,
            )
        except RuleError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "Spiel eingetragen.")
            return redirect("kicker:match", match.pk)
    return render(request, "kicker/match_manual.html", {"form": form})


@kicker_required
def live(request, pk):
    match = get_object_or_404(Match.objects.select_related(*_MATCH_RELATED), pk=pk)
    if match.status != Match.LIVE:
        return redirect("kicker:match", pk)
    return render(
        request,
        "kicker/live.html",
        {"match": match, "initial_state": match_service.state_to_dict(match)},
    )


@kicker_required
def match_detail(request, pk):
    match = get_object_or_404(Match.objects.select_related(*_MATCH_RELATED), pk=pk)
    if match.status == Match.LIVE:
        return redirect("kicker:live", pk)
    changes = stats.rating_changes(match)
    rewards = stats.match_rewards(match)
    teams = []
    for team, players in (("blue", match.blue_players), ("red", match.red_players)):
        teams.append(
            {
                "key": team,
                "label": TEAM_LABELS[team],
                "score": match.score_blue if team == "blue" else match.score_red,
                "won": match.winner == team,
                "players": [
                    {"player": p, "change": changes.get(p.pk), "reward": rewards.get(p.pk)}
                    for p in players
                ],
            }
        )
    state = match_service.state_to_dict(match) if match.mode == Match.MODE_LIVE else None
    return render(
        request,
        "kicker/match_detail.html",
        {
            "match": match,
            "teams": teams,
            "events": state["events"] if state else [],
            "just_finished": request.GET.get("neu") == "1",
            "has_badges": any(r["badges"] for r in rewards.values()),
        },
    )


@kicker_required
@require_POST
def match_delete(request, pk):
    if not request.user.is_staff:
        messages.error(request, "Nur Admins dürfen Spiele löschen.")
        return redirect("kicker:match", pk)
    match = get_object_or_404(Match, pk=pk)
    match_service.delete_match(match)
    messages.success(request, "Spiel gelöscht, Ratings neu berechnet.")
    return redirect("kicker:matches")


@kicker_required
def match_list(request):
    qs = Match.objects.filter(status=Match.FINISHED).select_related(*_MATCH_RELATED).order_by("-ended_at")
    player_id = request.GET.get("spieler")
    selected = None
    if player_id and player_id.isdigit():
        selected = Player.objects.filter(pk=player_id).first()
        if selected:
            qs = stats._player_matches(selected).order_by("-ended_at")
    page = Paginator(qs, 20).get_page(request.GET.get("seite"))
    return render(
        request,
        "kicker/match_list.html",
        {"page": page, "players": Player.objects.all(), "selected": selected},
    )


@kicker_required
def leaderboard(request):
    return render(request, "kicker/leaderboard.html", {"rows": stats.leaderboard()})


@kicker_required
def player_detail(request, pk):
    player = get_object_or_404(Player, pk=pk)
    profile = stats.player_profile(player)
    profile["recent_matches"] = profile["matches"][:10]
    profile.update(stats.player_gamification(player, current_player(request.user)))
    return render(request, "kicker/player_detail.html", profile)


@kicker_required
def badges(request):
    gallery = stats.badge_gallery(current_player(request.user))
    return render(request, "kicker/badges.html", gallery)


@kicker_required
def claim_player(request):
    me = current_player(request.user)
    if me:
        return redirect("kicker:player", me.pk)
    form = ClaimPlayerForm(
        request.POST or None,
        initial={"name": request.user.get_full_name() or request.user.get_username()},
    )
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if d["existing"]:
            player = d["existing"]
            player.user = request.user
            player.save(update_fields=["user"])
        else:
            player = Player.objects.create(user=request.user, name=d["name"], nickname=d["nickname"])
        messages.success(request, f"Willkommen in der Kickerliga, {player.display_name}!")
        return redirect("kicker:dashboard")
    return render(request, "kicker/claim.html", {"form": form})
