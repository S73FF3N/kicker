from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from kicker.models import Player

from .test_api import make_member


class ProfileEditTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.me = Player.objects.create(name="Anna Schmidt", user=self.user)
        Player.objects.create(name="Ben", nickname="Bomber")
        self.url = reverse("kicker:profile_edit")

    def test_own_profile_shows_edit_link(self):
        self.assertContains(self.client.get(self.me.get_absolute_url()), self.url)
        other = Player.objects.get(name="Ben")
        self.assertNotContains(self.client.get(other.get_absolute_url()), self.url)

    def test_change_nickname(self):
        resp = self.client.post(self.url, {"name": "Anna Schmidt", "nickname": "  Die Wand "})
        self.assertRedirects(resp, self.me.get_absolute_url())
        self.me.refresh_from_db()
        self.assertEqual(self.me.nickname, "Die Wand")
        self.assertEqual(self.me.display_name, "Die Wand")

    def test_clear_nickname(self):
        self.me.nickname = "Wand"
        self.me.save()
        self.client.post(self.url, {"name": "Anna Schmidt", "nickname": ""})
        self.me.refresh_from_db()
        self.assertEqual(self.me.display_name, "Anna Schmidt")

    def test_nickname_must_be_unique(self):
        for taken in ("bomber", "Ben"):
            resp = self.client.post(self.url, {"name": "Anna Schmidt", "nickname": taken})
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "schon jemand anderes")
        self.me.refresh_from_db()
        self.assertEqual(self.me.nickname, "")

    def test_name_must_be_unique(self):
        resp = self.client.post(self.url, {"name": "Bomber", "nickname": ""})
        self.assertContains(resp, "schon jemand anderes")

    def test_keeping_own_values_is_fine(self):
        resp = self.client.post(self.url, {"name": "anna schmidt", "nickname": "Anna Schmidt"})
        self.assertEqual(resp.status_code, 302)

    def test_without_player_redirects_to_claim(self):
        user = make_member("neu")
        self.client.force_login(user)
        self.assertRedirects(self.client.get(self.url), reverse("kicker:claim"))

    def test_requires_permission(self):
        self.client.force_login(get_user_model().objects.create_user("x"))
        self.assertEqual(self.client.get(self.url).status_code, 403)
