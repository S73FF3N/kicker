"""Spieltagskalender: match days, availability and the daily match plan.

* Monday to Friday are match days, Saturday and Sunday are not. Staff can switch
  single days (:class:`MatchDay` stores only the deviations).
* Players say on which match days they are ready to play (:class:`Availability`).
* Every day at 10 o'clock :func:`run` plans the competition's "games per match day" (default
  ``GAMES_PER_DAY``) matches for each of
  the next ``HORIZON`` match days, only with the players who are ready on that
  day. Provisional matches computed earlier are overwritten. Today's matches
  are only planned if today has none yet, so confirmations are never lost.
* All matches are provisional. On the match day the four players confirm; once
  all four did, the match is confirmed. If one declines, the match is removed
  (kept as "abgesagt") and the slot can be filled individually.

How the plan is chosen (:func:`plan`):

1. **Who plays:** players with fewer counted matches in the season of the match
   day come first. Matches planned in the same run count as load too, so the
   games spread over the days. Nobody plays twice on a day while enough others
   are ready.
2. **With whom:** among those, the line-up with the best mix of fairness (win
   chances close to 50:50) and value for the leaderboard: uncertain ratings,
   new or rare partnerships and opponents, and players who should prove their
   rank without their usual partner (Rückenwind, see :mod:`matchmaker`).
"""

from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from itertools import combinations

from django.db import IntegrityError, transaction
from django.utils import timezone

from ..constants import BLUE, RED
from .lineup import RuleError
from .matchmaker import Lineup, _proof_value, _start_positions, load_context, splits
from .rating import MU, SIGMA
from .teams import REPEAT_PENALTY, win_probability
from ..tenancy import is_kicker_admin, per_competition, sum_results
from . import settings

GAMES_PER_DAY = 2
HORIZON = 5  # match days planned ahead (after today)
RUN_HOUR = 10  # local time of the daily planning
CALENDAR_DAYS = 21  # days shown in the calendar

# Load of a player = counted matches in the season of the match day + LOAD_PLANNED per match planned in this run.
LOAD_PLANNED = 2.0
# Nobody plays twice on a day while enough others are ready: each player more than necessary
# who already plays that day costs this much (far more than any imbalance).
SAME_DAY_COST = 1.0
# Each load unit above the lightest possible group costs as much as this much imbalance |P - 0.5|.
LOAD_WEIGHT = 0.06
# Only the POOL_SIZE players with the lowest load are considered for a match.
POOL_SIZE = 10
# Line-ups with a favourite above 50 % + MAX_IMBALANCE are only chosen without alternative.
MAX_IMBALANCE = 0.25
# Leaderboard value ("Belastbarkeit")
NEW_PAIR_BONUS = 0.03
PAIR_FAMILIARITY = 0.015  # per earlier match of a partnership (up to 5)
OPPONENT_FAMILIARITY = 0.004  # per earlier match of two players against each other (up to 6)
UNCERTAINTY_BONUS = 0.06  # times the mean sigma / default sigma of the four
PROOF_BONUS = 0.1  # times the Rückenwind test value of the line-up
UNCERTAIN_SIGMA = 0.85 * SIGMA


# --------------------------------------------------------------------- calendar
def default_is_match_day(day):
    return day.weekday() < 5


def overrides(start, end):
    """date -> MatchDay for the days between start and end (inclusive)."""
    from ..models import MatchDay

    return {md.date: md for md in MatchDay.objects.filter(date__gte=start, date__lte=end)}


def is_match_day(day, ov=None):
    ov = overrides(day, day) if ov is None else ov
    return ov[day].is_match_day if day in ov else default_is_match_day(day)


def next_match_days(start, count):
    """The next ``count`` match days from ``start`` (inclusive)."""
    ov = overrides(start, start + timedelta(days=count * 7 + 60))
    days, day = [], start
    while len(days) < count and day < start + timedelta(days=count * 7 + 60):
        if is_match_day(day, ov):
            days.append(day)
        day += timedelta(days=1)
    return days


def set_match_day(day, value, note=""):
    """Staff: make ``day`` a match day or not. Cancelling a day removes its planned matches."""
    from ..models import MatchDay, ScheduledMatch

    note = note.strip()[:80]
    if value == default_is_match_day(day) and not note:
        MatchDay.objects.filter(date=day).delete()
    else:
        MatchDay.objects.update_or_create(date=day, defaults={"is_match_day": value, "note": note})
    if not value:
        remove(ScheduledMatch.objects.filter(date=day), "Erstattung: Spieltag abgesagt")


def remove(matches, reason):
    """Delete scheduled matches; their running challenges are refunded."""
    from . import wagers

    for sm in matches.select_related("challenge"):
        if running_challenge(sm):
            wagers.cancel_challenge(sm.challenge, reason)
        sm.delete()


def calendar(start, days=CALENDAR_DAYS, me=None):
    """One row per day for the calendar page."""
    from ..models import Availability, ScheduledMatch

    end = start + timedelta(days=days - 1)
    ov = overrides(start, end)
    available = defaultdict(list)
    for a in Availability.objects.filter(date__gte=start, date__lte=end, player__active=True).select_related("player"):
        available[a.date].append(a.player)
    matches = defaultdict(list)
    for sm in ScheduledMatch.objects.filter(date__gte=start, date__lte=end).select_related(*_RELATED):
        matches[sm.date].append(sm)
    today = timezone.localdate()
    rows = []
    for i in range(days):
        day = start + timedelta(days=i)
        players = sorted(available[day], key=lambda p: p.display_name.lower())
        rows.append({
            "date": day,
            "is_today": day == today,
            "is_match_day": is_match_day(day, ov),
            "is_default": day not in ov,
            "note": ov[day].note if day in ov else "",
            "available": players,
            "mine": me is not None and any(p.pk == me.pk for p in players),
            "matches": [_decorate(sm, me, today, {p.pk for p in players}) for sm in matches[day]],
            "week_start": day.weekday() == 0,
        })
    return rows


_RELATED = ("blue_defender", "blue_attacker", "red_defender", "red_attacker", "declined_by", "challenge",
            "challenge__created_by")


def _decorate(sm, me, today, available_ids):
    """Template helpers: who confirmed, what the viewer may do."""
    sm.slots = [
        {"player": p, "team": BLUE if i < 2 else RED, "confirmed": p.pk in sm.confirmed,
         "gone": p.pk not in available_ids and sm.kind == sm.AUTO and sm.status == sm.PROVISIONAL}
        for i, p in enumerate(sm.players)
    ]
    sm.is_today = sm.date == today
    sm.my_turn = (me is not None and sm.is_today and sm.status != sm.DECLINED and me.pk in sm.lineup
                  and me.pk not in sm.confirmed)
    sm.is_mine = me is not None and me.pk in sm.lineup
    c = sm.challenge if sm.challenge_id else None
    sm.duel = c
    sm.duel_waiting = bool(c and open_challenge(sm) and me is not None and sm.is_mine and me.pk not in c.accepted)
    sm.duel_possible = sm.is_today and sm.status != sm.DECLINED and can_challenge(sm)
    return sm


def set_available(player, day, available):
    """Sign up for (or off from) a match day. Signing off on the day itself declines the own matches."""
    from ..models import Availability, ScheduledMatch

    if player is None:
        raise RuleError("Verknüpfe zuerst dein Konto mit einem Spieler.")
    today = timezone.localdate()
    if day < today:
        raise RuleError("Der Tag ist schon vorbei.")
    if available:
        if not is_match_day(day):
            raise RuleError("An diesem Tag ist kein Spieltag.")
        Availability.objects.get_or_create(player=player, date=day)
        return
    Availability.objects.filter(player=player, date=day).delete()
    if day == today:
        for sm in ScheduledMatch.objects.filter(date=day).exclude(status=ScheduledMatch.DECLINED):
            if player.pk in sm.lineup:
                _decline(sm, player, "hat sich für heute abgemeldet")


# --------------------------------------------------------------------- confirmation
def can_answer_for(user, player):
    """A player answers for themself; staff for anyone (e.g. players without a login)."""
    return user.is_authenticated and (is_kicker_admin(user, player.organization_id) or player.user_id == user.pk)


def _locked(sm_id, player, user):
    from ..models import ScheduledMatch

    sm = ScheduledMatch.objects.select_for_update().select_related("challenge").get(pk=sm_id)
    if player is None or player.pk not in sm.lineup:
        raise RuleError("Du spielst in diesem Spiel nicht mit.")
    if not can_answer_for(user, player):
        raise RuleError("Du kannst nur für dich selbst antworten.")
    if sm.date != timezone.localdate():
        raise RuleError("Bestätigen und absagen geht erst am Spieltag selbst.")
    if sm.status == ScheduledMatch.DECLINED:
        raise RuleError("Dieses Spiel wurde schon abgesagt.")
    return sm


def open_challenge(sm):
    """The linked challenge while it still waits for answers, else None."""
    from ..models import Challenge

    return sm.challenge if sm.challenge_id and sm.challenge.status == Challenge.OPEN else None


def running_challenge(sm):
    """The linked challenge while it is open or accepted, else None."""
    from ..models import Challenge

    return sm.challenge if sm.challenge_id and sm.challenge.status in (Challenge.OPEN, Challenge.ACTIVE) else None


def can_challenge(sm):
    """A stake needs all four players with an account and no running challenge."""
    return running_challenge(sm) is None and all(p.user_id for p in sm.players)


def _teams_of(sm, player):
    ids = list(sm.players)
    team, other = (ids[:2], ids[2:]) if player.pk in sm.lineup[:2] else (ids[2:], ids[:2])
    partner = team[1] if team[0].pk == player.pk else team[0]
    return partner, other


def _answer_challenge(sm, player, take):
    """``take``: accept (pay the stake) or decline (everybody gets the stake back)."""
    from . import wagers

    c = open_challenge(sm)
    if c is None or player.pk in c.accepted:
        return
    if take:
        wagers.accept_challenge(c, player)
    else:
        wagers.decline_challenge(c, player)
    sm.challenge.refresh_from_db()


def respond(sm_id, player, user, accept, reason="", stake=None, take_challenge=False):
    """Confirm or decline a scheduled match. Only on the match day itself.

    Confirming players may set a stake (``stake``): that challenges the other
    team (:mod:`wagers`). If a challenge is waiting, a player who confirms takes
    it with ``take_challenge`` or declines it (stakes are refunded). Only the
    player themself answers a challenge, not staff on their behalf."""
    from ..models import ScheduledMatch
    from . import wagers

    with transaction.atomic():
        sm = _locked(sm_id, player, user)
        if not accept:
            _decline(sm, player, reason)
            return sm
        self_answer = player.user_id == user.pk
        if self_answer and stake:
            if not can_challenge(sm):
                raise RuleError("Für dieses Spiel ist kein Einsatz möglich.")
            partner, (opp_1, opp_2) = _teams_of(sm, player)
            sm.challenge = wagers.create_challenge(player, partner, opp_1, opp_2, stake)
            sm.save(update_fields=["challenge"])
        elif self_answer:
            _answer_challenge(sm, player, take_challenge)
        if player.pk not in sm.confirmed:
            sm.confirmed = sm.confirmed + [player.pk]
        if set(sm.confirmed) >= set(sm.lineup):
            sm.status, sm.decided_at = ScheduledMatch.CONFIRMED, timezone.now()
        sm.save(update_fields=["confirmed", "status", "decided_at"])
        return sm


def answer_challenge(sm_id, player, user, take):
    """A player who confirmed before the stake was set answers the challenge later."""
    with transaction.atomic():
        sm = _locked(sm_id, player, user)
        if player.user_id != user.pk:
            raise RuleError("Eine Herausforderung beantwortest nur du selbst.")
        if open_challenge(sm) is None:
            raise RuleError("Hier wartet keine Herausforderung.")
        _answer_challenge(sm, player, take)
        return sm


def _decline(sm, player, reason=""):
    from . import wagers

    if running_challenge(sm):
        wagers.cancel_challenge(sm.challenge, f"Erstattung: {player.display_name} hat das Spiel abgesagt")
        sm.challenge.refresh_from_db()
    sm.status = sm.DECLINED
    sm.declined_by = player
    sm.decline_reason = reason.strip()[:200]
    sm.decided_at = timezone.now()
    sm.save(update_fields=["status", "declined_by", "decline_reason", "decided_at"])


def schedule_individual(day, lineup, user, me=None):
    """Set up a match by hand (e.g. after a cancellation). ``lineup``: blue defender, blue attacker,
    red defender, red attacker. Provisional like every other match."""
    from ..models import ScheduledMatch
    from .stats import current_ratings

    if day < timezone.localdate():
        raise RuleError("Der Tag ist schon vorbei.")
    if not is_match_day(day):
        raise RuleError("An diesem Tag ist kein Spieltag.")
    if len({p.pk for p in lineup}) != 4:
        raise RuleError("Jeder Spieler darf nur einmal ausgewählt werden.")
    snaps = current_ratings()
    skill = {pid: (s.mu, s.sigma) for pid, s in snaps.items()}
    ids = [p.pk for p in lineup]
    p_blue = win_probability([skill.get(x, (MU, SIGMA)) for x in ids[:2]], [skill.get(x, (MU, SIGMA)) for x in ids[2:]])
    confirmed = [me.pk] if me is not None and me.pk in ids and day == timezone.localdate() else []
    return ScheduledMatch.objects.create(
        date=day, slot=_free_slot(day), kind=ScheduledMatch.INDIVIDUAL, created_by=user, p_blue=p_blue,
        blue_defender=lineup[0], blue_attacker=lineup[1], red_defender=lineup[2], red_attacker=lineup[3],
        confirmed=confirmed, reasons=["individuell angesetzt"],
    )


def can_delete(sm, user):
    return user.is_authenticated and (is_kicker_admin(user, sm.organization_id) or (sm.kind == sm.INDIVIDUAL and sm.created_by_id == user.pk))


def _free_slot(day, taken=None):
    from ..models import ScheduledMatch

    taken = set(ScheduledMatch.objects.filter(date=day).values_list("slot", flat=True)) if taken is None else taken
    slot = 1
    while slot in taken:
        slot += 1
    return slot


# --------------------------------------------------------------------- the daily job
def is_due(now=None):
    from ..models import ScheduleRun

    now = timezone.localtime(now or timezone.now())
    return now.hour >= RUN_HOUR and not ScheduleRun.objects.filter(date=now.date()).exists()


@per_competition(sum_results)
def run_if_due(now=None):
    """Run the daily planning if it is past 10 o'clock and it has not run today.

    Called by the ``kicker_schedule`` command (scheduled task) and, as a fallback,
    when the calendar or the start page is opened."""
    if not is_due(now):
        return None
    return run(now)


@per_competition(sum_results)
def run(now=None, force=False):
    """Plan the next match days. Returns the number of planned matches, or None if it already ran today."""
    from ..models import ScheduleRun

    now = now or timezone.now()
    today = timezone.localdate(now)
    try:
        with transaction.atomic():
            if force:
                record, _ = ScheduleRun.objects.get_or_create(date=today, defaults={"ran_at": now})
            else:
                record, created = ScheduleRun.objects.get_or_create(date=today, defaults={"ran_at": now})
                if not created:
                    return None
            planned = _plan_and_store(today)
            record.ran_at, record.planned = now, planned
            record.save(update_fields=["ran_at", "planned"])
    except IntegrityError:  # two requests at the same moment
        return None
    return planned


def _plan_and_store(today):
    from ..models import Availability, ScheduledMatch

    # Provisional matches computed earlier for the coming days are overwritten.
    ScheduledMatch.objects.filter(date__gt=today, kind=ScheduledMatch.AUTO, status=ScheduledMatch.PROVISIONAL).delete()

    days = next_match_days(today + timedelta(days=1), HORIZON)
    existing = defaultdict(list)
    for sm in ScheduledMatch.objects.filter(date__gte=today, date__lte=days[-1] if days else today):
        existing[sm.date].append(sm)
    todo = []
    if is_match_day(today) and not existing[today]:
        todo.append(today)  # today only if nothing is planned yet: confirmations must not get lost
    todo += days

    available = defaultdict(list)
    for pid, day in Availability.objects.filter(date__in=todo, player__active=True).values_list("player_id", "date"):
        available[day].append(pid)

    # Matches that stay (today's, individual ones) count as planned load.
    kept = {day: [sm.lineup for sm in sms if sm.status != sm.DECLINED] for day, sms in existing.items()}
    per_day = settings.games_per_day()  # of the competition in scope
    need = {day: max(0, per_day - len(kept.get(day, ()))) for day in todo}
    if not any(need[d] and len(available[d]) >= 4 for d in todo):
        return 0

    ctx = load_context(season=None)
    history = _history()
    loads = {day: season_load(day, history) for day in todo}
    result = plan(ctx, [(d, need[d]) for d in todo], available, loads, kept, history["opponents"])

    count = 0
    for day, lineups in result.items():
        taken = {sm.slot for sm in existing[day]}
        for lu in lineups:
            slot = _free_slot(day, taken)
            taken.add(slot)
            ScheduledMatch.objects.create(
                date=day, slot=slot, kind=ScheduledMatch.AUTO, p_blue=lu.p_blue, reasons=lu.reasons,
                blue_defender_id=lu.blue[0], blue_attacker_id=lu.blue[1],
                red_defender_id=lu.red[0], red_attacker_id=lu.red[1],
            )
            count += 1
    return count


def _history():
    """Counted matches as (end time, player ids) plus how often players met as opponents."""
    from ..models import Match

    matches, opponents = [], Counter()
    for ended_at, *ids in Match.objects.counted().values_list(
            "ended_at", "blue_defender_id", "blue_attacker_id", "red_defender_id", "red_attacker_id"):
        matches.append((ended_at, ids))
        for a in ids[:2]:
            for b in ids[2:]:
                opponents[frozenset((a, b))] += 1
    return {"matches": matches, "opponents": opponents}


def season_load(day, history):
    """Counted matches per player in the season of ``day`` (all matches if there is no season)."""
    from ..models import Season

    season = Season.objects.filter(start_date__lte=day, end_date__gte=day).first()
    load = Counter()
    for ended_at, ids in history["matches"]:
        if season is None or season.starts_at <= ended_at < season.ends_before:
            for pid in ids:
                load[pid] += 1
    return load


# --------------------------------------------------------------------- planning
def evaluate(ctx, blue, red, planned_pairs, planned_opponents, opponents):
    """Fairness and leaderboard value of a line-up (lower score is better)."""
    p = win_probability([ctx.skill(x) for x in blue], [ctx.skill(x) for x in red])
    lu = Lineup(blue=tuple(blue), red=tuple(red), p_blue=p)
    teams = (frozenset(blue), frozenset(red))
    score = lu.imbalance
    if lu.imbalance > MAX_IMBALANCE:
        score += 1
    score += REPEAT_PENALTY * sum(planned_pairs[t] for t in teams)
    score += PAIR_FAMILIARITY * sum(min(ctx.pairs[t], 5) for t in teams)
    new_pairs = [t for t in teams if ctx.pairs[t] == 0 and not planned_pairs[t]]
    score -= NEW_PAIR_BONUS * len(new_pairs)
    duels = [frozenset((a, b)) for a in blue for b in red]
    score += OPPONENT_FAMILIARITY * sum(min(opponents[d] + planned_opponents[d], 6) for d in duels)
    sigmas = [ctx.skill(x)[1] for x in lu.ids]
    score -= UNCERTAINTY_BONUS * sum(sigmas) / (4 * SIGMA)
    proof_notes = []
    for team in (blue, red):
        value, notes = _proof_value(ctx, team)
        score -= PROOF_BONUS * value
        proof_notes += notes
    lu.score = score

    lu.reasons.append(f"ausgeglichen ({lu.blue_percent} : {lu.red_percent})" if lu.imbalance <= 0.05
                      else f"Siegchance {lu.blue_percent} : {lu.red_percent}")
    for t in new_pairs:
        a, b = sorted(t, key=ctx.name)
        lu.reasons.append(f"neue Paarung: {ctx.name(a)} + {ctx.name(b)}")
    unsure = [ctx.name(x) for x in lu.ids if ctx.skill(x)[1] >= UNCERTAIN_SIGMA]
    if unsure:
        lu.reasons.append("Rating noch unsicher: " + ", ".join(sorted(unsure)))
    lu.reasons += proof_notes
    return lu


def plan(ctx, days, available, loads, kept=None, opponents=None):
    """Choose the matches. ``days``: [(date, number of matches)] in order;
    ``available``: date -> player ids; ``loads``: date -> Counter of season matches;
    ``kept``: date -> line-ups (4 ids) that stay (they count as planned).
    Returns date -> [Lineup]."""
    kept = kept or {}
    opponents = opponents or Counter()
    planned, planned_pairs, planned_opponents = Counter(), Counter(), Counter()

    def book(ids):
        for pid in ids:
            planned[pid] += 1
        for t in (ids[:2], ids[2:]):
            planned_pairs[frozenset(t)] += 1
        for a in ids[:2]:
            for b in ids[2:]:
                planned_opponents[frozenset((a, b))] += 1

    for lineups in kept.values():
        for ids in lineups:
            book(list(ids))

    result = {}
    for day, need in days:
        pool_all = sorted(set(available.get(day, ())))
        same_day = Counter(pid for ids in kept.get(day, ()) for pid in ids)
        season = loads.get(day, Counter())
        result[day] = []
        for _ in range(need):
            if len(pool_all) < 4:
                break
            load = {p: season[p] + LOAD_PLANNED * planned[p] for p in pool_all}
            pool = sorted(pool_all, key=lambda p: (same_day[p] > 0, load[p], p))[:POOL_SIZE]
            lightest = sum(sorted(load[p] for p in pool)[:4])
            fresh = sum(1 for p in pool_all if not same_day[p])
            again_needed = max(0, 4 - fresh)  # players who must play a second time today
            best = None
            for group in combinations(pool, 4):
                extra = sum(load[p] for p in group) - lightest
                again = sum(1 for p in group if same_day[p]) - again_needed
                for blue, red in splits(group):
                    lu = evaluate(ctx, blue, red, planned_pairs, planned_opponents, opponents)
                    lu.score += LOAD_WEIGHT * extra + SAME_DAY_COST * again
                    if best is None or (lu.score, lu.imbalance) < (best.score, best.imbalance):
                        best = lu
            blue, _ = _start_positions(ctx, best.blue)
            red, _ = _start_positions(ctx, best.red)
            best.blue, best.red = tuple(blue), tuple(red)
            few = _few_matches(ctx, best.ids, pool_all, season)
            if few:
                best.reasons.insert(0, few)
            result[day].append(best)
            book(list(best.ids))
            for pid in best.ids:
                same_day[pid] += 1
    return result


def _few_matches(ctx, ids, pool, season):
    """Reason text for players with clearly fewer season matches than the others ready that day."""
    avg = sum(season[p] for p in pool) / len(pool)
    few = sorted((p for p in ids if season[p] <= 0.75 * avg - 1), key=lambda p: (season[p], ctx.name(p)))
    if not few:
        return ""
    return "wenige Saisonspiele: " + ", ".join(f"{ctx.name(p)} ({season[p]})" for p in few)


# --------------------------------------------------------------------- dashboard
def today_for(player):
    """For the start page: today's match day state of ``player``, or None if today is no match day."""
    from ..models import Availability, ScheduledMatch

    today = timezone.localdate()
    if not is_match_day(today):
        return None
    matches = list(ScheduledMatch.objects.filter(date=today).exclude(status=ScheduledMatch.DECLINED)
                   .select_related(*_RELATED))
    mine = [sm for sm in matches if player is not None and player.pk in sm.lineup]
    for sm in mine:
        _decorate(sm, player, today, set(sm.lineup))
    return {
        "date": today,
        "is_today": True,
        "matches": len(matches),
        "my_matches": mine,
        "mine": player is not None and Availability.objects.filter(player=player, date=today).exists(),
        "ready_count": Availability.objects.filter(date=today, player__active=True).count(),
    }


def next_run_at(now=None):
    """When the next planning runs (for the hint on the calendar page)."""
    now = timezone.localtime(now or timezone.now())
    day = now.date() if not is_due(now) and now.hour < RUN_HOUR else now.date() + timedelta(days=1)
    return timezone.make_aware(datetime.combine(day, time(RUN_HOUR)))
