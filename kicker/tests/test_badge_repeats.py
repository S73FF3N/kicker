"""Repeatable badges: counted per player, shown per match, leaders in the gallery."""

from datetime import timedelta

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.gamification import BADGES_BY_KEY
from kicker.models import PlayerBadge, Player, XPEntry
from kicker.services import matches as svc
from kicker.services import stats

from .test_api import make_member


class RepeatableTests(SimpleTestCase):
    def test_which_badges_repeat(self):
        self.assertTrue(BADGES_BY_KEY["shutout"].repeatable)
        self.assertTrue(BADGES_BY_KEY["match_winner"].repeatable)
        self.assertFalse(BADGES_BY_KEY["matches_10"].repeatable)  # milestone with counter
        self.assertFalse(BADGES_BY_KEY["first_win"].repeatable)
        self.assertFalse(BADGES_BY_KEY["bandino_debut"].repeatable)
        self.assertFalse(BADGES_BY_KEY["number_one"].repeatable)


class RepeatTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.a, self.b, self.c, self.d = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]
        self.a.user = self.user
        self.a.save()

    def manual(self, sb, sr, minutes_ago, blue=None, red=None):
        return svc.create_manual_match(
            blue=blue or [self.a, self.b], red=red or [self.c, self.d], score_blue=sb, score_red=sr,
            played_at=timezone.now() - timedelta(minutes=minutes_ago), user=self.user,
        )

    def test_shutout_counted_and_shown_again(self):
        self.manual(10, 0, 30)
        m2 = self.manual(10, 0, 20)
        badge = PlayerBadge.objects.get(player=self.a, key="shutout")
        self.assertEqual(badge.count, 2)
        self.assertEqual(PlayerBadge.objects.filter(player=self.a, key="first_win").get().count, 1)
        rewards = stats.match_rewards(m2)[self.a.pk]
        repeat = next(a for a in rewards["awards"] if a["badge"].key == "shutout")
        self.assertEqual((repeat["count"], repeat["repeat"]), (2, True))
        self.assertNotIn(BADGES_BY_KEY["shutout"], rewards["badges"])  # not new
        # No extra XP for the repeat
        entry = XPEntry.objects.get(player=self.a, match=m2)
        self.assertEqual(sum(b["xp"] for b in entry.breakdown if b.get("badge") == "shutout"), 0)
        resp = self.client.get(reverse("kicker:match", args=[m2.pk]))
        self.assertContains(resp, "Badges in diesem Spiel")
        self.assertContains(resp, "zum 2. Mal")

    def test_double_shift_once_per_day(self):
        for minutes in (50, 40, 30, 20):
            self.manual(10, 5, minutes)
        self.assertEqual(PlayerBadge.objects.get(player=self.a, key="double_shift").count, 1)

    def test_gallery_counts_and_leader(self):
        self.manual(10, 0, 30)
        self.manual(10, 0, 20)
        self.manual(10, 0, 10, blue=[self.c, self.b], red=[self.a, self.d])  # Ben 3x, Cem 1x
        gallery = stats.badge_gallery(self.a)
        items = {i["badge"].key: i for c in gallery["categories"] for i in c["items"]}
        self.assertEqual(items["shutout"]["count"], 2)
        self.assertEqual(items["shutout"]["leaders"], {"names": ["Ben"], "count": 3})
        self.assertIsNone(items["under_the_table"]["leaders"])  # private badge: no leader shown
        resp = self.client.get(reverse("kicker:badges"))
        self.assertContains(resp, "Am häufigsten: Ben (3×)")
        self.assertContains(resp, "2×")
        resp = self.client.get(reverse("kicker:player", args=[self.a.pk]))
        self.assertContains(resp, "k-badge-count")

    def test_leader_only_for_repeatable_and_shortened(self):
        self.manual(10, 0, 30)
        items = {i["badge"].key: i for c in stats.badge_gallery(self.a)["categories"] for i in c["items"]}
        self.assertIsNone(items["first_win"]["leaders"])
        self.assertEqual(
            stats._leader_text({"names": ["A", "B", "C", "D", "E"], "count": 2}),
            "Am häufigsten: A, B, C und 2 weitere (2×)",
        )
