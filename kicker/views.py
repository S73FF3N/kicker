from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST

from .access import current_player, kicker_required, org_wide
from .constants import PROVISIONAL_MATCHES, TEAM_LABELS
from .forms import (
    ClaimPlayerForm,
    DisputeForm,
    ManualMatchForm,
    NewMatchForm,
    AvatarForm,
    RatingCalcForm,
    ProfileForm,
    MatchmakerForm,
    BountyForm,
    ChallengeForm,
    ScheduleMatchForm,
)
from .models import Match, Player, Season
from avatars import services as shared_avatars
from .avatar import AVATAR_CONTEXT

from . import avatar as avatar_service
from .services import export
from .services import matches as match_service
from . import shop as shop_catalogue
from .services import care as care_service
from .services import schedule, unlocks, wagers, wallet
from .services import coins, explain, forecast, matchmaker, roles, stats
from .services.lineup import RuleError
from .templatetags.kicker_origin import read_token as read_origin_token
from .services.rating import MU, SIGMA, margin_factor
from .services.teams import win_probability
from .services import settings as settings_service
from .tenancy import is_kicker_admin

_MATCH_RELATED = ("blue_defender", "blue_attacker", "red_defender", "red_attacker")


def _challenges_waiting_for(player):
    """Open challenges ``player`` still has to answer."""
    from .models import Challenge

    if player is None:
        return []
    wagers.settle()  # expire old ones first
    qs = Challenge.objects.filter(status=Challenge.OPEN).select_related("created_by", "partner", "opponent_1", "opponent_2")
    return [c for c in qs if player.pk in c.player_ids and player.pk not in c.accepted]


@kicker_required
def dashboard(request):
    from .gamification import level_info

    schedule.run_if_due()
    season = Season.current()
    board = stats.season_leaderboard(season) if season else stats.leaderboard()
    to_confirm = match_service.awaiting_confirmation(request.user)
    me = current_player(request)
    progress = None
    if me:
        progress = {
            "level": level_info(stats.player_xp([me.pk]).get(me.pk, 0)),
            "next_badges": stats.badge_progress(me)[:2],
            "coins": coins.balance(me),
        }
    return render(
        request,
        "kicker/dashboard.html",
        {
            "me": me,
            "season": season,
            "to_confirm": to_confirm[:3],
            "to_confirm_more": len(to_confirm) - 3,
            "progress": progress,
            "crowns": (sorted(stats.crowns().values(), key=lambda c: c["name"])
                       if settings_service.shots_shown_here() else []),
            "top": board[:5],
            "proof": matchmaker.cached_proof_suggestion(),
            "care": care_service.this_week(),
            "match_day": schedule.today_for(me),
            "my_challenges": _challenges_waiting_for(me),
            "care_reward": coins.COIN_TABLE_CARE,
            "live_matches": Match.objects.filter(status=Match.LIVE).select_related(*_MATCH_RELATED),
            "recent": Match.objects.counted()
            .select_related(*_MATCH_RELATED)
            .order_by("-ended_at")[:5],
        },
    )


@kicker_required
def new_match(request):
    # The matchmaker links here with the line-up (and a head start) as query parameters.
    fields = NewMatchForm.lineup_fields + ("head_start_blue", "head_start_red")
    prefill = {f: request.GET[f] for f in fields if request.GET.get(f, "").isdigit()}
    if request.GET.get("quelle"):
        prefill["quelle"] = request.GET["quelle"]
    form = NewMatchForm(request.POST or None, initial=prefill)
    if request.method == "POST" and form.is_valid():
        data = dict(form.cleaned_data)
        token = data.pop("quelle", "")
        ids = [data[f].pk for f in NewMatchForm.lineup_fields]
        origin, proof_player = read_origin_token(token, ids) if token else ("", None)
        try:
            match = match_service.create_live_match(user=request.user, origin=origin,
                                                    proof_player_id=proof_player, **data)
        except RuleError as exc:
            form.add_error(None, str(exc))
        else:
            return redirect("kicker:live", match.pk)
    return render(request, "kicker/match_new.html", {"form": form, "origin_hint": _origin_hint(prefill)})


def _origin_hint(prefill):
    """Tell the players about the Kickcoin bonus of a matchmaker suggestion."""
    try:
        ids = [int(prefill[f]) for f in NewMatchForm.lineup_fields]
    except (KeyError, ValueError):
        return ""
    origin, proof = read_origin_token(prefill.get("quelle", ""), ids) if prefill.get("quelle") else ("", None)
    if origin == Match.ORIGIN_PROOF:
        player = Player.objects.filter(pk=proof).first()
        return (f"Bewährungsprobe: {player} bekommt +{coins.COIN_PROOF} Kickcoins, "
                f"die anderen +{coins.COIN_PROOF_OTHERS} – solange die Aufstellung so bleibt.")
    if origin == Match.ORIGIN_QUEUE:
        return f"Spiel aus dem Matchmaker-Spielplan: +{coins.COIN_QUEUE} Kickcoins für alle – solange die Aufstellung so bleibt."
    return ""


@kicker_required
def manual_match(request):
    # Tournament fixtures link here with the teams filled in.
    prefill = {f: request.GET[f] for f in ("blue_1", "blue_2", "red_1", "red_2") if request.GET.get(f, "").isdigit()}
    form = ManualMatchForm(request.POST or None, initial=prefill)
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
            if match.confirmation == Match.PENDING:
                messages.info(request, "Spiel eingetragen. Es zählt, sobald das Gegnerteam es bestätigt hat.")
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
        {"match": match, "initial_state": match_service.state_to_dict(match), "stakes": _stakes_rows(match),
         "stakes_example": f"{match.target_score}:{match.target_score // 2}"},
    )


def _stakes_rows(match):
    """What a win or a defeat would mean for each player's rating ([] with a head start)."""
    if match.has_head_start:
        return []
    blue = [match.blue_defender_id, match.blue_attacker_id]
    red = [match.red_defender_id, match.red_attacker_id]
    table = explain.stakes(explain.current_skills(blue + red), blue, red, match.target_score)
    return [{"player": p, "team": match.team_of(p), "win": table[p.pk][0], "loss": table[p.pk][1]}
            for p in match.blue_players + match.red_players]


@kicker_required
def stakes_api(request):
    """JSON for the new-match form: rating change on a win / a defeat per player."""
    keys = ("blue_defender", "blue_attacker", "red_defender", "red_attacker")
    try:
        ids = [int(request.GET[k]) for k in keys]
        target = max(1, min(20, int(request.GET.get("target_score") or 10)))
    except (KeyError, ValueError):
        return JsonResponse({"error": "Vier Spieler wählen."}, status=400)
    if len(set(ids)) < 4:
        return JsonResponse({"error": "Vier verschiedene Spieler wählen."}, status=400)
    players = Player.objects.in_bulk(ids)
    if len(players) < 4:
        return JsonResponse({"error": "Unbekannter Spieler."}, status=400)
    blue, red = ids[:2], ids[2:]
    skills = explain.current_skills(ids)
    table = explain.stakes(skills, blue, red, target)
    p_blue = win_probability([skills.get(p, (MU, SIGMA)) for p in blue], [skills.get(p, (MU, SIGMA)) for p in red])
    return JsonResponse({
        "p_blue": round(100 * p_blue),
        "example": f"{target}:{target // 2}",
        "players": [{"name": players[p].display_name, "real_name": players[p].real_name, "team": "blue" if p in blue else "red",
                     "win": table[p][0], "loss": table[p][1]} for p in ids],
    })


@kicker_required
def rating_help(request):
    form = RatingCalcForm(request.GET or None)
    calc = None
    if request.GET and form.is_valid():
        d = form.cleaned_data
        blue, red = [d["blue_1"].pk, d["blue_2"].pk], [d["red_1"].pk, d["red_2"].pk]
        skills = explain.current_skills(blue + red)
        p_blue, result = explain.simulate(skills, blue, red, d["score_blue"], d["score_red"])
        calc = {
            "p_blue": round(100 * p_blue),
            "score": f'{d["score_blue"]}:{d["score_red"]}',
            "rows": [{"player": d[k], "team": "blue" if k.startswith("blue") else "red", "b": result[d[k].pk],
                      "spread": explain.spread(*skills[d[k].pk]) if d[k].pk in skills else None}
                     for k in ("blue_1", "blue_2", "red_1", "red_2")],
        }
    # worked example: four new players, 10:6
    _, example = explain.simulate({}, [-1, -2], [-3, -4], 10, 6)
    factors = [(f"10:{x}", f"{margin_factor(10, x):.2f}".replace(".", ",")) for x in (9, 7, 5, 3, 0)]
    return render(request, "kicker/rating_help.html", {
        "form": form, "calc": calc, "example_win": example[-1], "example_loss": example[-3],
        "factors": factors, "min_matches": PROVISIONAL_MATCHES,
    })


def _spectator_awards(match, rewards):
    """Badges that spectators earned with a tip on this match: [(player, award)]."""
    others = [pid for pid, r in rewards.items() if pid not in match.lineup and r["awards"]]
    players = Player.objects.in_bulk(others)
    return [(players[pid], a) for pid in others for a in rewards[pid]["awards"]]


@kicker_required
def match_detail(request, pk):
    match = get_object_or_404(Match.objects.select_related(*_MATCH_RELATED), pk=pk)
    if match.status == Match.LIVE:
        return redirect("kicker:live", pk)
    changes = stats.rating_changes(match)
    rewards = stats.match_rewards(match)
    explained = explain.match_breakdowns(match) if changes else {}
    origins = {o.player_id: o for o in match.rating_origins.all()} if changes else {}
    teams = []
    for team, players in (("blue", match.blue_players), ("red", match.red_players)):
        teams.append(
            {
                "key": team,
                "label": TEAM_LABELS[team],
                "score": match.score_blue if team == "blue" else match.score_red,
                "won": match.winner == team,
                "players": [
                    {
                        "player": p, "change": changes.get(p.pk), "reward": rewards.get(p.pk),
                        "explain": explained.get(p.pk),
                        "origin": origins[p.pk] if p.pk in origins and p.pk in changes
                        and origins[p.pk].delta != changes[p.pk].delta else None,
                    }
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
            "confirmers": match_service.confirmers(match) if not match.is_counted else [],
            "can_confirm": match_service.can_confirm(match, request.user),
            "can_withdraw": match_service.can_withdraw(match, request.user),
            "dispute_form": DisputeForm(),
            "events": state["events"] if state else [],
            "just_finished": request.GET.get("neu") == "1",
            "has_badges": any(r["awards"] for r in rewards.values()),
            "spectator_awards": _spectator_awards(match, rewards),
            "check": forecast.match_check(match) if match.is_counted else None,
            "explained": bool(explained),
            "margin_factor": explain._factor(match) if explained else None,
            **_match_wagers(match),
        },
    )


def _match_wagers(match):
    """Tips, challenge and bounties decided by (or riding on) ``match``."""
    from .models import Bet, Bounty, Challenge

    bets = list(Bet.objects.filter(match=match).select_related("player").order_by("team", "created_at", "id"))
    for bet in bets:
        bet.percent = round(bet.chance * 100)
    challenges = list(Challenge.objects.filter(match=match)
                      .select_related("created_by", "partner", "opponent_1", "opponent_2"))
    bounties = list(Bounty.objects.filter(match=match).select_related("target", "placed_by"))
    names = {p.pk: p.full_label for p in match.players}
    for c in challenges:
        c.challengers_won = bool(c.winners) and c.winners[0] in c.team_ids
        c.winner_names = [names.get(pid, "?") for pid in c.winners]
        c.share = 2 * c.stake
    for b in bounties:
        b.winner_names = [names.get(pid, "?") for pid in b.winners]
    return {"bets": bets, "match_challenges": challenges, "match_bounties": bounties,
            "has_wagers": bool(bets or challenges or bounties)}


@kicker_required
@require_POST
def match_delete(request, pk):
    if not is_kicker_admin(request.user):
        messages.error(request, "Nur Admins dürfen Spiele löschen.")
        return redirect("kicker:match", pk)
    match = get_object_or_404(Match, pk=pk)
    _log(request, "match.deleted", f"hat das Spiel {match} vom {timezone.localtime(match.started_at):%d.%m.%Y} gelöscht")
    match_service.delete_match(match)
    messages.success(request, "Spiel gelöscht, Ratings neu berechnet.")
    return redirect("kicker:matches")


@kicker_required
@require_POST
def match_confirm(request, pk):
    match = get_object_or_404(Match.objects.select_related(*_MATCH_RELATED), pk=pk)
    disputed = match.confirmation == Match.DISPUTED
    try:
        match_service.confirm(match, request.user)
    except RuleError as exc:
        messages.error(request, str(exc))
    else:
        if disputed:  # only admins confirm disputed results
            _log(request, "match.confirmed", f"hat das abgelehnte Ergebnis {match} bestätigt")
        messages.success(request, "Ergebnis bestätigt – es zählt jetzt fürs Rating.")
    return redirect("kicker:match", pk)


@kicker_required
@require_POST
def match_dispute(request, pk):
    match = get_object_or_404(Match.objects.select_related(*_MATCH_RELATED), pk=pk)
    form = DisputeForm(request.POST)
    reason = form.cleaned_data["reason"] if form.is_valid() else ""
    try:
        match_service.dispute(match, request.user, reason)
    except RuleError as exc:
        messages.error(request, str(exc))
    else:
        messages.warning(request, "Ergebnis abgelehnt. Es zählt nicht, bis ein Admin es klärt.")
    return redirect("kicker:match", pk)


@kicker_required
@require_POST
def match_withdraw(request, pk):
    match = get_object_or_404(Match.objects.select_related(*_MATCH_RELATED), pk=pk)
    try:
        match_service.withdraw(match, request.user)
    except RuleError as exc:
        messages.error(request, str(exc))
        return redirect("kicker:match", pk)
    messages.success(request, "Ergebnis zurückgezogen.")
    return redirect("kicker:matches")


@kicker_required
def match_list(request):
    qs = Match.objects.filter(status=Match.FINISHED).select_related(*_MATCH_RELATED).order_by("-ended_at")
    player_id = request.GET.get("spieler")
    selected = None
    if player_id and player_id.isdigit():
        selected = Player.objects.filter(pk=player_id).first()
        if selected:
            qs = qs.involving(selected)
    page = Paginator(qs, 20).get_page(request.GET.get("seite"))
    return render(
        request,
        "kicker/match_list.html",
        {"page": page, "players": Player.objects.all(), "selected": selected},
    )


def _selected_season(request):
    """Season chosen via ``?saison=<id>``.

    ``?saison=gesamt`` or an empty value selects the all-time ranking. Without
    the parameter, the running season is shown, or all-time if none runs.
    """
    value = request.GET.get("saison")
    if value in ("gesamt", ""):
        return None
    if value and value.isdigit():
        return get_object_or_404(Season, pk=value)
    return Season.current()


@kicker_required
def leaderboard(request):
    season = _selected_season(request)
    rows = stats.season_leaderboard(season) if season else stats.leaderboard()
    if request.GET.get("format") == "csv":
        name = f"rangliste-{season.name if season else 'gesamt'}"
        return _download(export.leaderboard_csv(rows), name, "csv")
    bounties = wagers.open_bounties()
    for row in rows:
        row["bounty"] = bounties.get(row["player"].pk, 0)
    if not season:  # tooltip: estimate and safety deduction behind each overall rating
        skills = explain.current_skills()
        for row in rows:
            if row["player"].pk in skills:
                row["spread"] = explain.spread(*skills[row["player"].pk]).text
    return render(
        request,
        "kicker/leaderboard.html",
        {
            "rows": rows,
            "season": season,
            "seasons": Season.objects.all(),
            "min_matches": season.min_matches if season else PROVISIONAL_MATCHES,
        },
    )


@kicker_required
def role_rankings(request):
    season = _selected_season(request)
    rankings = roles.role_rankings(season)
    return render(
        request,
        "kicker/roles.html",
        {
            "defense": rankings[roles.DEFENSE],
            "attack": rankings[roles.ATTACK],
            "season": season,
            "seasons": Season.objects.all(),
            "min_goals": roles.MIN_RANK_GOALS,
        },
    )


@kicker_required
def tipper_rankings(request):
    season = _selected_season(request)
    return render(request, "kicker/tippers.html", {
        "board": wagers.tipper_ranking(season),
        "season": season,
        "seasons": Season.objects.all(),
    })


@kicker_required
def forecasts(request):
    return render(request, "kicker/forecasts.html", forecast.overview())


@kicker_required
def pairings(request):
    return render(request, "kicker/pairings.html", matchmaker.pairing_matrix(current_player(request)))


@kicker_required
def seasons(request):
    items = [
        {"season": s, "podium": stats.season_podium(s) if s.is_over else None}
        for s in Season.objects.all()
    ]
    return render(request, "kicker/seasons.html", {"items": items})


@kicker_required
def team_generator(request):
    """Old address of the team generator: forward to the matchmaker."""
    url = reverse("kicker:matchmaker")
    if request.GET:
        url += "?" + request.GET.urlencode()
    return redirect(url)


@kicker_required
def matchmaker_view(request):
    form = MatchmakerForm(request.GET or None)
    context = {"form": form, "modes": matchmaker.MODES, "min_matches": PROVISIONAL_MATCHES}
    if form.is_valid():
        players = list(form.cleaned_data["players"])
        mode, target = form.cleaned_data["mode"], form.cleaned_data["target"]
        ctx = matchmaker.load_context()
        ids = [p.pk for p in players]
        context.update(mode=mode, mode_label=matchmaker.MODE_LABELS[mode], target=target)
        if len(ids) == 4:
            context["analysis"] = matchmaker.analyse(ctx, ids, mode, target)
        else:
            queue, sitting = matchmaker.plan_queue(ctx, ids, mode, target=target)
            context["queue"] = [
                {"lineup": lu, "sitting": s, "expected": forecast.format_score(forecast.expected_score(lu.p_blue, target)),
                 "analyse_url": "?" + "&".join([f"players={pid}" for pid in lu.ids] + [f"mode={mode}", f"target={target}"]),
                 **matchmaker.present(ctx, lu)}
                for lu, s in zip(queue, sitting)
            ]
        context["candidates"] = [
            {"player": ctx.players[pid], "reason": matchmaker.public_reason(ctx, pid)}
            for pid, _ in matchmaker.proof_candidates(ctx, ids)
        ] if mode == "proof" else []
    return render(request, "kicker/matchmaker.html", context)


def _download(content, name, ext):
    from django.utils.text import slugify

    content_type = {"csv": "text/csv; charset=utf-8", "json": "application/json"}[ext]
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="kicker-{slugify(name)}.{ext}"'
    return response


@kicker_required
def export_page(request):
    return render(request, "kicker/export.html", {"seasons": Season.objects.all()})


@kicker_required
def export_file(request, kind):
    value = request.GET.get("saison", "")
    season = get_object_or_404(Season, pk=value) if value.isdigit() else None
    suffix = f"-{season.name}" if season else ""
    if kind == "spiele":
        return _download(export.matches_csv(season), f"spiele{suffix}", "csv")
    if kind == "tore":
        return _download(export.goals_csv(season), f"tore{suffix}", "csv")
    # kind == "komplett" (restricted by the URL pattern)
    response = JsonResponse(export.full_backup(), json_dumps_params={"ensure_ascii": False, "indent": 1})
    stamp = timezone.localdate().isoformat()
    response["Content-Disposition"] = f'attachment; filename="kicker-backup-{stamp}.json"'
    return response


@kicker_required
@org_wide
def player_detail(request, pk):
    player = get_object_or_404(Player, pk=pk)
    profile = stats.player_profile(player)
    profile["recent_matches"] = profile["matches"][:10]
    viewer = current_player(request)
    profile.update(stats.player_gamification(player, viewer))
    profile.update(roles.player_roles(player, viewer))
    profile["tailwind"] = matchmaker.player_tailwind(player) if viewer and viewer.pk == player.pk else None
    profile["season_titles"] = stats.season_titles(player)
    profile["spread"] = explain.current_spread(player)
    profile["coins"] = coins.balance(player)
    profile["bounty"] = wagers.open_bounties().get(player.pk, 0)
    if viewer and viewer.pk == player.pk:
        book = coins.ledger(player)
        profile["coin_ledger"], profile["coin_ledger_more"] = book[:10], book[10:]
        profile["coin_rules"] = coins.RULES
        profile["coin_daily_limit"] = coins.DAILY_MATCH_LIMIT
    history = explain.player_history(player)
    profile["rating_log"], profile["rating_log_more"] = history[:8], history[8:]
    return render(request, "kicker/player_detail.html", profile)


@kicker_required
def table_care(request):
    from .gamification import BADGES
    from .models import PlayerBadge, TableCare

    me = current_player(request)
    checked, note = [], ""
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "withdraw":
                care_service.withdraw(care_service.this_week(), request.user)
                messages.info(request, "Tischpflege zurückgenommen.")
                return redirect("kicker:care")
            checked, note = request.POST.getlist("task"), request.POST.get("note", "")[:200]
            if set(checked) != {key for key, _, _ in TableCare.TASKS}:
                raise RuleError("Für die Tischpflege gehören alle vier Aufgaben dazu.")
            care_service.record(me, note)
            messages.success(request, f"Danke für die Tischpflege! +{coins.COIN_TABLE_CARE} Kickcoins.")
            return redirect("kicker:care")
        except RuleError as exc:
            messages.error(request, str(exc))
    done = care_service.this_week()
    owned = set(PlayerBadge.objects.filter(player=me).values_list("key", flat=True)) if me else set()
    badges = [{"badge": b, "owned": b.key in owned, "secret": b.hidden and b.key not in owned}
              for b in BADGES if b.category == "care"]
    year, week, _ = timezone.localdate().isocalendar()
    return render(request, "kicker/care.html", {
        "me": me, "done": done, "can_withdraw": care_service.can_withdraw(done, request.user),
        "tasks": TableCare.TASKS, "checked": checked, "note": note, "reward": coins.COIN_TABLE_CARE,
        "week_label": f"Diese Woche · KW {week}", "badges": badges,
        "ranking": care_service.ranking()[:10], "history": care_service.history(),
    })


def _back(request, day=None):
    """Back to the page the form was sent from (calendar or day page)."""
    target = request.POST.get("next", "")
    if target.startswith("/") and not target.startswith("//"):
        return redirect(target)
    return redirect("kicker:match_day", day) if day else redirect("kicker:calendar")


@kicker_required
def calendar_view(request):
    from datetime import timedelta

    schedule.run_if_due()
    me = current_player(request)
    today = timezone.localdate()
    start = today - timedelta(days=today.weekday())  # Monday of this week
    rows = [r for r in schedule.calendar(start, schedule.CALENDAR_DAYS + today.weekday(), me) if r["date"] >= today]
    weeks = []
    for r in rows:
        if not weeks or r["week_start"]:
            year, week, _ = r["date"].isocalendar()
            weeks.append({"label": f"KW {week}", "days": []})
        weeks[-1]["days"].append(r)
    return render(request, "kicker/calendar.html", {
        "me": me, "weeks": weeks, "today": today, "run_hour": schedule.RUN_HOUR,
        "games_per_day": settings_service.games_per_day(), "horizon": schedule.HORIZON,
        "next_run": schedule.next_run_at(),
    })


@kicker_required
def match_day_view(request, day):
    me = current_player(request)
    row = schedule.calendar(day, 1, me)[0]
    today = timezone.localdate()
    form = None
    if row["is_match_day"] and day >= today:
        form = ScheduleMatchForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            d = form.cleaned_data
            try:
                schedule.schedule_individual(day, [d[f] for f in ScheduleMatchForm.lineup_fields], request.user, me)
            except RuleError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(request, "Spiel angesetzt. Es ist vorläufig, bis alle vier am Spieltag bestätigt haben.")
                return redirect("kicker:match_day", day)
    for sm in row["matches"]:
        sm.deletable = schedule.can_delete(sm, request.user)
    open_slots = sum(1 for sm in row["matches"] if sm.status == sm.DECLINED)
    return render(request, "kicker/match_day.html", {
        "me": me, "row": row, "day": day, "is_past": day < today, "form": form,
        "open_slots": open_slots, "run_hour": schedule.RUN_HOUR,
    })


@kicker_required
@require_POST
def match_day_ready(request, day):
    try:
        schedule.set_available(current_player(request), day, request.POST.get("ready") == "1")
    except RuleError as exc:
        messages.error(request, str(exc))
    return _back(request, day)


@kicker_required
@require_POST
def match_day_toggle(request, day):
    if not is_kicker_admin(request.user):
        messages.error(request, "Nur Admins können Spieltage umstellen.")
    else:
        value = request.POST.get("match_day") == "1"
        schedule.set_match_day(day, value, request.POST.get("note", ""))
        _log(request, "matchday.changed", f"hat den {day:%d.%m.%Y} {'zum' if value else 'aus dem'} Spieltag gemacht")
        messages.info(request, f"{day:%d.%m.} ist jetzt {'ein' if value else 'kein'} Spieltag.")
    return _back(request, day)


@kicker_required
@require_POST
def calendar_replan(request):
    if not is_kicker_admin(request.user):
        messages.error(request, "Nur Admins können den Spielplan neu berechnen.")
    else:
        n = schedule.run(force=True)
        messages.success(request, f"Spielplan neu berechnet: {n} vorläufige Spiele.")
    return redirect("kicker:calendar")


@kicker_required
@require_POST
def scheduled_answer(request, pk):
    from .models import ScheduledMatch

    sm = get_object_or_404(ScheduledMatch, pk=pk)
    player = current_player(request)
    if request.POST.get("player", "").isdigit() and is_kicker_admin(request.user):
        player = Player.objects.filter(pk=int(request.POST["player"])).first()
    answer = request.POST.get("answer")
    accept = answer in ("yes", "yes_take", "yes_stake")
    stake = request.POST.get("stake", "")
    try:
        if answer in ("take", "refuse"):  # confirmed before the stake was set
            sm = schedule.answer_challenge(pk, player, request.user, answer == "take")
            if sm.challenge.status == sm.challenge.ACTIVE:
                messages.success(request, "Herausforderung angenommen – alle vier sind dabei, es gilt!")
            elif answer == "take":
                messages.success(request, "Herausforderung angenommen.")
            else:
                messages.info(request, "Herausforderung abgelehnt. Alle bekommen ihren Einsatz zurück.")
            return _back(request, sm.date)
        if answer == "yes_stake" and not stake.isdigit():
            raise RuleError("Gib einen Einsatz an.")
        sm = schedule.respond(pk, player, request.user, accept, request.POST.get("reason", ""),
                              stake=int(stake) if answer == "yes_stake" else None,
                              take_challenge=answer == "yes_take")
    except RuleError as exc:
        messages.error(request, str(exc))
    else:
        if answer == "yes_stake":
            messages.success(request, f"Bestätigt und herausgefordert: {stake} Kickcoins gesetzt. "
                                      "Die Herausforderung gilt, sobald alle vier angenommen haben.")
        elif sm.challenge_id and sm.challenge.status == sm.challenge.DECLINED and answer == "yes":
            messages.info(request, "Bestätigt. Die Herausforderung ist damit abgelehnt, alle bekommen ihren Einsatz zurück.")
        elif not accept:
            messages.info(request, "Spiel abgesagt. Der Platz kann jetzt individuell neu besetzt werden.")
        elif sm.status == sm.CONFIRMED:
            messages.success(request, "Alle vier haben bestätigt – das Spiel steht!")
        else:
            messages.success(request, "Bestätigt. Sobald alle vier zugesagt haben, ist das Spiel nicht mehr vorläufig.")
    return _back(request, sm.date)


@kicker_required
@require_POST
def scheduled_delete(request, pk):
    from .models import ScheduledMatch

    sm = get_object_or_404(ScheduledMatch, pk=pk)
    if schedule.can_delete(sm, request.user):
        schedule.remove(ScheduledMatch.objects.filter(pk=sm.pk), "Erstattung: Spiel aus dem Kalender entfernt")
        messages.info(request, "Spiel entfernt.")
    else:
        messages.error(request, "Dieses Spiel kannst du nicht entfernen.")
    return _back(request, sm.date)


@kicker_required
def shop_view(request):
    me = current_player(request)
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if me is None:
                raise RuleError("Verknüpfe zuerst dein Konto mit einem Spieler.")
            slot, key = request.POST.get("slot", ""), request.POST.get("key", "")
            if action == "buy":
                wallet.buy(me, slot, key)
                messages.success(request, f"Gekauft: {shop_catalogue.item(slot, key).name}.")
            elif action == "wear":
                wallet.wear(me, slot, key)
            elif action == "motto":
                wallet.set_motto(me, request.POST.get("motto", ""))
                messages.success(request, "Profil-Spruch gespeichert.")
            elif action == "name_color":
                wallet.set_name_color(me, request.POST.get("name_color", ""))
                messages.success(request, "Namensfarbe gespeichert.")
        except RuleError as exc:
            messages.error(request, str(exc))
        return redirect(f"{reverse('kicker:shop')}#{request.POST.get('anchor', '')}")
    owned = wallet.owned(me)
    worn = (me.cosmetics or {}) if me else {}

    def rows(items):
        return [{"item": i, "owned": f"{i.slot}:{i.key}" in owned, "worn": worn.get(i.slot) == i.key,
                 "classes": shop_catalogue.avatar_classes({**worn, i.slot: i.key})} for i in items]

    config = avatar_service.clean(me.avatar_config if me else {})
    has_avatar = bool(me and me.has_avatar)
    owned_outfit = owned | wallet._wardrobe(me)  # pieces bought in another noxt! app count as owned

    def outfit_rows(items):
        return [{"item": i, "owned": f"{i.slot}:{i.key}" in owned_outfit, "worn": has_avatar and config[i.slot] == i.key,
                 "figure": avatar_service.render({**config, i.slot: i.key}, full=True)} for i in items]

    outfit = [{"slot": slot, "label": label, "anchor": f"outfit-{slot}",
               "rows": outfit_rows({"top": shop_catalogue.TOPS, "bottom": shop_catalogue.BOTTOMS,
                                    "shoes": shop_catalogue.SHOES}[slot])}
              for slot, label in (("top", "Oberteile"), ("bottom", "Hosen"), ("shoes", "Schuhe"))]
    earned_now = unlocks.earned(me) if me else set()
    accessories = outfit_rows(shop_catalogue.ACCESSORIES)
    animals = outfit_rows(shop_catalogue.ANIMALS)
    earned = [{**e, "unlocked": f"{e['slot']}:{e['key']}" in earned_now,
               "worn": has_avatar and config[e["slot"]] == e["key"],
               "figure": avatar_service.render({**config, e["slot"]: e["key"]}, full=True)}
              for e in shop_catalogue.EARNED_ITEMS]
    return render(request, "kicker/shop.html", {
        "me": me, "balance": coins.balance(me) if me else 0, "worn": worn, "outfit": outfit,
        "accessories": accessories, "earned": earned, "animals": animals,
        "frames": rows(shop_catalogue.FRAMES), "backgrounds": rows(shop_catalogue.BACKGROUNDS),
        "name_colors": shop_catalogue.NAME_COLORS, "name_color_price": shop_catalogue.NAME_COLOR_PRICE,
        "name_color_unlocked": shop_catalogue.UNLOCK_NAME_COLOR in owned,
        "motto_unlocked": shop_catalogue.UNLOCK_MOTTO in owned, "motto_price": shop_catalogue.MOTTO_PRICE,
        "motto_change_price": shop_catalogue.MOTTO_CHANGE_PRICE, "motto_max": shop_catalogue.MOTTO_MAX_LENGTH,
    })


@kicker_required
def wagers_view(request):
    from .models import Bet, Bounty, Challenge

    me = current_player(request)
    wagers.settle()
    challenge_form = ChallengeForm(me=me, prefix="c")
    bounty_form = BountyForm(me=me, prefix="b", initial={"target": request.GET.get("auf")})
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "challenge":
                challenge_form = ChallengeForm(request.POST, me=me, prefix="c")
                if challenge_form.is_valid():
                    d = challenge_form.cleaned_data
                    wagers.create_challenge(me, d["partner"], d["opponent_1"], d["opponent_2"], d["stake"])
                    messages.success(request, "Herausforderung verschickt. Sobald alle zugesagt haben, gilt sie.")
                    return redirect("kicker:wagers")
            elif action == "bounty":
                bounty_form = BountyForm(request.POST, me=me, prefix="b")
                if bounty_form.is_valid():
                    d = bounty_form.cleaned_data
                    wagers.place_bounty(me, d["target"], d["amount"])
                    messages.success(request, f"Kopfgeld auf {d['target'].display_name} ausgesetzt.")
                    return redirect("kicker:wagers")
            elif action in ("accept", "decline"):
                challenge = get_object_or_404(Challenge, pk=request.POST.get("challenge"))
                if action == "accept":
                    c = wagers.accept_challenge(challenge, me)
                    messages.success(request, "Angenommen! Jetzt gilt es." if c.status == Challenge.ACTIVE
                                     else "Angenommen. Es fehlen noch Zusagen.")
                else:
                    wagers.decline_challenge(challenge, me)
                    messages.info(request, "Herausforderung beendet, die Einsätze sind zurückgebucht.")
                return redirect("kicker:wagers")
        except RuleError as exc:
            messages.error(request, str(exc))

    related = ("created_by", "partner", "opponent_1", "opponent_2", "match")
    challenges = list(Challenge.objects.select_related(*related)[:30])
    for c in challenges:
        c.mine = me is not None and me.pk in c.player_ids
        c.can_accept = c.status == Challenge.OPEN and c.mine and me.pk not in c.accepted
        c.can_decline = c.status == Challenge.OPEN and c.mine
        c.start = wagers.start_query(c) if c.status == Challenge.ACTIVE else ""
        c.accepted_names = [p.full_label for p in c.players if p.pk in c.accepted]
    bounties = list(Bounty.objects.select_related("target", "placed_by", "match")[:30])
    winners = Player.objects.in_bulk({pid for b in bounties for pid in b.winners})
    for b in bounties:
        b.winner_names = [winners[pid].full_label for pid in b.winners if pid in winners]
    return render(request, "kicker/wagers.html", {
        "me": me, "balance": coins.balance(me) if me else 0,
        "challenge_form": challenge_form, "bounty_form": bounty_form,
        "open_challenges": [c for c in challenges if c.is_open],
        "closed_challenges": [c for c in challenges if not c.is_open][:10],
        "open_bounties": [b for b in bounties if b.status == Bounty.OPEN],
        "closed_bounties": [b for b in bounties if b.status != Bounty.OPEN][:10],
        "my_bets": Bet.objects.filter(player=me)[:15] if me else [],
        "challenge_days": wagers.CHALLENGE_DAYS, "bounty_days": wagers.BOUNTY_DAYS,
        "live_matches": Match.objects.filter(status=Match.LIVE).select_related(*_MATCH_RELATED),
    })


@kicker_required
def bet_view(request, pk):
    from .constants import BLUE, RED
    from .models import Bet

    match = get_object_or_404(Match.objects.select_related(*_MATCH_RELATED), pk=pk)
    me = current_player(request)
    if request.method == "POST":
        try:
            stake = int(request.POST.get("stake") or 0)
            wagers.place_bet(me, match, request.POST.get("team", ""), stake)
            messages.success(request, "Tipp abgegeben. Viel Glück!")
        except ValueError:
            messages.error(request, "Bitte einen Einsatz angeben.")
        except RuleError as exc:
            messages.error(request, str(exc))
        return redirect("kicker:bet", pk)
    closed = wagers.bet_closed_reason(match, me)
    teams = []
    if match.status == Match.LIVE and not match.has_head_start:
        p_blue, p_red = wagers.bet_odds(match)
        example = 10
        for team, chance, players in ((BLUE, p_blue, match.blue_players), (RED, p_red, match.red_players)):
            teams.append({"key": team, "label": TEAM_LABELS[team], "players": players, "percent": round(100 * chance),
                          "factor": f"{wagers.payout_for(100, chance) / 100:.2f}".replace(".", ","),
                          "example": wagers.payout_for(example, chance)})
    return render(request, "kicker/bet.html", {
        "match": match, "me": me, "closed": closed, "teams": teams, "balance": coins.balance(me) if me else 0,
        "bets": Bet.objects.filter(match=match).select_related("player"), "my_bet": Bet.objects.filter(match=match, player=me).first() if me else None,
        "min_stake": wagers.BET_STAKES[0], "max_stake": wagers.BET_STAKES[1],
    })


@kicker_required
def badges(request):
    gallery = stats.badge_gallery(current_player(request))
    return render(request, "kicker/badges.html", gallery)


@kicker_required
@org_wide  # guest players (no account) take part in no competition but can be claimed
def claim_player(request):
    me = current_player(request)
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


@kicker_required
@org_wide  # guest players (no account) take part in no competition but can be claimed
def edit_profile(request):
    me = current_player(request)
    if not me:
        return redirect("kicker:claim")
    form = ProfileForm(request.POST or None, instance=me)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profil gespeichert.")
        return redirect("kicker:player", me.pk)
    return render(request, "kicker/profile_edit.html", {"form": form, "player": me})


@kicker_required
def edit_avatar(request):
    me = current_player(request)
    if not me:
        return redirect("kicker:claim")
    if request.method == "POST" and "remove" in request.POST:
        me.avatar = {}
        me.save(update_fields=["avatar"])
        if me.user_id:
            shared_avatars.clear_look(me.user, AVATAR_CONTEXT)
        messages.success(request, "Avatar entfernt – es werden wieder deine Initialen angezeigt.")
        return redirect("kicker:player", me.pk)
    buying = request.method == "POST" and request.POST.get("buy")
    if buying:  # buy an outfit piece from the editor, then keep the rest of the selection
        slot, _, key = request.POST["buy"].partition(":")
        try:
            if slot not in shop_catalogue.OUTFIT_SLOTS:
                raise RuleError("Diesen Artikel gibt es nicht.")
            wallet.buy(me, slot, key)
            messages.success(request, f"Gekauft: {shop_catalogue.item(slot, key).name}.")
        except RuleError as exc:
            messages.error(request, str(exc))
    form = AvatarForm(request.POST or None, initial_avatar=me.avatar_config, owned=unlocks.unlocked(me))
    if request.method == "POST" and form.is_valid():
        me.avatar = form.config()
        me.save(update_fields=["avatar"])
        if me.user_id:  # the look is shared with the other noxt! apps unless the player opts out
            shared_avatars.save_look(me.user, me.avatar, AVATAR_CONTEXT, shared=bool(request.POST.get("share_look")))
        if buying:
            return redirect("kicker:avatar_edit")
        messages.success(request, "Avatar gespeichert.")
        return redirect("kicker:player", me.pk)
    config = form.config() if form.is_bound and form.is_valid() else (
        avatar_service.clean(form.data.dict() | {k: form.data.getlist(k) for k in avatar_service.MULTI})
        if form.is_bound else (me.avatar_config or avatar_service.DEFAULT))
    return render(request, "kicker/avatar_edit.html", {
        "form": form, "player": me, "preview": avatar_service.render(config),
        "figure": avatar_service.render(config, full=True), "balance": coins.balance(me),
        "shares_look": (shared_avatars.shares_look(me.user, AVATAR_CONTEXT) if me.user_id else True)
        if not form.is_bound else bool(request.POST.get("share_look")),
    })


@kicker_required
def avatar_preview(request):
    """SVG for the editor's live preview (``view=full``: the whole figure);
    unknown values fall back to defaults."""
    config = request.GET.dict()
    for key in avatar_service.MULTI:
        config[key] = request.GET.getlist(key)
    svg = avatar_service.render(config, full=request.GET.get("view") == "full")
    return HttpResponse(svg, content_type="image/svg+xml")


class KickerLoginView(auth_views.LoginView):
    """Login in the Kickerliga's own layout, with the website's user accounts."""

    template_name = "kicker/login.html"
    redirect_authenticated_user = True
    next_page = reverse_lazy("kicker:dashboard")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["google_login_url"] = google_login_url(self.request, self.get_redirect_url() or str(self.next_page))
        return context


def google_login_url(request, next_url):
    """Where "Mit Google anmelden" posts to, or "" if the site has no Google sign-in.

    The buzzinga website signs in with Google through django-allauth; the Kickerliga only offers
    the button when allauth and a Google app are set up, so it runs without allauth as well.
    """
    from django.apps import apps
    from django.urls import NoReverseMatch, reverse
    from urllib.parse import urlencode

    if not apps.is_installed("allauth.socialaccount.providers.google"):
        return ""
    from allauth.socialaccount.adapter import get_adapter

    if not any(p.id == "google" for p in get_adapter().list_providers(request)):
        return ""
    try:
        url = reverse("google_login")
    except NoReverseMatch:
        return ""
    return f"{url}?{urlencode({'process': 'login', 'next': next_url})}"


class KickerLogoutView(auth_views.LogoutView):
    next_page = reverse_lazy("kicker:login")


def _log(request, action, what):
    """Admin actions go to the organisation's log (``what`` follows the person's name)."""
    from organizations.audit import log, name

    competition = getattr(request, "kicker_competition", None)
    where = f" ({competition})" if competition else ""
    log(request.kicker_org, request.user, action, f"{name(request.user)} {what}{where}")


def _admin_only(request):
    """Seasons: the organisation's admins and the leads of the competition."""
    if not (request.kicker_admin or request.kicker_lead):
        raise Http404


@kicker_required
def season_admin(request):
    _admin_only(request)
    return render(request, "kicker/season_admin.html", {"seasons": Season.objects.all()})


@kicker_required
def season_edit(request, pk=None):
    from .forms import SeasonForm

    _admin_only(request)
    season = get_object_or_404(Season, pk=pk) if pk else None
    if request.method == "POST" and request.POST.get("delete") and season is not None:
        season.delete()
        _log(request, "season.deleted", f"hat die Kicker-Saison „{season.name}“ gelöscht")
        messages.success(request, f"Saison „{season.name}“ gelöscht.")
        return redirect("kicker:season_admin")
    form = SeasonForm(request.POST or None, instance=season)
    if request.method == "POST" and form.is_valid():
        season = form.save()
        _log(request, "season.saved", f"hat die Kicker-Saison „{season.name}“ gespeichert")
        messages.success(request, f"Saison „{season.name}“ gespeichert.")
        return redirect("kicker:season_admin")
    return render(request, "kicker/season_form.html", {"form": form, "season": season})


# ------------------------------------------------------------------------------------ tournaments
@kicker_required
def tournament(request):
    """The tournament of the competition looked at (competitions of kind "Turnier")."""
    from organizations.models import Competition

    from .forms import TournamentSettingsForm, TournamentTeamForm
    from .services import tournaments as svc

    competition = request.kicker_competition
    if competition is None or competition.kind != Competition.TOURNAMENT:
        raise Http404
    t = svc.tournament_for(competition)
    can_manage = request.kicker_lead and not competition.archived
    team_form = TournamentTeamForm(request.POST if request.POST.get("action") == "team" else None)
    settings_form = TournamentSettingsForm(request.POST if request.POST.get("action") == "settings" else None,
                                           instance=t)
    if request.method == "POST":
        if not can_manage:
            raise Http404
        action = request.POST.get("action")
        try:
            if action == "team" and team_form.is_valid():
                d = team_form.cleaned_data
                team = svc.add_team(t, d["name"], d["player_1"], d["player_2"])
                messages.success(request, f"Team „{team.name}“ angemeldet.")
                return redirect("kicker:tournament")
            if action == "remove":
                svc.remove_team(t, get_object_or_404(t.teams, pk=request.POST.get("team") or 0))
                return redirect("kicker:tournament")
            if action == "settings" and settings_form.is_valid():
                if t.status != t.SETUP:
                    raise svc.TournamentError("Das Turnier ist schon ausgelost.")
                settings_form.save()
                return redirect("kicker:tournament")
            if action == "draw":
                svc.draw(t)
                _log(request, "tournament.drawn", f"hat das Turnier „{competition}“ ausgelost ({t.teams.count()} Teams)")
                messages.success(request, "Ausgelost. Viel Erfolg!")
                return redirect("kicker:tournament")
        except svc.TournamentError as exc:
            messages.error(request, str(exc))
            return redirect("kicker:tournament")
    else:
        svc.sync(t)
    groups = sorted(set(t.teams.exclude(group=None).values_list("group", flat=True)))
    return render(request, "kicker/tournament.html", {
        "t": t, "teams": list(t.teams.select_related("player_1", "player_2")), "can_manage": can_manage,
        "team_form": team_form, "settings_form": settings_form,
        "groups": [{"number": g, "letter": chr(64 + g), "table": svc.standings(t, g),
                    "fixtures": t.fixtures.filter(stage="group", group=g).select_related("team_a", "team_b", "match",
                                                                                          "winner")}
                   for g in groups],
        "rounds": svc.bracket(t),
    })


# ------------------------------------------------------------------------------------ settings
@kicker_required
def competition_settings(request):
    """Settings of the competition looked at: games per match day, shot types (leads and admins)."""
    from .forms import CompetitionSettingsForm
    from .models import CompetitionSettings

    competition = request.kicker_competition
    if competition is None or not request.kicker_lead:
        raise Http404
    current, _ = CompetitionSettings.objects.get_or_create(competition=competition)
    before = (current.games_per_day, current.track_shots)
    form = CompetitionSettingsForm(request.POST or None, instance=current)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        if (saved.games_per_day, saved.track_shots) != before:
            _log(request, "settings.changed",
                 f"hat die Einstellungen geändert: {saved.games_per_day} Spiele pro Spieltag, "
                 f"Schussarten {'an' if saved.track_shots else 'aus'}")
        messages.success(request, "Einstellungen gespeichert.")
        return redirect("kicker:competition_settings")
    return render(request, "kicker/competition_settings.html", {"form": form, "competition": competition})
