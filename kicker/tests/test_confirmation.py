from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.models import Match, Player, RatingSnapshot, XPEntry
from kicker.services import matches as svc
from kicker.services import stats
from kicker.services.lineup import RuleError

from .test_api import make_member


class ConfirmationTests(TestCase):
    def setUp(self):
        self.anna_user = make_member("anna")
        self.cem_user = make_member("cem")
        self.dana_user = make_member("dana")
        self.a = Player.objects.create(name="Anna", user=self.anna_user)
        self.b = Player.objects.create(name="Ben")
        self.c = Player.objects.create(name="Cem", user=self.cem_user)
        self.d = Player.objects.create(name="Dana", user=self.dana_user)

    def enter(self, user=None, blue=None, red=None):
        return svc.create_manual_match(
            blue=blue or [self.a, self.b], red=red or [self.c, self.d], score_blue=10, score_red=4,
            played_at=timezone.now(), user=user or self.anna_user,
        )

    def test_manual_match_waits_for_opponent(self):
        m = self.enter()
        self.assertEqual(m.confirmation, Match.PENDING)
        self.assertFalse(m.is_rated)
        self.assertFalse(RatingSnapshot.objects.exists())
        self.assertFalse(XPEntry.objects.exists())
        self.assertEqual(stats.player_profile(self.a)["match_count"], 0)
        self.assertEqual(stats.leaderboard(), [])

    def test_only_opponents_may_confirm(self):
        m = self.enter()
        self.assertEqual(set(svc.confirmers(m)), {self.c, self.d})
        self.assertFalse(svc.can_confirm(m, self.anna_user))
        self.assertTrue(svc.can_confirm(m, self.cem_user))
        with self.assertRaises(RuleError):
            svc.confirm(m, self.anna_user)

    def test_confirm_makes_match_count(self):
        m = svc.confirm(self.enter(), self.cem_user)
        self.assertEqual(m.confirmation, Match.CONFIRMED)
        self.assertEqual(m.confirmed_by, self.cem_user)
        self.assertEqual(RatingSnapshot.objects.filter(match=m).count(), 4)
        self.assertEqual(XPEntry.objects.filter(match=m).count(), 4)

    def test_confirmed_late_match_is_rated_in_chronological_order(self):
        early = self.enter()
        svc.create_manual_match(
            blue=[self.a, self.b], red=[self.c, self.d], score_blue=10, score_red=4,
            played_at=timezone.now(), user=get_user_model().objects.create_user("outsider"),
        )
        svc.confirm(early, self.dana_user)
        first_snap = RatingSnapshot.objects.filter(player=self.a).order_by("played_at", "id").first()
        self.assertEqual(first_snap.match_id, early.pk)

    def test_no_opponent_account_counts_immediately(self):
        m = self.enter(blue=[self.c, self.d], red=[self.a, self.b], user=self.cem_user)
        # Anna has an account, so she must confirm.
        self.assertEqual(m.confirmation, Match.PENDING)
        e = Player.objects.create(name="Emil")
        f = Player.objects.create(name="Fritz")
        m = self.enter(blue=[self.a, self.b], red=[e, f])
        self.assertEqual(m.confirmation, Match.CONFIRMED)
        self.assertTrue(RatingSnapshot.objects.filter(match=m).exists())

    def test_creator_not_playing_any_participant_confirms(self):
        outsider = get_user_model().objects.create_user("outsider")
        m = self.enter(user=outsider)
        self.assertEqual(set(svc.confirmers(m)), {self.a, self.c, self.d})

    def test_staff_not_playing_needs_no_confirmation(self):
        staff = get_user_model().objects.create_user("admin", is_staff=True)
        self.assertEqual(self.enter(user=staff).confirmation, Match.CONFIRMED)
        self.a.user = staff
        self.a.save()
        self.assertEqual(self.enter(user=staff).confirmation, Match.PENDING)

    def test_dispute_blocks_until_staff_confirms(self):
        m = svc.dispute(self.enter(), self.cem_user, "Es stand 10:8")
        self.assertEqual((m.confirmation, m.dispute_reason), (Match.DISPUTED, "Es stand 10:8"))
        self.assertFalse(svc.can_confirm(m, self.dana_user))
        staff = get_user_model().objects.create_user("admin", is_staff=True)
        svc.confirm(m, staff)
        self.assertTrue(RatingSnapshot.objects.filter(match=m).exists())

    def test_creator_can_withdraw_unconfirmed(self):
        m = self.enter()
        self.assertFalse(svc.can_withdraw(m, self.cem_user))
        svc.withdraw(m, self.anna_user)
        self.assertFalse(Match.objects.exists())
        confirmed = svc.confirm(self.enter(), self.cem_user)
        with self.assertRaises(RuleError):
            svc.withdraw(confirmed, self.anna_user)

    def test_views(self):
        m = self.enter()
        self.client.force_login(self.cem_user)
        resp = self.client.get(reverse("kicker:dashboard"))
        self.assertContains(resp, "Bitte bestätigen")
        resp = self.client.get(reverse("kicker:match", args=[m.pk]))
        self.assertContains(resp, "Wartet auf Bestätigung")
        self.assertContains(resp, "Ergebnis stimmt")
        resp = self.client.post(reverse("kicker:match_dispute", args=[m.pk]), {"reason": "falsch"})
        self.assertRedirects(resp, reverse("kicker:match", args=[m.pk]))
        m.refresh_from_db()
        self.assertEqual(m.confirmation, Match.DISPUTED)
        # Anna may not confirm her own result.
        self.client.force_login(self.anna_user)
        self.client.post(reverse("kicker:match_confirm", args=[m.pk]))
        m.refresh_from_db()
        self.assertEqual(m.confirmation, Match.DISPUTED)
