from datetime import timedelta

from django.utils import timezone

from kicker.models import Bounty, PlayerBadge
from kicker.services import stats, wagers
from kicker.services.recompute import recompute_all

from .test_shop_wagers import Base


class BountySurvivalTests(Base):
    def setUp(self):
        super().setUp()
        self.t = timezone.now() - timedelta(days=2)

    def bounty(self, amount=20):
        b = wagers.place_bounty(self.e, self.a, amount)
        Bounty.objects.filter(pk=b.pk).update(created_at=self.t)
        return b

    def play(self, blue, red, blue_wins=True, head_start=0):
        self.t += timedelta(minutes=10)
        sb, sr = (10, 4) if blue_wins else (4, 10)
        user = self.users["anna"] if self.a in blue else self.users["cem"]
        return self.manual(blue, red, sb=sb, sr=sr, when=self.t, user=user, head_start=head_start)

    def keys(self, player):
        return set(PlayerBadge.objects.filter(player=player).values_list("key", flat=True))

    def test_streak_and_reset(self):
        self.bounty()
        for _ in range(3):
            self.play([self.a, self.b], [self.c, self.d])
        self.assertIn("bounty_survive_3", self.keys(self.a))
        self.assertNotIn("bounty_survive_3", self.keys(self.b))  # no bounty on Ben
        self.assertEqual(stats.player_counters(self.a)["bounty_survive_streak"], 3)
        self.play([self.a, self.b], [self.c, self.d], blue_wins=False)  # caught
        self.assertEqual(Bounty.objects.get().status, Bounty.CLAIMED)
        counters = stats.player_counters(self.a)
        self.assertEqual((counters["bounties_survived"], counters["bounty_survive_streak"]), (3, 0))
        self.play([self.a, self.b], [self.c, self.d])  # no bounty any more: does not count
        self.assertEqual(stats.player_counters(self.a)["bounties_survived"], 3)
        self.assertNotIn("bounty_survive_5", self.keys(self.a))

    def test_head_start_ignored_and_five_in_a_row(self):
        self.bounty()
        for i in range(5):
            self.play([self.a, self.b], [self.c, self.d])
            if i == 1:
                self.play([self.a, self.b], [self.c, self.d], blue_wins=False, head_start=3)
        self.assertEqual(Bounty.objects.get().status, Bounty.OPEN)
        self.assertTrue({"bounty_survive_3", "bounty_survive_5"} <= self.keys(self.a))
        self.assertEqual(stats.player_counters(self.a)["bounty_survive_streak"], 5)

    def test_expired_bounty_window(self):
        b = self.bounty()
        Bounty.objects.filter(pk=b.pk).update(expires_at=self.t + timedelta(minutes=15))
        self.play([self.a, self.b], [self.c, self.d])  # within the window
        self.play([self.a, self.b], [self.c, self.d])  # after the expiry
        recompute_all()
        self.assertEqual(stats.player_counters(self.a)["bounties_survived"], 1)

    def test_totals(self):
        run = wagers.BountySurvival()
        for active, lost in [(True, False)] * 4 + [(True, True), (False, False), (None, True)] + [(True, False)] * 6:
            run.add(active, lost)
        self.assertEqual((run.total, run.streak), (10, 6))
