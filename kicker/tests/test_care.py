from datetime import datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.models import CoinEntry, PlayerBadge, Player, TableCare, XPEntry
from kicker.services import care, coins
from kicker.services import matches as svc
from kicker.services.lineup import RuleError
from kicker.services.recompute import recompute_all

from .test_api import make_member

BERLIN = ZoneInfo("Europe/Berlin")
MONDAY = datetime(2026, 11, 23, 12, 0, tzinfo=BERLIN)  # KW 48
ALL_TASKS = [key for key, _, _ in TableCare.TASKS]


class CareTests(TestCase):
    def setUp(self):
        self.anna_user = make_member("anna")
        self.ben_user = make_member("ben")
        self.a = Player.objects.create(name="Anna", user=self.anna_user)
        self.b = Player.objects.create(name="Ben", user=self.ben_user)
        self.c = Player.objects.create(name="Cem")
        self.d = Player.objects.create(name="Dana")

    def at(self, moment):
        return mock.patch("django.utils.timezone.now", return_value=moment)

    def badges(self, player):
        return set(PlayerBadge.objects.filter(player=player).values_list("key", flat=True))

    def test_week_start_and_label(self):
        c = TableCare.objects.create(player=self.a, done_at=MONDAY + timedelta(days=6, hours=10))  # Sunday night
        self.assertEqual(c.week_start, MONDAY.date())
        self.assertEqual(c.week_label, "KW 48/2026")

    def test_once_per_week_for_the_whole_table(self):
        with self.at(MONDAY):
            care.record(self.a)
            with self.assertRaisesMessage(RuleError, "Anna"):
                care.record(self.b)
        with self.at(MONDAY + timedelta(days=7)):
            care.record(self.b)
        self.assertEqual(TableCare.objects.count(), 2)

    def test_coins_and_badges(self):
        with self.at(MONDAY):
            c = care.record(self.a)
        self.assertEqual(CoinEntry.objects.get(player=self.a, reason="Tischpflege").amount, coins.COIN_TABLE_CARE)
        self.assertIn("care_first", self.badges(self.a))
        pb = PlayerBadge.objects.get(player=self.a, key="care_first")
        self.assertEqual((pb.care, pb.match), (c, None))
        self.assertEqual(XPEntry.objects.get(player=self.a, care=c).xp, 25)
        self.assertTrue(CoinEntry.objects.filter(player=self.a, reason="Badge Hausmeister (neu)").exists())
        self.assertEqual(coins.balance(self.b), 0)

    def test_streak_and_counters(self):
        for week in range(4):
            TableCare.objects.create(player=self.a, done_at=MONDAY + timedelta(weeks=week))
        recompute_all()
        self.assertIn("care_streak", self.badges(self.a))
        self.assertEqual(care.player_counters(self.a), {"cares": 4, "care_streak": 4})
        TableCare.objects.create(player=self.a, done_at=MONDAY + timedelta(weeks=6))
        self.assertEqual(care.player_counters(self.a), {"cares": 5, "care_streak": 1})
        recompute_all()
        self.assertIn("care_5", self.badges(self.a))

    def test_time_and_match_badges(self):
        lost = svc.create_manual_match(blue=[self.a, self.c], red=[self.b, self.d], score_blue=3, score_red=10,
                                       played_at=MONDAY - timedelta(hours=4), user=self.anna_user)
        svc.confirm(lost, self.ben_user)
        TableCare.objects.create(player=self.a, done_at=MONDAY.replace(hour=8, minute=30) + timedelta(hours=0))
        recompute_all()
        self.assertTrue({"early_care", "care_after_loss"} <= self.badges(self.a))
        win = svc.create_manual_match(blue=[self.a, self.c], red=[self.b, self.d], score_blue=10, score_red=3,
                                      played_at=MONDAY + timedelta(hours=2), user=self.anna_user)
        svc.confirm(win, self.ben_user)
        self.assertIn("clean_win", self.badges(self.a))
        self.assertNotIn("clean_win", self.badges(self.c))

    def test_withdraw(self):
        with self.at(MONDAY):
            c = care.record(self.a)
            self.assertFalse(care.can_withdraw(c, self.ben_user))
            care.withdraw(c, self.anna_user)
        self.assertFalse(TableCare.objects.exists())
        self.assertEqual(coins.balance(self.a), 0)
        self.assertNotIn("care_first", self.badges(self.a))

    def test_view(self):
        self.client.force_login(self.anna_user)
        url = reverse("kicker:care")
        self.assertContains(self.client.get(reverse("kicker:dashboard")), "Tischpflege")
        self.assertContains(self.client.get(url), "Tisch gepflegt")
        resp = self.client.post(url, {"action": "done", "task": ALL_TASKS[:3]}, follow=True)
        self.assertContains(resp, "alle vier Aufgaben")
        self.assertFalse(TableCare.objects.exists())
        resp = self.client.post(url, {"action": "done", "task": ALL_TASKS, "note": "Stangen quietschten"}, follow=True)
        self.assertContains(resp, "+20 Kickcoins")
        self.assertContains(resp, "„Stangen quietschten“")
        self.assertContains(resp, "Hausmeister")
        self.assertEqual(TableCare.objects.get().player, self.a)
        self.assertContains(self.client.get(reverse("kicker:dashboard")), "Tisch gepflegt diese Woche von")
        profile = self.client.get(reverse("kicker:player", args=[self.a.pk]))
        self.assertContains(profile, "Tischpflege KW")
        self.client.force_login(self.ben_user)
        resp = self.client.post(url, {"action": "done", "task": ALL_TASKS}, follow=True)
        self.assertContains(resp, "schon gepflegt")
        self.assertEqual(TableCare.objects.count(), 1)
        self.client.post(url, {"action": "withdraw"})
        self.assertEqual(TableCare.objects.count(), 1)
