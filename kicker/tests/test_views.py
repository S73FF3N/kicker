from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.models import Match, Player
from kicker.services import matches as svc

from .test_api import make_member, make_admin


class ViewTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.players = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]

    def test_pages_render(self):
        a, b, c, d = self.players
        m = svc.create_manual_match(
            blue=[a, b], red=[c, d], score_blue=10, score_red=6, played_at=timezone.now(), user=self.user
        )
        for url in [
            reverse("kicker:dashboard"),
            reverse("kicker:leaderboard"),
            reverse("kicker:matches"),
            reverse("kicker:matches") + f"?spieler={a.pk}",
            reverse("kicker:new_match"),
            reverse("kicker:manual_match"),
            reverse("kicker:match", args=[m.pk]),
            reverse("kicker:player", args=[a.pk]),
            reverse("kicker:claim"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_live_page_renders(self):
        a, b, c, d = self.players
        m = svc.create_live_match(
            blue_defender=a, blue_attacker=b, red_defender=c, red_attacker=d, target_score=10, user=self.user
        )
        resp = self.client.get(reverse("kicker:live", args=[m.pk]))
        self.assertContains(resp, "initial-state")

    def test_manual_match_form(self):
        a, b, c, d = self.players
        resp = self.client.post(
            reverse("kicker:manual_match"),
            {
                "blue_1": a.pk, "blue_2": b.pk, "red_1": c.pk, "red_2": d.pk,
                "score_blue": 7, "score_red": 10,
                "played_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            },
        )
        m = Match.objects.get()
        self.assertRedirects(resp, reverse("kicker:match", args=[m.pk]))
        self.assertEqual(m.winner, "red")

    def test_manual_match_rejects_duplicates_and_ties(self):
        a, b, c, _ = self.players
        resp = self.client.post(
            reverse("kicker:manual_match"),
            {
                "blue_1": a.pk, "blue_2": b.pk, "red_1": c.pk, "red_2": a.pk,
                "score_blue": 5, "score_red": 5,
                "played_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Match.objects.exists())

    def test_claim_creates_player(self):
        self.client.post(reverse("kicker:claim"), {"name": "Neu", "nickname": ""})
        self.assertEqual(Player.objects.get(name="Neu").user, self.user)

    def test_claim_existing_player(self):
        a = self.players[0]
        self.client.post(reverse("kicker:claim"), {"existing": a.pk})
        a.refresh_from_db()
        self.assertEqual(a.user, self.user)

    def test_access_requires_permission(self):
        outsider = get_user_model().objects.create_user("outsider")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(reverse("kicker:dashboard")).status_code, 403)
        self.client.logout()
        resp = self.client.get(reverse("kicker:dashboard"))
        self.assertEqual(resp.status_code, 302)

    def test_only_staff_can_delete(self):
        a, b, c, d = self.players
        m = svc.create_manual_match(
            blue=[a, b], red=[c, d], score_blue=10, score_red=6, played_at=timezone.now(), user=self.user
        )
        self.client.post(reverse("kicker:match_delete", args=[m.pk]))
        self.assertTrue(Match.objects.exists())
        make_admin(self.user)
        self.user.is_staff = True
        self.user.save()
        self.client.post(reverse("kicker:match_delete", args=[m.pk]))
        self.assertFalse(Match.objects.exists())


class LoginTests(TestCase):
    def test_logged_out_lands_on_kicker_login(self):
        resp = self.client.get(reverse("kicker:leaderboard"))
        self.assertRedirects(resp, reverse("kicker:login") + "?next=" + reverse("kicker:leaderboard"))
        page = self.client.get(reverse("kicker:login"))
        self.assertContains(page, "Anmelden")
        self.assertNotContains(page, "navbar")

    def test_login_redirects_to_next_and_ich_button(self):
        user = make_member("anna")  # password "pw"
        resp = self.client.post(
            reverse("kicker:login"), {"username": "anna", "password": "pw", "next": reverse("kicker:badges")}
        )
        self.assertRedirects(resp, reverse("kicker:badges"))
        # Without a player, "Ich" leads to the profile set-up …
        self.assertContains(self.client.get(reverse("kicker:dashboard")), f'href="{reverse("kicker:claim")}"')
        # … with a player, to the own profile, which offers logging out.
        player = Player.objects.create(name="Anna", user=user)
        profile = reverse("kicker:player", args=[player.pk])
        self.assertContains(self.client.get(reverse("kicker:dashboard")), f'href="{profile}"')
        self.assertContains(self.client.get(profile), reverse("kicker:logout"))
        resp = self.client.post(reverse("kicker:logout"))
        self.assertRedirects(resp, reverse("kicker:login"))
        self.assertFalse(self.client.session.get("_auth_user_id"))


class StaticCacheBustingTests(TestCase):
    def test_stylesheet_url_carries_content_hash(self):
        import re

        page = self.client.get(reverse("kicker:login")).content.decode()
        self.assertRegex(page, re.escape("/static/kicker/kicker.css?v=") + r"[0-9a-f]{10}")


class GoogleLoginButtonTests(TestCase):
    def test_no_button_without_allauth(self):
        from django.urls import reverse

        response = self.client.get(reverse("kicker:login"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["google_login_url"], "")
        self.assertNotContains(response, "Mit Google anmelden")
