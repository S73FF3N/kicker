"""XP, levels and badges, derived by replaying the whole match history.

Like ratings, progress is never edited directly: :func:`recompute_progress`
walks through all finished matches in chronological order and rebuilds
:class:`XPEntry` and :class:`PlayerBadge`. Corrections in the admin therefore
fix badges and XP automatically. Must run *after* the ratings are rebuilt,
because some badges depend on them.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from ..constants import BLUE, OTHER, OWN_GOAL, PROVISIONAL_MATCHES, RED, other_team
from ..gamification import (
    ALLROUNDER_KINDS,
    BADGES,
    BADGES_BY_KEY,
    ROD_KEYS,
    SKILL_KEYS,
    XP_FIRST_OF_DAY,
    XP_GOAL,
    XP_MATCH,
    XP_SHUTOUT,
    XP_WIN,
    level_for_xp,
)
from . import lineup, roles
from .forecast import UPSET_BELOW
from ..tenancy import per_org, sum_results

COMEBACK_DEFICIT = 5
NUMBER_ONE_MIN_FIELD = 4  # established players needed before "Thronfolger" can be earned
DAM_BREAK_RUN = 5  # goals in a row after conceding two in a row
GIANT_KILLER_GAP = 100
TIP_JACKPOT = 150  # payout for "Großer Wurf"
TIP_BAD_LUCK = 5  # tips lost in a row for "Wettpech"
CHALLENGE_ALL_IN = 100  # stake for "Alles auf eine Karte" (the highest one allowed)
MOST_WANTED = 100  # open bounty on one player at the same time


@dataclass
class PlayerProgress:
    matches: int = 0
    wins: int = 0
    streak: int = 0  # current winning streak
    close_wins: int = 0
    rating: int = 0
    rated_matches: int = 0
    xp: int = 0
    shot_goals: Counter = field(default_factory=Counter)
    rod_goals: Counter = field(default_factory=Counter)
    partners_won: set = field(default_factory=set)
    partners_played: set = field(default_factory=set)
    duo_wins: Counter = field(default_factory=Counter)
    games_per_day: Counter = field(default_factory=Counter)
    frontpin_per_day: Counter = field(default_factory=Counter)
    own_goals: int = 0
    cares: int = 0  # table care sessions
    care_streak: int = 0  # consecutive weeks with table care
    last_care_week: object = None  # Monday of the latest care week
    care_pending: bool = False  # next own match is the first after a table care
    last_loss_day: object = None
    bets: int = 0  # settled tips (won or lost)
    bets_won: int = 0
    bet_streak: int = 0  # tips won in a row
    bet_miss_streak: int = 0  # tips lost in a row
    challenges: int = 0  # decided challenges taken part in
    challenges_won: int = 0
    challenges_issued: int = 0  # own challenges that all four accepted
    bounties_placed: int = 0
    bounties_claimed: int = 0
    bounties_survived: int = 0  # matches not lost with a bounty on you
    bounty_survive_streak: int = 0  # ... in a row
    intercept_phases: int = 0  # attack phases without a goal of the opponent's defender
    badges: dict = field(default_factory=dict)  # key -> (match, datetime) of the first unlock
    badge_counts: Counter = field(default_factory=Counter)  # key -> times earned
    badge_last: dict = field(default_factory=dict)  # key -> datetime of the latest award

    # Counters referenced by Badge.counter
    def counter(self, name):
        if name == "partners_won":
            return len(self.partners_won)
        if name == "best_duo":
            return max(self.duo_wins.values(), default=0)
        if name == "shot_kinds":
            return sum(1 for k in SKILL_KEYS if self.shot_goals[k] > 0)
        if name == "goalie_goals":
            return self.rod_goals["goalie"]
        if name == "rods_used":
            return sum(1 for k in ROD_KEYS if self.rod_goals[k] > 0)
        return getattr(self, name)


@dataclass
class LiveFacts:
    """Facts about a live-recorded match, computed once per match."""

    goals_by: Counter = field(default_factory=Counter)  # player -> goals (no own goals)
    shots_by: dict = field(default_factory=lambda: defaultdict(Counter))
    rods_by: dict = field(default_factory=lambda: defaultdict(Counter))  # only goals with a rod
    positions_by: dict = field(default_factory=lambda: defaultdict(set))  # positions scored from
    own_goals_by: Counter = field(default_factory=Counter)
    max_deficit: dict = field(default_factory=lambda: {BLUE: 0, RED: 0})
    swapped_early: set = field(default_factory=set)
    winning_goal_by: int | None = None
    hattrick: set = field(default_factory=set)
    specialist: set = field(default_factory=set)
    dam_break: set = field(default_factory=set)  # teams: 5 goals in a row right after conceding 2 in a row
    phases: dict = field(default_factory=lambda: defaultdict(list))  # player -> [roles.Phase]


def live_facts(match, events):
    facts = LiveFacts()
    try:
        state = lineup.replay(match.lineup, events, target=match.target_score, lenient=True,
                              head_start=match.head_start)
    except lineup.RuleError:
        return facts  # corrupted history (e.g. edited in the admin): skip live badges
    for phase in roles.match_phases(match.pk, match.lineup, events, match.target_score, match.head_start):
        facts.phases[phase.player].append(phase)
    run_player, run_len, run_shot, run_shot_len = None, 0, None, 0
    # scoreboard runs (own goals count for the credited team, like the swap rule)
    team_run, team_run_len, after_conceding_two = None, 0, False
    for record in state.records:
        ev = record.event
        if ev.kind == lineup.SWAP:
            facts.swapped_early.add(ev.team)
            continue
        for team in (BLUE, RED):
            deficit = record.score[other_team(team)] - record.score[team]
            facts.max_deficit[team] = max(facts.max_deficit[team], deficit)
        if ev.team == team_run:
            team_run_len += 1
        else:
            after_conceding_two = team_run_len >= 2
            team_run, team_run_len = ev.team, 1
        if after_conceding_two and team_run_len >= DAM_BREAK_RUN:
            facts.dam_break.add(ev.team)
        if ev.shot_type == OWN_GOAL:
            facts.own_goals_by[ev.scorer] += 1
            run_player, run_len, run_shot, run_shot_len = None, 0, None, 0
            continue
        facts.goals_by[ev.scorer] += 1
        facts.shots_by[ev.scorer][ev.shot_type] += 1
        if record.rod:
            facts.rods_by[ev.scorer][record.rod] += 1
        if record.position:
            facts.positions_by[ev.scorer].add(record.position)
        # consecutive goals of the match by the same player
        if ev.scorer == run_player:
            run_len += 1
            if ev.shot_type == run_shot and ev.shot_type != OTHER:
                run_shot_len += 1
            else:
                run_shot, run_shot_len = ev.shot_type, 1
        else:
            run_player, run_len, run_shot, run_shot_len = ev.scorer, 1, ev.shot_type, 1
        if run_len >= 3:
            facts.hattrick.add(ev.scorer)
        if run_shot_len >= 3 and run_shot != OTHER:
            facts.specialist.add(ev.scorer)
    winner = state.winner
    if winner and state.records:
        last = state.records[-1].event
        if last.kind == lineup.GOAL and last.team == winner and last.shot_type != OWN_GOAL:
            facts.winning_goal_by = last.scorer
    return facts


def _events_by_match(match_ids):
    from ..models import MatchEvent

    grouped = defaultdict(list)
    for e in MatchEvent.objects.filter(match_id__in=match_ids).order_by("match_id", "seq"):
        grouped[e.match_id].append(
            lineup.Event(
                kind=e.kind, team=e.team, scorer=e.scorer_id, shot_type=e.shot_type or None,
                rod=e.scorer_rod or None,
            )
        )
    return grouped


def replay_history():
    """Replay all counted matches (finished and confirmed). Returns (progress, xp_entries, badges).

    ``xp_entries``: list of dicts per (player, match).
    ``badges``: list of (player_id, key, match, table_care, unlocked_at). Table care
    sessions are replayed in the same timeline as the matches.
    """
    from ..models import Bet, Bounty, Challenge, Forecast, Match, Player, RatingSnapshot, TableCare

    matches = list(Match.objects.counted().order_by("ended_at", "id"))
    cares = list(TableCare.objects.order_by("done_at", "id"))
    match_ids = {m.pk for m in matches}
    bets = [b for b in Bet.objects.filter(status__in=[Bet.WON, Bet.LOST]).order_by("id") if b.match_id in match_ids]
    forecasts = dict(Forecast.objects.values_list("match_id", "p_blue"))
    active = set(Player.objects.filter(active=True).values_list("pk", flat=True))
    seen = set()  # players with at least one counted match so far
    events = _events_by_match([m.pk for m in matches if m.mode == Match.MODE_LIVE])
    snaps = defaultdict(dict)
    for s in RatingSnapshot.objects.all():
        snaps[s.match_id][s.player_id] = s

    progress = defaultdict(PlayerProgress)
    xp_entries = []
    unlocked = []

    def unlock(pid, key, match, extra, care=None, at=None):
        """Award a badge. Repeats of repeatable badges are counted (no extra XP)."""
        ps = progress[pid]
        badge = BADGES_BY_KEY[key]
        at = at or (care.done_at if care else match.ended_at)
        if key in ps.badges:
            if not badge.repeatable:
                return
            ps.badge_counts[key] += 1
            ps.badge_last[key] = at
            n = ps.badge_counts[key]
            extra.append({"label": f"Badge: {badge.name} ({n}×)", "xp": 0, "badge": key, "count": n, "repeat": True})
            return
        ps.badges[key] = (match, at)
        ps.badge_counts[key] = 1
        ps.badge_last[key] = at
        unlocked.append((pid, key, match, care, at))
        extra.append({"label": f"Badge: {badge.name}", "xp": badge.xp, "badge": key, "count": 1})

    def table_care(care):
        pid = care.player_id
        ps = progress[pid]
        local = timezone.localtime(care.done_at)
        ps.cares += 1
        if ps.last_care_week is not None and (care.week_start - ps.last_care_week).days == 7:
            ps.care_streak += 1
        else:
            ps.care_streak = 1
        ps.last_care_week = care.week_start
        ps.care_pending = True
        badge_xp = []
        for badge in BADGES:
            if badge.counter in ("cares", "care_streak") and ps.counter(badge.counter) >= badge.target:
                unlock(pid, badge.key, None, badge_xp, care=care)
        if local.hour < 9:
            unlock(pid, "early_care", None, badge_xp, care=care)
        if ps.last_loss_day == local.date():
            unlock(pid, "care_after_loss", None, badge_xp, care=care)
        if badge_xp:
            gained = sum(item["xp"] for item in badge_xp)
            before = level_for_xp(ps.xp)
            ps.xp += gained
            xp_entries.append({
                "player_id": pid, "match": None, "care": care, "xp": gained,
                "breakdown": [{"label": "Tischpflege", "xp": 0}] + badge_xp,
                "level_before": before, "level_after": level_for_xp(ps.xp), "earned_at": care.done_at,
            })

    def tip(bet, match):
        """A settled tip on ``match`` (the match is replayed just before)."""
        pid = bet.player_id
        ps = progress[pid]
        won = bet.status == Bet.WON
        ps.bets += 1
        if won:
            ps.bets_won += 1
            ps.bet_streak += 1
            ps.bet_miss_streak = 0
        else:
            ps.bet_streak = 0
            ps.bet_miss_streak += 1
        badge_xp = []
        for badge in BADGES:
            if badge.counter in ("bets", "bets_won", "bet_streak") and ps.counter(badge.counter) >= badge.target:
                unlock(pid, badge.key, match, badge_xp)
        if won and bet.chance < UPSET_BELOW:
            unlock(pid, "tip_underdog", match, badge_xp)
        if won and bet.payout >= TIP_JACKPOT:
            unlock(pid, "tip_jackpot", match, badge_xp)
        if ps.bet_miss_streak == TIP_BAD_LUCK:
            unlock(pid, "tip_bad_luck", match, badge_xp)
        book_xp(pid, match, match.ended_at, "Tipp", badge_xp)

    def book_xp(pid, match, at, label, badge_xp):
        """XP of badges earned outside the own match line-up (tips, challenges, bounties)."""
        if not badge_xp:
            return
        ps = progress[pid]
        gained = sum(item["xp"] for item in badge_xp)
        before = level_for_xp(ps.xp)
        ps.xp += gained
        # The player may already have an entry for this match (played it, "Platz 1"): extend it.
        entry = None
        if match is not None:
            entry = next((e for e in reversed(xp_entries[-12:]) if e["player_id"] == pid and e["match"] is match), None)
        if entry:
            entry["xp"] += gained
            entry["breakdown"] += [{"label": label, "xp": 0}] + badge_xp
            entry["level_after"] = level_for_xp(ps.xp)
        else:
            xp_entries.append({
                "player_id": pid, "match": match, "care": None, "xp": gained,
                "breakdown": [{"label": label, "xp": 0}] + badge_xp,
                "level_before": before, "level_after": level_for_xp(ps.xp), "earned_at": at,
            })

    def counter_badges(pid, names, match, badge_xp, at):
        for badge in BADGES:
            if badge.counter in names and progress[pid].counter(badge.counter) >= badge.target:
                unlock(pid, badge.key, match, badge_xp, at=at)

    def challenge_issued(c):
        """A challenge that all four accepted counts for its challenger."""
        badge_xp = []
        progress[c.created_by_id].challenges_issued += 1
        counter_badges(c.created_by_id, ("challenges_issued",), None, badge_xp, c.created_at)
        book_xp(c.created_by_id, None, c.created_at, "Herausforderung", badge_xp)

    def challenge_decided(c, match):
        challenged_won = set(c.winners) == set(c.opponent_ids)
        for pid in c.player_ids:
            ps = progress[pid]
            badge_xp = []
            ps.challenges += 1
            won = pid in c.winners
            if won:
                ps.challenges_won += 1
                unlock(pid, "challenge_won", match, badge_xp)
                if challenged_won:
                    unlock(pid, "challenge_turned", match, badge_xp)
                if c.stake >= CHALLENGE_ALL_IN:
                    unlock(pid, "challenge_all_in", match, badge_xp)
            counter_badges(pid, ("challenges", "challenges_won"), match, badge_xp, match.ended_at)
            book_xp(pid, match, match.ended_at, "Herausforderung", badge_xp)

    open_bounty = Counter()  # target -> open bounty right now

    def bounty_placed(b):
        badge_xp = []
        progress[b.placed_by_id].bounties_placed += 1
        counter_badges(b.placed_by_id, ("bounties_placed",), None, badge_xp, b.created_at)
        book_xp(b.placed_by_id, None, b.created_at, "Kopfgeld", badge_xp)
        before = open_bounty[b.target_id]
        open_bounty[b.target_id] += b.amount
        if before < MOST_WANTED <= open_bounty[b.target_id]:
            target_xp = []
            unlock(b.target_id, "most_wanted", None, target_xp, at=b.created_at)
            book_xp(b.target_id, None, b.created_at, "Kopfgeld", target_xp)

    def bounty_closed(b, match):
        open_bounty[b.target_id] -= b.amount
        if b.status == Bounty.CLAIMED and match is not None:
            for pid in b.winners:
                badge_xp = []
                progress[pid].bounties_claimed += 1
                counter_badges(pid, ("bounties_claimed",), match, badge_xp, match.ended_at)
                book_xp(pid, match, match.ended_at, "Kopfgeld", badge_xp)
        elif b.status == Bounty.EXPIRED:
            badge_xp = []
            unlock(b.target_id, "bounty_escaped", None, badge_xp, at=b.closed_at)
            book_xp(b.target_id, None, b.closed_at, "Kopfgeld", badge_xp)

    by_id = {m.pk: m for m in matches}
    # Challenges that all four accepted, decided ones with the deciding match, and bounties.
    challenges = [c for c in Challenge.objects.order_by("id") if set(c.accepted) >= set(c.player_ids)]
    from . import wagers

    bounties = list(Bounty.objects.order_by("id"))
    windows = wagers.bounty_windows(bounties, by_id)
    survival = defaultdict(wagers.BountySurvival)
    history = (
        [(m.ended_at, 0, m.pk, "match", m) for m in matches]
        + [(c.done_at, 1, c.pk, "care", c) for c in cares]
        + [(by_id[b.match_id].ended_at, 2, b.pk, "tip", b) for b in bets]
        + [(c.created_at, 3, c.pk, "issued", c) for c in challenges]
        + [(by_id[c.match_id].ended_at, 4, c.pk, "decided", c) for c in challenges
           if c.status == Challenge.WON and c.match_id in by_id]
        + [(b.created_at, 5, b.pk, "placed", b) for b in bounties]
        + [(b.closed_at, 6, b.pk, "closed", b) for b in bounties if b.status != Bounty.OPEN and b.closed_at]
    )
    timeline = [(t[3], t[4]) for t in sorted(history, key=lambda t: t[:3])]
    for kind, match in timeline:
        if kind == "issued":
            challenge_issued(match)
            continue
        if kind == "decided":
            challenge_decided(match, by_id[match.match_id])
            continue
        if kind == "placed":
            bounty_placed(match)
            continue
        if kind == "closed":
            bounty_closed(match, by_id.get(match.match_id))
            continue
        if isinstance(match, TableCare):
            table_care(match)
            continue
        if isinstance(match, Bet):
            tip(match, by_id[match.match_id])
            continue
        facts = live_facts(match, events.get(match.pk, [])) if match.mode == Match.MODE_LIVE else None
        match_snaps = snaps.get(match.pk, {})
        local = timezone.localtime(match.ended_at)
        day = local.date()
        winner = match.winner

        # pre-match average ratings per team (for the giant killer badge)
        pre = {}
        for team, ids in ((BLUE, match.lineup[:2]), (RED, match.lineup[2:])):
            if all(pid in match_snaps for pid in ids):
                pre[team] = sum(match_snaps[p].rating - match_snaps[p].delta for p in ids) / 2

        seen.update(match.lineup)
        awards = {}
        for team, ids in ((BLUE, match.lineup[:2]), (RED, match.lineup[2:])):
            score_for = match.score_blue if team == BLUE else match.score_red
            score_against = match.score_red if team == BLUE else match.score_blue
            won = winner == team
            lost = winner is not None and not won
            for pid in ids:
                partner = ids[1] if pid == ids[0] else ids[0]
                ps = progress[pid]
                breakdown = [{"label": "Spiel", "xp": XP_MATCH}]
                badge_xp = []

                ps.matches += 1
                new_partner = partner not in ps.partners_played
                ps.partners_played.add(partner)
                if ps.games_per_day[day] == 0:
                    breakdown.append({"label": "Erstes Spiel des Tages", "xp": XP_FIRST_OF_DAY})
                ps.games_per_day[day] += 1
                if won:
                    ps.wins += 1
                    ps.streak += 1
                    ps.partners_won.add(partner)
                    ps.duo_wins[partner] += 1
                    breakdown.append({"label": "Sieg", "xp": XP_WIN})
                    if score_for - score_against == 1:
                        ps.close_wins += 1
                    if score_against == 0:
                        breakdown.append({"label": "Zu-Null-Sieg", "xp": XP_SHUTOUT})
                elif lost:
                    ps.streak = 0
                    ps.last_loss_day = day
                after_care, ps.care_pending = ps.care_pending, False
                run = survival[pid]
                run.add(wagers.under_bounty(windows, pid, match), lost)
                ps.bounties_survived, ps.bounty_survive_streak = run.total, run.streak
                if pid in match_snaps:
                    ps.rating = match_snaps[pid].rating
                    ps.rated_matches += 1

                if facts:
                    goals = facts.goals_by[pid]
                    if goals:
                        breakdown.append({"label": f"{goals} Tor{'e' if goals != 1 else ''}", "xp": goals * XP_GOAL})
                    ps.shot_goals.update(facts.shots_by[pid])
                    ps.rod_goals.update(facts.rods_by[pid])
                    pins_before = ps.frontpin_per_day[day]
                    ps.frontpin_per_day[day] += facts.shots_by[pid]["frontpin"]
                    ps.own_goals += facts.own_goals_by[pid]
                    ps.intercept_phases += sum(
                        1 for ph in facts.phases[pid]
                        if ph.position == roles.ATTACK and ph.by_opp_defender == 0
                        and ph.total >= roles.MIN_INTERCEPT_PHASE_GOALS
                    )

                # ---- badges
                for badge in BADGES:
                    if badge.counter and ps.counter(badge.counter) >= badge.target:
                        unlock(pid, badge.key, match, badge_xp)
                if won and score_against == 0:
                    unlock(pid, "shutout", match, badge_xp)
                if won and score_for - score_against == 1:
                    unlock(pid, "nerves", match, badge_xp)
                if won and team in pre and pre[other_team(team)] - pre[team] >= GIANT_KILLER_GAP:
                    unlock(pid, "giant_killer", match, badge_xp)
                if new_partner:
                    unlock(pid, "first_contact", match, badge_xp)
                if won and after_care:
                    unlock(pid, "clean_win", match, badge_xp)
                family = (seen & active) - {pid}
                if len(family) >= 4 and family <= ps.partners_played:
                    unlock(pid, "full_house", match, badge_xp)
                p_blue = forecasts.get(match.pk)
                if won and p_blue is not None and (p_blue if team == BLUE else 1 - p_blue) < UPSET_BELOW:
                    unlock(pid, "upset", match, badge_xp)
                if lost and score_for == 0:
                    unlock(pid, "under_the_table", match, badge_xp)
                if local.hour < 9:
                    unlock(pid, "early_bird", match, badge_xp)
                if local.weekday() == 4 and local.hour >= 16:
                    unlock(pid, "after_work", match, badge_xp)
                if ps.games_per_day[day] == 3:  # once per day
                    unlock(pid, "double_shift", match, badge_xp)
                if facts:
                    shots = facts.shots_by[pid]
                    rods = facts.rods_by[pid]
                    if shots["block"]:
                        unlock(pid, "block_debut", match, badge_xp)
                    if shots["block"] >= 3:
                        unlock(pid, "block_wall", match, badge_xp)
                    if rods["goalie"]:
                        unlock(pid, "goalie_goal", match, badge_xp)
                    if rods["goalie"] >= 2:
                        unlock(pid, "goalie_double", match, badge_xp)
                    if rods["midfield"] >= 3:
                        unlock(pid, "midfield_motor", match, badge_xp)
                    if rods["striker"] >= 5:
                        unlock(pid, "striker_5", match, badge_xp)
                    if all(rods[k] for k in ROD_KEYS):
                        unlock(pid, "full_width", match, badge_xp)
                    if len(facts.positions_by[pid]) == 2:
                        unlock(pid, "double_role", match, badge_xp)
                    if won and facts.max_deficit[team] >= COMEBACK_DEFICIT:
                        unlock(pid, "comeback", match, badge_xp)
                    if won and team in facts.swapped_early:
                        unlock(pid, "swap_master", match, badge_xp)
                    if facts.winning_goal_by == pid:
                        unlock(pid, "match_winner", match, badge_xp)
                    if pid in facts.hattrick:
                        unlock(pid, "hattrick", match, badge_xp)
                    if pid in facts.specialist:
                        unlock(pid, "specialist", match, badge_xp)
                    if facts.goals_by[pid] >= 7:
                        unlock(pid, "one_man_show", match, badge_xp)
                    if shots["bandino"]:
                        unlock(pid, "bandino_debut", match, badge_xp)
                    if shots["snake"] >= 3:
                        unlock(pid, "snake_charmer", match, badge_xp)
                    if sum(1 for k in SKILL_KEYS if shots[k]) >= ALLROUNDER_KINDS:
                        unlock(pid, "allrounder", match, badge_xp)
                    if pins_before < 5 <= ps.frontpin_per_day[day]:  # once per day
                        unlock(pid, "pin_wall", match, badge_xp)
                    if facts.own_goals_by[pid]:
                        unlock(pid, "unlucky", match, badge_xp)
                    my_phases = sorted(facts.phases[pid], key=lambda ph: ph.index)
                    if any(ph.position == roles.DEFENSE and ph.goals_for >= 5 and ph.goals_against == 0
                           for ph in my_phases):
                        unlock(pid, "bulwark", match, badge_xp)
                    if (len(my_phases) >= 2 and my_phases[0].goals_for < my_phases[0].goals_against
                            and my_phases[1].goals_for > my_phases[1].goals_against):
                        unlock(pid, "turnaround", match, badge_xp)
                    if team in facts.dam_break:
                        unlock(pid, "dam_break", match, badge_xp)

                awards[pid] = breakdown + badge_xp

        # Platz 1: best established rating after this match
        # Only counts once the ranking has a real field: otherwise the first
        # player to leave the provisional phase would be number one by default.
        established = [(ps.rating, pid) for pid, ps in progress.items() if ps.rated_matches >= PROVISIONAL_MATCHES]
        if len(established) >= NUMBER_ONE_MIN_FIELD:
            leader = max(established)[1]
            extra = awards.setdefault(leader, [])
            unlock(leader, "number_one", match, extra)

        for pid, breakdown in awards.items():
            ps = progress[pid]
            gained = sum(item["xp"] for item in breakdown)
            before = level_for_xp(ps.xp)
            ps.xp += gained
            xp_entries.append(
                {
                    "player_id": pid,
                    "match": match,
                    "care": None,
                    "xp": gained,
                    "breakdown": breakdown,
                    "level_before": before,
                    "level_after": level_for_xp(ps.xp),
                    "earned_at": match.ended_at,
                }
            )

    return progress, xp_entries, unlocked


@per_org(sum_results)
@transaction.atomic
def recompute_progress():
    from ..models import CoinEntry, PlayerBadge, XPEntry
    from .coins import build_entries

    progress, xp_entries, unlocked = replay_history()
    XPEntry.objects.all().delete()
    PlayerBadge.objects.all().delete()
    CoinEntry.objects.all().delete()
    XPEntry.objects.bulk_create(XPEntry(**entry) for entry in xp_entries)
    CoinEntry.objects.bulk_create(CoinEntry(**entry) for entry in build_entries(xp_entries))
    PlayerBadge.objects.bulk_create(
        PlayerBadge(
            player_id=pid, key=key, match=match, care=care, unlocked_at=at,
            count=progress[pid].badge_counts[key], last_earned_at=progress[pid].badge_last[key],
        )
        for pid, key, match, care, at in unlocked
    )
    return len(xp_entries), len(unlocked)
