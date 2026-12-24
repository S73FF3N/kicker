import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from kicker.models import Match, MatchEvent, Player, RatingSnapshot


def make_member(username="member", org=None, **extra):
    """A member of ``org`` (noxt! by default), which has the Kickerliga; staff become its admins."""
    from organizations.models import KICKER, Membership, OrgApp

    from kicker.tenancy import default_organization_id

    org_id = getattr(org, "pk", org) or default_organization_id()
    OrgApp.objects.get_or_create(organization_id=org_id, app=KICKER)
    user = get_user_model().objects.create_user(username, password="pw", **extra)
    role = Membership.ADMIN if extra.get("is_staff") else Membership.MEMBER
    Membership.objects.create(user=user, organization_id=org_id, role=role)
    return user


def make_admin(user):
    """Make a member the admin of their organisation (formerly: staff)."""
    from organizations.models import Membership

    Membership.objects.filter(user=user).update(role=Membership.ADMIN)
    return user


class LiveApiTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.a, self.b, self.c, self.d = [Player.objects.create(name=n) for n in "ABCD"]
        resp = self.client.post(
            reverse("kicker:new_match"),
            {
                "blue_defender": self.a.pk, "blue_attacker": self.b.pk,
                "red_defender": self.c.pk, "red_attacker": self.d.pk,
                "target_score": 10,
            },
        )
        self.match = Match.objects.get()
        self.assertRedirects(resp, reverse("kicker:live", args=[self.match.pk]))

    def post(self, action, **body):
        url = reverse(f"kicker:api_{action}", args=[self.match.pk])
        return self.client.post(url, json.dumps(body), content_type="application/json")

    def goal(self, scorer, shot="other", **kw):
        return self.post("goal", scorer=scorer.pk, shot_type=shot, **kw)

    def test_goal_updates_score_and_state(self):
        resp = self.goal(self.b, "snake")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["score"], {"blue": 1, "red": 0})
        self.assertEqual(data["events"][0]["position"], "attack")
        self.match.refresh_from_db()
        self.assertEqual(self.match.score_blue, 1)

    def test_own_goal_credits_opponent(self):
        data = self.goal(self.a, "own").json()
        self.assertEqual(data["score"], {"blue": 0, "red": 1})

    def test_invalid_shot_rejected(self):
        resp = self.goal(self.b, "bandino")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("error", resp.json())
        self.assertFalse(MatchEvent.objects.exists())

    def test_stale_seq_rejected(self):
        self.goal(self.b, seq=0)
        resp = self.goal(self.b, seq=0)  # double tap with outdated state
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(MatchEvent.objects.count(), 1)

    def test_forced_swap_and_voluntary_swap(self):
        for _ in range(5):
            data = self.goal(self.b).json()
        self.assertTrue(data["events"][-1]["forced_swap"])
        self.assertEqual(data["teams"]["blue"]["defender"]["id"], self.b.pk)
        self.goal(self.d)
        data = self.post("swap", team="red").json()
        self.assertTrue(data["teams"]["red"]["swapped"])
        self.assertEqual(data["teams"]["red"]["defender"]["id"], self.d.pk)

    def test_swap_not_allowed_yet(self):
        resp = self.post("swap", team="red")
        self.assertEqual(resp.status_code, 400)

    def test_undo_removes_last_event(self):
        for _ in range(5):
            self.goal(self.b)
        data = self.post("undo").json()
        self.assertEqual(data["score"]["blue"], 4)
        self.assertFalse(data["teams"]["blue"]["swapped"])  # forced swap undone too

    def test_finish_creates_ratings(self):
        for _ in range(10):
            self.goal(self.b)
        resp = self.post("finish")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("redirect", resp.json())
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, Match.FINISHED)
        self.assertEqual(RatingSnapshot.objects.count(), 4)
        # No more goals after finishing.
        self.assertEqual(self.goal(self.b).status_code, 400)

    def test_finish_early_tie_is_not_rated(self):
        self.goal(self.b)
        self.goal(self.d)
        self.post("finish")
        self.match.refresh_from_db()
        self.assertEqual(self.match.status, Match.FINISHED)
        self.assertFalse(RatingSnapshot.objects.exists())

    def test_cannot_finish_without_goals(self):
        self.assertEqual(self.post("finish").status_code, 400)

    def test_abort_deletes_match(self):
        self.goal(self.b)
        resp = self.post("abort")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Match.objects.exists())

    def test_state_endpoint(self):
        resp = self.client.get(reverse("kicker:api_state", args=[self.match.pk]))
        self.assertEqual(resp.json()["version"], "live:0")

    def test_requires_permission(self):
        outsider = get_user_model().objects.create_user("outsider")
        self.client.force_login(outsider)
        self.assertEqual(self.goal(self.b).status_code, 403)
        self.client.logout()
        self.assertEqual(self.goal(self.b).status_code, 401)
