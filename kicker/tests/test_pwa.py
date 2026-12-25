"""The Kickerliga as an installable web app: manifest, service worker, offline page."""

import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class PwaTests(TestCase):
    def test_manifest(self):
        response = self.client.get(reverse("kicker:manifest"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        data = json.loads(response.content)
        self.assertEqual(data["name"], "Kickerliga")
        self.assertEqual(data["start_url"], reverse("kicker:dashboard"))
        self.assertEqual(data["scope"], reverse("kicker:dashboard"))
        self.assertEqual(data["display"], "standalone")
        sizes = {icon["sizes"] for icon in data["icons"]}
        self.assertTrue({"192x192", "512x512"} <= sizes)
        self.assertTrue(any(icon.get("purpose") == "maskable" for icon in data["icons"]))
        for icon in data["icons"]:
            self.assertTrue(icon["src"].endswith(".png"))

    def test_service_worker(self):
        response = self.client.get(reverse("kicker:service_worker"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/javascript")
        self.assertIn("no-cache", response["Cache-Control"])
        body = response.content.decode()
        self.assertIn(reverse("kicker:offline"), body)
        self.assertIn('request.method !== "GET"', body)  # posts (goals, confirmations) never cached

    def test_offline_page_without_login(self):
        response = self.client.get(reverse("kicker:offline"))
        self.assertContains(response, "Keine Verbindung")
        self.assertNotContains(response, "https://")  # works without a network

    def test_pages_link_the_app(self):
        page = self.client.get(reverse("kicker:login")).content.decode()
        self.assertIn(f'rel="manifest" href="{reverse("kicker:manifest")}"', page)
        self.assertIn("apple-touch-icon", page)
        self.assertIn("kicker/pwa.js", page)
        self.assertIn(f'data-service-worker="{reverse("kicker:service_worker")}"', page)
