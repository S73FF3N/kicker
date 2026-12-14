from django.test import TestCase
from django.urls import reverse

from kicker.models import Bet, CoinTransaction, PlayerBadge, Player, XPEntry
from kicker.services import stats, wagers, wallet
from kicker.services import matches as svc
from kicker.services.recompute import recompute_all

from .test_api import make_member


class TipBadgeTests(TestCase):
    def setUp(self):
        self.users = {n: make_member(n) for n in ("anna", "ben", "cem", "dana", "eva")}
        self.a, self.b, self.c, self.d, self.e = [
            Player.objects.create(name=n.capitalize(), user=u) for n, u in self.users.items()
        ]
        wallet.book(self.e, 1000, CoinTransaction.SHOP, "Startguthaben (Test)")

    def play(self, tip, winner="blue", stake=10):
        """A live match to 1 with a tip by Eva; ``winner`` scores the only goal."""
        m = svc.create_live_match(blue_defender=self.a, blue_attacker=self.b, red_defender=self.c,
                                  red_attacker=self.d, target_score=1, user=self.users["anna"])
        bet = wagers.place_bet(self.e, m, tip, stake)
        scorer = self.a if winner == "blue" else self.c
        svc.add_goal(m.pk, scorer_id=scorer.pk, shot_type="other", user=self.users["anna"])
        svc.finish(m.pk)
        bet.refresh_from_db()
        return m, bet

    def badges(self):
        return set(PlayerBadge.objects.filter(player=self.e).values_list("key", flat=True))

    def test_first_tip_and_first_win(self):
        m, bet = self.play("red")  # lost
        self.assertEqual(bet.status, Bet.LOST)
        self.assertEqual(self.badges(), {"tip_first"})
        pb = PlayerBadge.objects.get(player=self.e, key="tip_first")
        self.assertEqual(pb.match, m)
        self.assertEqual(XPEntry.objects.get(player=self.e, match=m).xp, 25)
        self.play("blue")
        self.assertIn("tip_win", self.badges())

    def test_streaks(self):
        for _ in range(5):
            self.play("blue")
        self.assertTrue({"tip_streak_3", "tip_streak_5"} <= self.badges())
        self.assertEqual(stats.player_counters(self.e)["bet_streak"], 5)
        self.play("red")
        self.assertEqual(stats.player_counters(self.e)["bet_streak"], 0)

    def test_bad_luck_is_private(self):
        for _ in range(5):
            self.play("red")
        self.assertIn("tip_bad_luck", self.badges())
        self.client.force_login(self.users["ben"])
        self.assertNotContains(self.client.get(reverse("kicker:player", args=[self.e.pk])), "Wettpech")

    def test_underdog_and_jackpot(self):
        _, bet = self.play("red", winner="red", stake=100)
        Bet.objects.filter(pk=bet.pk).update(chance=0.2, payout=450)  # as if red had been the clear outsider
        recompute_all()
        self.assertTrue({"tip_underdog", "tip_jackpot"} <= self.badges())

    def test_recompute_is_stable_and_shown_on_match(self):
        m, _ = self.play("blue")
        before = sorted(PlayerBadge.objects.values_list("player_id", "key", "count"))
        recompute_all()
        self.assertEqual(sorted(PlayerBadge.objects.values_list("player_id", "key", "count")), before)
        self.client.force_login(self.users["anna"])
        page = self.client.get(reverse("kicker:match", args=[m.pk]))
        self.assertContains(page, "Eva · Tipp · neu")
