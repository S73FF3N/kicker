from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from kicker.models import Player, RatingSnapshot
from kicker.services import matches as svc
from kicker.services.rating import DEFAULT_RATING, margin_factor, recompute_ratings
from kicker.services import stats


class MarginFactorTests(SimpleTestCase):
    def test_values(self):
        self.assertAlmostEqual(margin_factor(10, 9), 0.80)
        self.assertAlmostEqual(margin_factor(10, 5), 1.00)
        self.assertAlmostEqual(margin_factor(10, 0), 1.25)
        self.assertAlmostEqual(margin_factor(6, 4), 0.75 + 0.5 / 3)


class RatingTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("admin")
        self.p = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]

    def manual(self, blue, red, sb, sr, minutes_ago=0):
        return svc.create_manual_match(
            blue=blue, red=red, score_blue=sb, score_red=sr,
            played_at=timezone.now() - timedelta(minutes=minutes_ago), user=self.user,
        )

    def test_default_rating_is_1000(self):
        self.assertEqual(DEFAULT_RATING, 1000)

    def test_winners_gain_losers_lose(self):
        a, b, c, d = self.p
        match = self.manual([a, b], [c, d], 10, 4)
        changes = stats.rating_changes(match)
        self.assertGreater(changes[a.pk].delta, 0)
        self.assertGreater(changes[b.pk].delta, 0)
        self.assertLess(changes[c.pk].delta, 0)

    def test_clear_win_moves_more_than_close_win(self):
        a, b, c, d = self.p
        first = self.manual([a, b], [c, d], 10, 0)
        clear = stats.rating_changes(first)[a.pk].delta
        svc.delete_match(first)
        close = stats.rating_changes(self.manual([a, b], [c, d], 10, 9))[a.pk].delta
        self.assertGreater(clear, close)

    def test_recompute_is_deterministic_and_chronological(self):
        a, b, c, d = self.p
        self.manual([a, b], [c, d], 10, 5, minutes_ago=30)
        self.manual([a, c], [b, d], 10, 8, minutes_ago=10)
        before = list(RatingSnapshot.objects.values_list("player", "rating", "delta"))
        recompute_ratings()
        after = list(RatingSnapshot.objects.values_list("player", "rating", "delta"))
        self.assertEqual(before, after)
        self.assertEqual(len(after), 8)

    def test_deleting_match_recomputes(self):
        a, b, c, d = self.p
        m = self.manual([a, b], [c, d], 10, 5)
        svc.delete_match(m)
        self.assertFalse(RatingSnapshot.objects.exists())

    def test_leaderboard(self):
        a, b, c, d = self.p
        self.manual([a, b], [c, d], 10, 5)
        rows = stats.leaderboard()
        self.assertEqual(len(rows), 4)
        self.assertIn(rows[0]["player"], (a, b))
        self.assertTrue(all(r["provisional"] for r in rows))
        self.assertEqual(rows[0]["win_rate"], 100)
