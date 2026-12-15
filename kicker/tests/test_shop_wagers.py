from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.models import Bet, Bounty, Challenge, CoinTransaction, Match, Player
from kicker.services import coins, wagers, wallet
from kicker.services import matches as svc
from kicker.services.lineup import RuleError
from kicker.services.recompute import recompute_all

from .test_api import make_member


def credit(player, amount):
    wallet.book(player, amount, CoinTransaction.SHOP, "Startguthaben (Test)")


class Base(TestCase):
    def setUp(self):
        self.users = {n: make_member(n) for n in ("anna", "ben", "cem", "dana", "eva")}
        self.a, self.b, self.c, self.d, self.e = [
            Player.objects.create(name=n.capitalize(), user=u) for n, u in self.users.items()
        ]
        for p in (self.a, self.b, self.c, self.d, self.e):
            credit(p, 500)

    def manual(self, blue, red, sb=10, sr=4, when=None, user=None, head_start=0):
        m = svc.create_manual_match(blue=blue, red=red, score_blue=sb, score_red=sr,
                                    played_at=when or timezone.now(), user=user or self.users["anna"])
        if head_start:
            Match.objects.filter(pk=m.pk).update(head_start_blue=head_start)
            m.refresh_from_db()
        if m.confirmation != Match.CONFIRMED:
            opponent = next(p for p in m.red_players if p.user_id)
            svc.confirm(m, opponent.user)
        return m


class ShopTests(Base):
    def test_buy_wear_and_balance(self):
        before = coins.balance(self.a)
        wallet.buy(self.a, "frame", "gold")
        self.a.refresh_from_db()
        self.assertEqual(coins.balance(self.a), before - 350)
        self.assertEqual(self.a.cosmetics["frame"], "gold")
        self.assertIn("k-frame-gold", self.a.avatar_classes)
        with self.assertRaisesMessage(RuleError, "schon"):
            wallet.buy(self.a, "frame", "gold")
        wallet.wear(self.a, "frame", "")
        self.assertNotIn("frame", self.a.cosmetics)
        with self.assertRaises(RuleError):
            wallet.wear(self.a, "frame", "flame")  # not bought
        with self.assertRaises(RuleError):
            wallet.buy(self.a, "frame", "unknown")

    def test_not_enough_coins(self):
        wallet.book(self.b, -450, CoinTransaction.SHOP, "Test")
        with self.assertRaisesMessage(RuleError, "fehlen dir 300"):
            wallet.buy(self.b, "frame", "gold")
        self.assertEqual(coins.balance(self.b), 50)

    def test_balance_survives_recompute(self):
        wallet.buy(self.a, "background", "teal")
        recompute_all()
        self.assertEqual(coins.balance(self.a), 450)

    def test_motto_prices(self):
        wallet.set_motto(self.a, "  Bandenkönig   seit 2026 ")
        self.a.refresh_from_db()
        self.assertEqual(self.a.motto, "Bandenkönig seit 2026")
        self.assertEqual(coins.balance(self.a), 450)
        wallet.set_motto(self.a, "Bandenkönig seit 2026")  # unchanged: free
        wallet.set_motto(self.a, "Neu")
        self.assertEqual(coins.balance(self.a), 430)
        wallet.set_motto(self.a, "")  # removing is free
        self.a.refresh_from_db()
        self.assertEqual((self.a.motto, coins.balance(self.a)), ("", 430))
        wallet.set_motto(self.a, "x" * 100)
        self.a.refresh_from_db()
        self.assertEqual(len(self.a.motto), 60)

    def test_name_color(self):
        wallet.set_name_color(self.a, "neon")
        wallet.set_name_color(self.a, "pink")  # free after the unlock
        self.a.refresh_from_db()
        self.assertEqual(coins.balance(self.a), 350)
        self.assertEqual(self.a.name_class, "k-nc k-nc-pink")
        with self.assertRaises(RuleError):
            wallet.set_name_color(self.a, "<script>")

    def test_views(self):
        self.client.force_login(self.users["anna"])
        url = reverse("kicker:shop")
        self.assertContains(self.client.get(url), "Avatar-Rahmen")
        self.client.post(url, {"action": "buy", "slot": "frame", "key": "neon"})
        self.client.post(url, {"action": "motto", "motto": "Bandenkönig"})
        self.client.post(url, {"action": "name_color", "name_color": "gold"})
        self.a.refresh_from_db()
        self.assertEqual(self.a.cosmetics, {"frame": "neon", "motto": "Bandenkönig", "name_color": "gold"})
        profile = self.client.get(reverse("kicker:player", args=[self.a.pk]))
        self.assertContains(profile, "„Bandenkönig“")
        self.assertContains(profile, "k-nc-gold")
        self.assertContains(profile, "k-frame-neon")
        self.assertContains(profile, "Rahmen noxt!-Neon")  # ledger row


class ChallengeTests(Base):
    def make(self, stake=20):
        return wagers.create_challenge(self.a, self.b, self.c, self.d, stake)

    def accept_all(self, c):
        for p in (self.b, self.c, self.d):
            c = wagers.accept_challenge(c, p)
        return c

    def test_win(self):
        c = self.accept_all(self.make())
        self.assertEqual(c.status, Challenge.ACTIVE)
        self.assertEqual(coins.balance(self.c), 480)
        self.manual([self.c, self.d], [self.a, self.b], user=self.users["cem"])  # sides swapped: still counts
        c.refresh_from_db()
        self.assertEqual(c.status, Challenge.WON)
        self.assertEqual(sorted(c.winners), sorted([self.c.pk, self.d.pk]))
        wins = CoinTransaction.objects.filter(player=self.c, kind="challenge", amount__gt=0)
        self.assertEqual(sum(t.amount for t in wins), 40)
        self.assertFalse(CoinTransaction.objects.filter(player=self.a, kind="challenge", amount__gt=0).exists())

    def test_other_lineup_or_head_start_does_not_decide(self):
        c = self.accept_all(self.make())
        self.manual([self.a, self.c], [self.b, self.d])
        self.manual([self.a, self.b], [self.c, self.d], head_start=2)
        c.refresh_from_db()
        self.assertEqual(c.status, Challenge.ACTIVE)

    def test_decline_and_expiry_refund(self):
        c = self.make()
        wagers.accept_challenge(c, self.c)
        wagers.decline_challenge(c, self.d)
        self.assertEqual((coins.balance(self.a), coins.balance(self.c)), (500, 500))
        c2 = self.accept_all(self.make(stake=10))
        with mock.patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(days=8)):
            wagers.settle()
        c2.refresh_from_db()
        self.assertEqual(c2.status, Challenge.EXPIRED)
        self.assertEqual(coins.balance(self.b), 500)

    def test_rules(self):
        lone = Player.objects.create(name="Ohne Konto")
        with self.assertRaisesMessage(RuleError, "kein Konto"):
            wagers.create_challenge(self.a, self.b, self.c, lone, 10)
        with self.assertRaises(RuleError):
            wagers.create_challenge(self.a, self.b, self.c, self.d, 500)
        c = self.make()
        with self.assertRaises(RuleError):
            wagers.accept_challenge(c, self.e)  # not part of it
        with self.assertRaises(RuleError):
            wagers.accept_challenge(c, self.a)  # already in

    def test_view(self):
        self.client.force_login(self.users["anna"])
        url = reverse("kicker:wagers")
        self.client.post(url, {"action": "challenge", "c-partner": self.b.pk, "c-opponent_1": self.c.pk,
                               "c-opponent_2": self.d.pk, "c-stake": 15})
        c = Challenge.objects.get()
        self.client.force_login(self.users["ben"])
        self.assertContains(self.client.get(reverse("kicker:dashboard")), "fordern")
        self.client.post(url, {"action": "accept", "challenge": c.pk})
        c.refresh_from_db()
        self.assertEqual(c.accepted, [self.a.pk, self.b.pk])


class BountyTests(Base):
    def test_claimed_by_first_winning_team(self):
        wagers.place_bounty(self.e, self.a, 51)
        self.assertEqual(coins.balance(self.e), 449 + 10)  # + badge "Steckbrief"
        self.manual([self.a, self.b], [self.c, self.d])  # Anna wins: bounty stays
        self.assertEqual(Bounty.objects.get().status, Bounty.OPEN)
        self.manual([self.c, self.d], [self.a, self.b], user=self.users["cem"])
        b = Bounty.objects.get()
        self.assertEqual(b.status, Bounty.CLAIMED)
        shares = sorted(t.amount for t in CoinTransaction.objects.filter(kind="bounty", amount__gt=0))
        self.assertEqual(shares, [25, 26])
        self.assertEqual(wagers.open_bounties(), {})

    def test_expiry_and_rules(self):
        with self.assertRaises(RuleError):
            wagers.place_bounty(self.a, self.a, 20)
        with self.assertRaises(RuleError):
            wagers.place_bounty(self.a, self.b, 5)
        wagers.place_bounty(self.a, self.b, 20)
        self.assertEqual(wagers.open_bounties(), {self.b.pk: 20})
        with mock.patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(days=31)):
            wagers.settle()
        self.assertEqual(Bounty.objects.get().status, Bounty.EXPIRED)
        self.assertEqual(coins.balance(self.a), 500 + 10)  # refunded, + badge "Steckbrief"

    def test_profile_and_leaderboard(self):
        wagers.place_bounty(self.e, self.a, 30)
        self.client.force_login(self.users["ben"])
        self.assertContains(self.client.get(reverse("kicker:player", args=[self.a.pk])), "Kopfgeld 30")


class BetTests(Base):
    def live(self):
        return svc.create_live_match(blue_defender=self.a, blue_attacker=self.b, red_defender=self.c,
                                     red_attacker=self.d, target_score=1, user=self.users["anna"])

    def test_win_and_lose(self):
        m = self.live()
        bet = wagers.place_bet(self.e, m, "blue", 20)
        self.assertAlmostEqual(bet.chance, 0.5, places=2)
        self.assertEqual(bet.payout, 36)  # 20 x 0.9 / 0.5
        self.assertEqual(coins.balance(self.e), 480)
        svc.add_goal(m.pk, scorer_id=self.a.pk, shot_type="other", user=self.users["anna"])
        svc.finish(m.pk)
        bet.refresh_from_db()
        self.assertEqual(bet.status, Bet.WON)
        self.assertEqual(coins.balance(self.e), 516 + 20)  # + badges "Erster Tipp" and "Richtig gelegen"

    def test_rules(self):
        m = self.live()
        with self.assertRaisesMessage(RuleError, "eigenes Spiel"):
            wagers.place_bet(self.a, m, "blue", 10)
        with self.assertRaises(RuleError):
            wagers.place_bet(self.e, m, "blue", 1000)
        wagers.place_bet(self.e, m, "red", 10)
        with self.assertRaisesMessage(RuleError, "schon getippt"):
            wagers.place_bet(self.e, m, "blue", 10)
        svc.add_goal(m.pk, scorer_id=self.a.pk, shot_type="other", user=self.users["anna"])
        other = Player.objects.create(name="Fritz", user=make_member("fritz"))
        credit(other, 100)
        with self.assertRaisesMessage(RuleError, "ersten Tor"):
            wagers.place_bet(other, m, "blue", 10)

    def test_aborted_match_refunds(self):
        m = self.live()
        wagers.place_bet(self.e, m, "red", 10)
        svc.abort(m.pk)
        self.assertEqual(Bet.objects.get().status, Bet.REFUNDED)
        self.assertEqual(coins.balance(self.e), 500)

    def test_payout_bounds(self):
        self.assertEqual(wagers.payout_for(10, 0.95), 11)  # never less than stake + 1
        self.assertEqual(wagers.payout_for(10, 0.05), 50)  # at most 5x

    def test_view(self):
        m = self.live()
        self.client.force_login(self.users["eva"])
        url = reverse("kicker:bet", args=[m.pk])
        self.assertContains(self.client.get(url), "Wer gewinnt?")
        self.client.post(url, {"team": "red", "stake": 12})
        self.assertEqual(Bet.objects.get().stake, 12)
        self.assertContains(self.client.get(url), "Dein Tipp")
        self.assertContains(self.client.get(reverse("kicker:dashboard")), "Auf dieses Spiel tippen")
