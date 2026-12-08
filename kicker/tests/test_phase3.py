"""Team generator, seasons and data export."""

import json
from collections import Counter
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.models import Player, Season
from kicker.services import matches as svc
from kicker.services import stats, teams
from kicker.services.rating import DEFAULT_RATING, MU, SIGMA

from .test_api import make_member


class _P:
    """Stand-in player for the pure generator tests."""

    def __init__(self, pk):
        self.pk = pk

    def __repr__(self):
        return f"P{self.pk}"


class TeamGeneratorTests(SimpleTestCase):
    def test_win_probability_symmetric(self):
        even = [(MU, SIGMA), (MU, SIGMA)]
        self.assertAlmostEqual(teams.win_probability(even, even), 0.5)
        strong = [(MU + 5, 2), (MU + 5, 2)]
        p = teams.win_probability(strong, even)
        self.assertGreater(p, 0.5)
        self.assertAlmostEqual(p + teams.win_probability(even, strong), 1.0)

    def test_strongest_plays_with_weakest(self):
        players = [_P(i) for i in range(1, 5)]
        skills = {1: (35, 2), 2: (28, 2), 3: (22, 2), 4: (15, 2)}
        best = teams.propose(players, skills)[0]
        self.assertIn({1, 4}, [{p.pk for p in best.blue}, {p.pk for p in best.red}])
        self.assertAlmostEqual(best.p_blue, 0.5, places=6)

    def test_players_with_fewest_games_today_play(self):
        players = [_P(i) for i in range(1, 7)]
        games = Counter({1: 2, 2: 2, 3: 1, 4: 0, 5: 0, 6: 0})
        best = teams.propose(players, {}, games)[0]
        self.assertEqual({p.pk for p in best.players}, {3, 4, 5, 6})

    def test_avoids_repeating_todays_partnerships(self):
        players = [_P(i) for i in range(1, 5)]
        pairs = Counter({frozenset({1, 2}): 1, frozenset({3, 4}): 1})
        best = teams.propose(players, {}, pairs_today=pairs)[0]
        self.assertEqual(best.repeats, 0)

    def test_needs_four_players(self):
        with self.assertRaises(ValueError):
            teams.propose([_P(1), _P(2), _P(3)], {})


class TeamGeneratorViewTests(TestCase):
    """The old team generator address forwards to the matchmaker."""

    def setUp(self):
        self.client.force_login(make_member())
        self.players = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana", "Emil")]

    def test_old_address_redirects(self):
        resp = self.client.get(reverse("kicker:teams"), {"players": [p.pk for p in self.players]})
        self.assertRedirects(resp, reverse("kicker:matchmaker") + "?" + resp.wsgi_request.GET.urlencode(),
                             fetch_redirect_response=False)

    def test_queue_links_to_new_match(self):
        resp = self.client.get(reverse("kicker:matchmaker"), {"players": [p.pk for p in self.players]})
        self.assertEqual(resp.status_code, 200)
        first = resp.context["queue"][0]
        self.assertEqual(len(first["lineup"].ids), 4)
        blue, red = first["blue_players"], first["red_players"]
        link = (
            f"{reverse('kicker:new_match')}?blue_defender={blue[0].pk}&blue_attacker={blue[1].pk}"
            f"&red_defender={red[0].pk}&red_attacker={red[1].pk}"
        )
        self.assertContains(resp, link.replace("&", "&amp;"))
        form = self.client.get(link).context["form"]
        self.assertEqual(form.initial["red_attacker"], str(red[1].pk))

    def test_too_few_players(self):
        resp = self.client.get(reverse("kicker:matchmaker"), {"players": [p.pk for p in self.players[:3]]})
        self.assertContains(resp, "mindestens vier")


class SeasonTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.a, self.b, self.c, self.d = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]
        today = timezone.localdate()
        self.old = Season.objects.create(
            name="Alt", start_date=today - timedelta(days=60), end_date=today - timedelta(days=31), min_matches=1
        )
        self.now = Season.objects.create(
            name="Jetzt", start_date=today - timedelta(days=30), end_date=today + timedelta(days=30), min_matches=1
        )

    def manual(self, blue, red, days_ago):
        return svc.create_manual_match(
            blue=blue, red=red, score_blue=10, score_red=5,
            played_at=timezone.now() - timedelta(days=days_ago), user=self.user,
        )

    def test_overlap_rejected(self):
        clash = Season(name="X", start_date=self.now.end_date, end_date=self.now.end_date + timedelta(days=5))
        with self.assertRaises(ValidationError):
            clash.full_clean()
        with self.assertRaises(ValidationError):
            Season(name="Y", start_date=date(2030, 2, 1), end_date=date(2030, 1, 1)).full_clean()

    def test_season_starts_from_scratch(self):
        for _ in range(3):
            self.manual([self.a, self.b], [self.c, self.d], days_ago=45)
        self.manual([self.c, self.d], [self.a, self.b], days_ago=1)

        season_rows = {r["player"].pk: r for r in stats.season_leaderboard(self.now)}
        self.assertEqual(season_rows[self.c.pk]["matches"], 1)
        self.assertGreater(season_rows[self.c.pk]["rating"], DEFAULT_RATING)
        self.assertLess(season_rows[self.a.pk]["rating"], DEFAULT_RATING)
        # All-time, Anna is still ahead after winning three of four.
        all_time = {r["player"].pk: r["rating"] for r in stats.leaderboard()}
        self.assertGreater(all_time[self.a.pk], all_time[self.c.pk])

    def test_champion_and_pages(self):
        self.manual([self.a, self.b], [self.c, self.d], days_ago=45)
        self.assertIn(stats.season_podium(self.old)[0]["player"], {self.a, self.b})
        self.assertEqual(stats.season_titles(self.a) + stats.season_titles(self.b), [self.old])

        resp = self.client.get(reverse("kicker:leaderboard"))
        self.assertEqual(resp.context["season"], self.now)
        resp = self.client.get(reverse("kicker:leaderboard"), {"saison": "gesamt"})
        self.assertIsNone(resp.context["season"])
        self.assertContains(self.client.get(reverse("kicker:seasons")), "🥇")


class ExportTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.a, self.b, self.c, self.d = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]
        m = svc.create_live_match(
            blue_defender=self.a, blue_attacker=self.b, red_defender=self.c, red_attacker=self.d,
            target_score=10, user=self.user,
        )
        svc.add_goal(m.pk, scorer_id=self.b.pk, shot_type="snake", user=self.user)
        svc.add_goal(m.pk, scorer_id=self.a.pk, shot_type="own", user=self.user)
        svc.add_goal(m.pk, scorer_id=self.a.pk, shot_type="bandino", user=self.user)
        self.match = svc.finish(m.pk)

    def lines(self, kind):
        resp = self.client.get(reverse("kicker:export_file", args=[kind]))
        self.assertEqual(resp["Content-Type"], "text/csv; charset=utf-8")
        text = resp.content.decode("utf-8")
        self.assertTrue(text.startswith("﻿"))
        return [line.split(";") for line in text.lstrip("﻿").splitlines()]

    def test_matches_csv(self):
        header, row = self.lines("spiele")
        self.assertEqual(row[header.index("Weiß vorne")], "Ben")
        self.assertEqual(row[header.index("Tore Weiß")], "2")
        self.assertEqual(row[header.index("Sieger")], "Weiß")
        self.assertTrue(row[header.index("Rating Weiß hinten")].lstrip("-").isdigit())

    def test_goals_csv_running_score(self):
        rows = self.lines("tore")
        header, rows = rows[0], rows[1:]
        self.assertEqual([r[header.index("Spielstand")] for r in rows], ["1:0", "1:1", "2:1"])
        self.assertEqual(rows[1][header.index("Schussart")], "Eigentor")

    def test_full_backup(self):
        resp = self.client.get(reverse("kicker:export_file", args=["komplett"]))
        data = json.loads(resp.content)
        self.assertEqual(len(data["players"]), 4)
        self.assertEqual(len(data["matches"][0]["events"]), 3)

    def test_leaderboard_csv_and_page(self):
        resp = self.client.get(reverse("kicker:leaderboard"), {"format": "csv", "saison": ""})
        self.assertIn("Anna", resp.content.decode())
        self.assertEqual(self.client.get(reverse("kicker:export")).status_code, 200)
