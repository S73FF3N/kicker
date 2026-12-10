from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.models import Player, RatingOrigin, RatingSnapshot
from kicker.services import explain
from kicker.services import matches as svc
from kicker.services.rating import MU, SIGMA

from .test_api import make_member


class BreakdownTests(TestCase):
    def test_parts_add_up_and_new_players_gain_certainty(self):
        p_blue, result = explain.simulate({}, [1, 2], [3, 4], 10, 6)
        self.assertAlmostEqual(p_blue, 0.5, places=3)
        for b in result.values():
            self.assertEqual(b.result + b.margin + b.certainty, b.delta)
            self.assertGreater(b.certainty, 0)
            self.assertTrue(b.first_match)
        self.assertGreater(result[1].delta, 0)
        self.assertEqual(result[1].reason, "Sieg im ausgeglichenen Spiel")

    def test_margin_part_sign(self):
        _, close = explain.simulate({}, [1, 2], [3, 4], 10, 9)
        _, clear = explain.simulate({}, [1, 2], [3, 4], 10, 0)
        self.assertLess(close[1].margin, 0)
        self.assertGreater(clear[1].margin, 0)
        self.assertEqual(close[3].reason, "Knappe Niederlage im ausgeglichenen Spiel")
        self.assertEqual(clear[1].reason, "Klarer Sieg im ausgeglichenen Spiel")

    def test_spread(self):
        s = explain.spread(MU, SIGMA)
        self.assertEqual((s.rating, s.deduction, s.estimate, s.certainty), (1000, 1000, 2000, 0))

    def test_stakes(self):
        table = explain.stakes({}, [1, 2], [3, 4])
        win, loss = table[1]
        self.assertGreater(win, 0)
        self.assertLess(loss, win)


class RatingExplainPagesTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.a, self.b, self.c, self.d = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]
        self.a.user = self.user
        self.a.save()

    def manual(self, sb, sr, minutes_ago=0, blue=None, red=None):
        return svc.create_manual_match(
            blue=blue or [self.a, self.b], red=red or [self.c, self.d], score_blue=sb, score_red=sr,
            played_at=timezone.now() - timedelta(minutes=minutes_ago), user=self.user,
        )

    def test_history_matches_snapshots(self):
        self.manual(10, 4, 30)
        self.manual(7, 10, 20)
        m3 = self.manual(10, 9, 10)
        rows = explain.player_history(self.a)
        self.assertEqual([m.pk for m, _ in rows][0], m3.pk)
        for m, b in rows:
            snap = RatingSnapshot.objects.get(player=self.a, match=m)
            self.assertEqual((b.delta, b.after), (snap.delta, snap.rating))
        self.assertEqual(explain.match_breakdowns(m3)[self.a.pk].delta, rows[0][1].delta)

    def test_match_page_shows_breakdown(self):
        m = self.manual(10, 4)
        resp = self.client.get(reverse("kicker:match", args=[m.pk]))
        self.assertContains(resp, "Wie kam die Ratingänderung zustande?")
        self.assertContains(resp, "Erstes gewertetes Spiel")
        self.assertNotContains(resp, "Ursprünglich")

    def test_origin_kept_after_earlier_correction(self):
        later = self.manual(10, 8, 10)
        before = RatingSnapshot.objects.get(player=self.a, match=later).delta
        self.manual(0, 10, 60)  # an earlier match is added afterwards: everything is recomputed
        now = RatingSnapshot.objects.get(player=self.a, match=later).delta
        self.assertNotEqual(before, now)
        self.assertEqual(RatingOrigin.objects.get(player=self.a, match=later).delta, before)
        resp = self.client.get(reverse("kicker:match", args=[later.pk]))
        self.assertContains(resp, "Ursprünglich")

    def test_profile_shows_spread_and_log(self):
        self.manual(10, 4)
        resp = self.client.get(self.a.get_absolute_url())
        self.assertContains(resp, "So setzt sich dein Rating zusammen")
        self.assertContains(resp, "Rating-Verlauf im Detail")
        self.assertContains(resp, "geschätzte Stärke")

    def test_help_page_and_calculator(self):
        url = reverse("kicker:rating_help")
        self.assertContains(self.client.get(url), "So funktioniert das Rating")
        resp = self.client.get(url, {"blue_1": self.a.pk, "blue_2": self.b.pk, "red_1": self.c.pk,
                                     "red_2": self.d.pk, "score_blue": 10, "score_red": 3})
        self.assertContains(resp, "Siegchance Weiß vorher 50 %")
        resp = self.client.get(url, {"blue_1": self.a.pk, "blue_2": self.a.pk, "red_1": self.c.pk,
                                     "red_2": self.d.pk, "score_blue": 10, "score_red": 3})
        self.assertContains(resp, "nur einmal ausgewählt")

    def test_stakes_api(self):
        url = reverse("kicker:api_stakes")
        resp = self.client.get(url, {"blue_defender": self.a.pk, "blue_attacker": self.b.pk,
                                     "red_defender": self.c.pk, "red_attacker": self.d.pk, "target_score": 10})
        data = resp.json()
        self.assertEqual(data["p_blue"], 50)
        self.assertEqual(data["example"], "10:5")
        self.assertEqual(len(data["players"]), 4)
        self.assertEqual(self.client.get(url, {"blue_defender": self.a.pk}).status_code, 400)

    def test_live_screen_shows_stakes(self):
        m = svc.create_live_match(blue_defender=self.a, blue_attacker=self.b, red_defender=self.c,
                                  red_attacker=self.d, target_score=10, user=self.user)
        self.assertContains(self.client.get(reverse("kicker:live", args=[m.pk])), "Worum es geht")
