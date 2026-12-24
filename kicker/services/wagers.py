"""Kickcoin stakes: team challenges, bounties and spectator tips.

Stakes are paid when they are placed (:mod:`wallet`); :func:`settle` pays out
once the deciding match counts and refunds what expired or was cancelled. It
runs after every recompute (so after each counted match) and when a wager page
is opened (for expiry). A later correction of a decided match does not undo a
payout. Matches with a head start never decide a wager.
"""

from datetime import timedelta
from math import floor

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .lineup import RuleError
from .wallet import book, spend
from ..tenancy import per_org

CHALLENGE_STAKES = (5, 100)
CHALLENGE_DAYS = 7
BOUNTY_AMOUNTS = (10, 200)
BOUNTY_DAYS = 30
BET_STAKES = (5, 100)
BET_MARGIN = 0.9  # 10 % of a fair payout stays with the house: Kickcoins leave circulation
BET_MAX_FACTOR = 5


def _check_amount(amount, bounds, what):
    low, high = bounds
    if not low <= amount <= high:
        raise RuleError(f"{what} muss zwischen {low} und {high} Kickcoins liegen.")


def _name(player):
    return player.display_name


# ------------------------------------------------------------------ challenges
@transaction.atomic
def create_challenge(creator, partner, opponent_1, opponent_2, stake):
    from ..models import Challenge, CoinTransaction

    players = [creator, partner, opponent_1, opponent_2]
    if creator is None:
        raise RuleError("Verknüpfe zuerst dein Konto mit einem Spieler.")
    if len({p.pk for p in players}) != 4:
        raise RuleError("Vier verschiedene Spieler wählen.")
    missing = [_name(p) for p in players if not p.user_id]
    if missing:
        raise RuleError(f"{', '.join(missing)} hat kein Konto und kann nicht zusagen.")
    _check_amount(stake, CHALLENGE_STAKES, "Der Einsatz")
    now = timezone.now()
    challenge = Challenge.objects.create(
        created_by=creator, partner=partner, opponent_1=opponent_1, opponent_2=opponent_2, stake=stake,
        accepted=[creator.pk], created_at=now, expires_at=now + timedelta(days=CHALLENGE_DAYS),
    )
    spend(creator, stake, CoinTransaction.CHALLENGE,
          f"Einsatz: {_name(creator)} & {_name(partner)} fordern {_name(opponent_1)} & {_name(opponent_2)}")
    return challenge


def _lock_challenge(challenge):
    from ..models import Challenge

    return Challenge.objects.select_for_update().select_related(
        "created_by", "partner", "opponent_1", "opponent_2").get(pk=challenge.pk)


@transaction.atomic
def accept_challenge(challenge, player):
    from ..models import Challenge, CoinTransaction

    c = _lock_challenge(challenge)
    if c.status != Challenge.OPEN or player is None or player.pk not in c.player_ids:
        raise RuleError("Diese Herausforderung kannst du nicht annehmen.")
    if player.pk in c.accepted:
        raise RuleError("Du hast schon zugesagt.")
    spend(player, c.stake, CoinTransaction.CHALLENGE, f"Einsatz: Herausforderung von {_name(c.created_by)} angenommen")
    c.accepted = c.accepted + [player.pk]
    if set(c.accepted) == set(c.player_ids):
        c.status = Challenge.ACTIVE
    c.save(update_fields=["accepted", "status"])
    if c.status == Challenge.ACTIVE:
        _refresh_badges()  # an accepted challenge counts for the challenger's badges
    return c


def _refresh_badges():
    from .progress import recompute_progress

    recompute_progress()


def _refund_challenge(c, status, reason):
    from ..models import CoinTransaction, Player

    players = Player.objects.in_bulk(c.accepted)
    for pid in c.accepted:
        book(players[pid], c.stake, CoinTransaction.CHALLENGE, reason)
    c.status = status
    c.closed_at = timezone.now()
    c.save(update_fields=["status", "closed_at"])


@transaction.atomic
def decline_challenge(challenge, player):
    from ..models import Challenge

    c = _lock_challenge(challenge)
    if c.status != Challenge.OPEN or player is None or player.pk not in c.player_ids:
        raise RuleError("Diese Herausforderung kannst du nicht ablehnen.")
    if player.pk == c.created_by_id:
        _refund_challenge(c, Challenge.CANCELLED, "Erstattung: Herausforderung zurückgezogen")
    else:
        _refund_challenge(c, Challenge.DECLINED, f"Erstattung: {_name(player)} hat die Herausforderung abgelehnt")
    return c


@transaction.atomic
def cancel_challenge(challenge, reason):
    """Refund an open or accepted challenge (e.g. its scheduled match was called off)."""
    from ..models import Challenge

    c = _lock_challenge(challenge)
    if c.status in (Challenge.OPEN, Challenge.ACTIVE):
        _refund_challenge(c, Challenge.CANCELLED, reason)
    return c


def _deciding_match(c):
    from ..models import Match

    team, opponents = set(c.team_ids), set(c.opponent_ids)
    qs = Match.objects.counted().filter(started_at__gte=c.created_at, ended_at__lte=c.expires_at,
                                        head_start_blue=0, head_start_red=0).order_by("ended_at", "id")
    for m in qs.filter(blue_defender__in=c.player_ids, blue_attacker__in=c.player_ids,
                       red_defender__in=c.player_ids, red_attacker__in=c.player_ids):
        sides = {frozenset(m.lineup[:2]), frozenset(m.lineup[2:])}
        if sides == {frozenset(team), frozenset(opponents)} and m.winner:
            return m
    return None


def start_query(c):
    """Query string for the new-match form with the challenge's line-up."""
    return (f"blue_defender={c.created_by_id}&blue_attacker={c.partner_id}"
            f"&red_defender={c.opponent_1_id}&red_attacker={c.opponent_2_id}")


# ------------------------------------------------------------------ bounties
@transaction.atomic
def place_bounty(placer, target, amount):
    from ..models import Bounty, CoinTransaction

    if placer is None:
        raise RuleError("Verknüpfe zuerst dein Konto mit einem Spieler.")
    if target.pk == placer.pk:
        raise RuleError("Auf dich selbst kannst du kein Kopfgeld aussetzen.")
    if not target.active:
        raise RuleError("Dieser Spieler ist nicht mehr aktiv.")
    _check_amount(amount, BOUNTY_AMOUNTS, "Das Kopfgeld")
    now = timezone.now()
    spend(placer, amount, CoinTransaction.BOUNTY, f"Kopfgeld auf {_name(target)} ausgesetzt")
    bounty = Bounty.objects.create(placed_by=placer, target=target, amount=amount, created_at=now,
                                   expires_at=now + timedelta(days=BOUNTY_DAYS))
    _refresh_badges()  # "Steckbrief", "Meistgesucht"
    return bounty


def open_bounties():
    """player_id -> total open bounty."""
    from django.db.models import Sum

    from ..models import Bounty

    return {r["target_id"]: r["total"] for r in
            Bounty.objects.filter(status=Bounty.OPEN).values("target_id").annotate(total=Sum("amount"))}


def _first_defeat(target_id, after, until):
    from ..models import Match

    qs = Match.objects.counted().filter(ended_at__gt=after, ended_at__lte=until, head_start_blue=0, head_start_red=0)
    qs = qs.filter(Q(blue_defender=target_id) | Q(blue_attacker=target_id) | Q(red_defender=target_id)
                   | Q(red_attacker=target_id)).order_by("ended_at", "id")
    for m in qs:
        if m.winner and m.winner != m.team_of(target_id):
            return m
    return None


def _split(amount, n):
    """``amount`` shared by ``n`` people; the first ones get the odd coins."""
    return [amount // n + (1 if i < amount % n else 0) for i in range(n)]


# ------------------------------------------------------------------ tips
def bet_odds(match):
    """(chance blue wins, chance red wins) from the current ratings."""
    from ..services import explain
    from .rating import MU, SIGMA
    from .teams import win_probability

    ids = match.lineup
    skills = explain.current_skills(ids)
    p_blue = win_probability([skills.get(p, (MU, SIGMA)) for p in ids[:2]],
                             [skills.get(p, (MU, SIGMA)) for p in ids[2:]])
    return p_blue, 1 - p_blue


def payout_for(stake, chance):
    return min(BET_MAX_FACTOR * stake, max(stake + 1, floor(stake * BET_MARGIN / max(chance, 0.01))))


def bet_closed_reason(match, player):
    """Why ``player`` cannot tip on ``match`` ("" if they can)."""
    from ..models import Bet, Match, MatchEvent

    if match.status != Match.LIVE:
        return "Das Spiel läuft nicht mehr."
    if match.has_head_start:
        return "Auf Spiele mit Vorgabe kann man nicht tippen."
    if player is None:
        return "Verknüpfe zuerst dein Konto mit einem Spieler."
    if player.pk in match.lineup:
        return "Auf dein eigenes Spiel kannst du nicht tippen."
    if MatchEvent.objects.filter(match=match, kind=MatchEvent.GOAL).exists():
        return "Tipps gehen nur bis zum ersten Tor."
    if Bet.objects.filter(match=match, player=player).exists():
        return "Du hast auf dieses Spiel schon getippt."
    return ""


@transaction.atomic
def place_bet(player, match, team, stake):
    from ..constants import BLUE, RED, TEAM_LABELS
    from ..models import Bet, CoinTransaction, Match

    match = Match.objects.select_for_update().get(pk=match.pk)
    reason = bet_closed_reason(match, player)
    if reason:
        raise RuleError(reason)
    if team not in (BLUE, RED):
        raise RuleError("Auf welches Team tippst du?")
    _check_amount(stake, BET_STAKES, "Der Einsatz")
    p_blue, p_red = bet_odds(match)
    chance = p_blue if team == BLUE else p_red
    label = str(match)
    spend(player, stake, CoinTransaction.BET, f"Tipp auf {TEAM_LABELS[team]}: {label}", match=match)
    return Bet.objects.create(player=player, match=match, match_label=label, team=team, stake=stake,
                              chance=chance, payout=payout_for(stake, chance))


# ------------------------------------------------------------------ settlement
@per_org(any)
@transaction.atomic
def settle(now=None, refresh_badges=True):
    """Pay out decided wagers and refund expired ones. Idempotent.

    Settled tips, challenges and bounties earn badges, so the progress is
    rebuilt when something changed (``recompute_all`` does that itself and
    passes ``refresh_badges=False``).
    """
    from ..constants import TEAM_LABELS
    from ..models import Bet, Bounty, Challenge, CoinTransaction, Match, Player

    now = now or timezone.now()
    done = 0

    for c in Challenge.objects.select_for_update().filter(status__in=[Challenge.OPEN, Challenge.ACTIVE]):
        if c.status == Challenge.ACTIVE:
            m = _deciding_match(c)
            if m:
                winners = m.lineup[:2] if m.winner == "blue" else m.lineup[2:]
                players = Player.objects.in_bulk(winners)
                for pid in winners:
                    book(players[pid], 2 * c.stake, CoinTransaction.CHALLENGE,
                         f"Gewinn: Herausforderung ({c.pot} im Topf)", match=m)
                c.status, c.match, c.winners, c.closed_at = Challenge.WON, m, list(winners), now
                c.save(update_fields=["status", "match", "winners", "closed_at"])
                done += 1
                continue
        if c.expires_at <= now:
            _refund_challenge(c, Challenge.EXPIRED, "Erstattung: Herausforderung nicht rechtzeitig gespielt")
            done += 1

    for b in Bounty.objects.select_for_update().filter(status=Bounty.OPEN).select_related("target", "placed_by"):
        m = _first_defeat(b.target_id, b.created_at, b.expires_at)
        if m:
            winners = m.lineup[2:] if b.target_id in m.lineup[:2] else m.lineup[:2]
            players = Player.objects.in_bulk(winners)
            for pid, share in zip(winners, _split(b.amount, len(winners))):
                book(players[pid], share, CoinTransaction.BOUNTY, f"Kopfgeld auf {_name(b.target)} kassiert", match=m)
            b.status, b.match, b.winners, b.closed_at = Bounty.CLAIMED, m, list(winners), now
            b.save(update_fields=["status", "match", "winners", "closed_at"])
            done += 1
        elif b.expires_at <= now:
            book(b.placed_by, b.amount, CoinTransaction.BOUNTY, f"Erstattung: Kopfgeld auf {_name(b.target)} abgelaufen")
            b.status, b.closed_at = Bounty.EXPIRED, now
            b.save(update_fields=["status", "closed_at"])
            done += 1

    for bet in Bet.objects.select_for_update().filter(status=Bet.OPEN).select_related("player", "match"):
        m = bet.match
        if m is None:  # the match was cancelled or deleted
            book(bet.player, bet.stake, CoinTransaction.BET, f"Erstattung: Spiel abgebrochen ({bet.match_label})")
            bet.status = Bet.REFUNDED
        elif m.status == Match.FINISHED and m.confirmation == Match.CONFIRMED and m.winner:
            if m.winner == bet.team:
                book(bet.player, bet.payout, CoinTransaction.BET,
                     f"Tipp auf {TEAM_LABELS[bet.team]} gewonnen ({bet.match_label})", match=m)
                bet.status = Bet.WON
            else:
                bet.status = Bet.LOST
        else:
            continue
        bet.closed_at = now
        bet.save(update_fields=["status", "closed_at"])
        done += 1
    if done and refresh_badges:
        _refresh_badges()
    return done


def tipper_ranking(season=None):
    """Best tippers by net Kickcoins (winnings minus lost stakes).

    Only decided tips count (won or lost); refunded and open ones are ignored.
    With ``season``, tips settled within its dates count.
    """
    from ..models import Bet

    qs = Bet.objects.filter(status__in=[Bet.WON, Bet.LOST]).select_related("player")
    if season is not None:
        qs = qs.filter(closed_at__date__gte=season.start_date, closed_at__date__lte=season.end_date)
    rows = {}
    for bet in qs:
        r = rows.setdefault(bet.player_id, {"player": bet.player, "bets": 0, "hits": 0, "won": 0, "lost": 0})
        r["bets"] += 1
        if bet.status == Bet.WON:
            r["hits"] += 1
            r["won"] += bet.payout - bet.stake
        else:
            r["lost"] += bet.stake
    ranked = sorted(rows.values(), key=lambda r: (-(r["won"] - r["lost"]), -r["hits"], r["bets"],
                                                  r["player"].display_name.lower()))
    for i, r in enumerate(ranked, 1):
        r["net"] = r["won"] - r["lost"]
        r["quote"] = round(100 * r["hits"] / r["bets"])
        r["rank"] = i
    return ranked


# ------------------------------------------------------------------ surviving a bounty
def bounty_windows(bounties=None, matches=None):
    """target id -> [(start, end)]: the time a bounty was on that player.

    A match ending in ``(start, end]`` was played with a bounty on the target.
    A claimed bounty ends with its deciding match, the others at their expiry.
    """
    from ..models import Bounty

    if bounties is None:
        bounties = Bounty.objects.select_related("match")
    windows = {}
    for b in bounties:
        end = b.expires_at
        if b.status == Bounty.CLAIMED and b.match_id:
            match = matches.get(b.match_id) if matches is not None else b.match
            if match is not None and match.ended_at:
                end = match.ended_at
        windows.setdefault(b.target_id, []).append((b.created_at, end))
    return windows


def under_bounty(windows, pid, match):
    """Whether ``pid`` played ``match`` with a bounty on them (head-start matches never count)."""
    if match.head_start_blue or match.head_start_red:
        return None
    return any(start < match.ended_at <= end for start, end in windows.get(pid, ()))


class BountySurvival:
    """Matches survived (not lost) with a bounty on you: in total and in a row.

    A defeat with a bounty, or a match without one, ends the run; matches with a
    head start are left out because they decide no bounty."""

    def __init__(self):
        self.total = 0
        self.streak = 0

    def add(self, active, lost):
        if active is None:
            return
        if active and not lost:
            self.total += 1
            self.streak += 1
        else:
            self.streak = 0


def bounty_survival(player):
    """Badge counters ``bounties_survived`` and ``bounty_survive_streak`` of ``player``."""
    from ..models import Match

    pid = getattr(player, "pk", player)
    windows = bounty_windows()
    s = BountySurvival()
    if pid in windows:
        for m in Match.objects.counted().involving(pid).order_by("ended_at", "id"):
            s.add(under_bounty(windows, pid, m), m.winner is not None and m.winner != m.team_of(pid))
    return {"bounties_survived": s.total, "bounty_survive_streak": s.streak}
