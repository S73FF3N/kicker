"""Matchmaker, forecasts, head starts, pairing matrix and the new badges."""

from datetime import timedelta

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.models import Forecast, Match, PlayerBadge, Player, RatingSnapshot
from kicker.services import forecast
from kicker.services import matches as svc
from kicker.services import matchmaker as mm
from kicker.services.lineup import GOAL, Event, GameState, RuleError, replay

from .test_api import make_member


class ForecastMathTests(SimpleTestCase):
    def test_even_match(self):
        self.assertAlmostEqual(forecast.goal_probability(0.5), 0.5, places=4)
        blue, red = forecast.expected_score(0.5)
        self.assertEqual(blue, 10)
        self.assertTrue(6 < red < 9)

    def test_favourite(self):
        q = forecast.goal_probability(0.8)
        self.assertAlmostEqual(forecast.race(q, 10, 10), 0.8, places=4)
        self.assertEqual(forecast.format_score(forecast.expected_score(0.8)), "10:6")
        self.assertEqual(forecast.format_score(forecast.expected_score(0.2))[-2:], "10")

    def test_head_start(self):
        self.assertIsNone(forecast.suggest_head_start(0.6))
        hs = forecast.suggest_head_start(0.85)
        self.assertEqual(hs["team"], "red")
        self.assertTrue(1 <= hs["goals"] <= 4)
        self.assertLess(abs(hs["p_blue"] - 0.5), 0.15)
        self.assertEqual(forecast.suggest_head_start(0.15)["team"], "blue")


class HeadStartEngineTests(SimpleTestCase):
    def test_starts_with_head_start_and_swaps_on_scoreboard(self):
        state = replay((1, 2, 3, 4), [Event(kind=GOAL, team="red", scorer=4, shot_type="other")] * 3,
                       head_start=(0, 2))
        self.assertEqual(state.score, {"blue": 0, "red": 5})
        self.assertTrue(state.teams["red"].swapped)

    def test_limits(self):
        with self.assertRaises(RuleError):
            GameState(1, 2, 3, 4, head_start=(0, 5))
        with self.assertRaises(RuleError):
            GameState(1, 2, 3, 4, target=3, head_start=(3, 0))


class MatchmakerTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        names = ("Anna", "Ben", "Cem", "Dana", "Emil", "Fiona")
        self.p = {n: Player.objects.create(name=n) for n in names}
        self.p["Anna"].user = self.user
        self.p["Anna"].save()
        self.minutes = 600

    def manual(self, blue, red, sb=10, sr=5):
        self.minutes -= 10
        return svc.create_manual_match(
            blue=[self.p[n] for n in blue], red=[self.p[n] for n in red], score_blue=sb, score_red=sr,
            played_at=timezone.now() - timedelta(minutes=self.minutes), user=self.user,
        )

    def test_forecast_stored_and_check_on_result_page(self):
        for _ in range(4):
            self.manual(("Anna", "Ben"), ("Cem", "Dana"))
        upset = self.manual(("Anna", "Ben"), ("Cem", "Dana"), 3, 10)
        f = Forecast.objects.get(match=upset)
        self.assertGreater(f.p_blue, 0.7)
        check = forecast.match_check(upset)
        self.assertEqual(check["verdict"], "Überraschung des Monats")
        self.assertIn("upset", set(PlayerBadge.objects.filter(player=self.p["Cem"]).values_list("key", flat=True)))
        resp = self.client.get(reverse("kicker:match", args=[upset.pk]))
        self.assertContains(resp, "Prognose-Check")
        self.assertContains(resp, "Überraschung des Monats")
        resp = self.client.get(reverse("kicker:forecasts"))
        self.assertContains(resp, "Trefferquote nach Siegchance")
        self.assertEqual(forecast.overview()["stats"]["count"], 5)

    def test_head_start_match_not_rated(self):
        m = svc.create_live_match(
            blue_defender=self.p["Anna"], blue_attacker=self.p["Ben"], red_defender=self.p["Cem"],
            red_attacker=self.p["Dana"], target_score=10, user=self.user, head_start_red=2,
        )
        self.assertEqual((m.score_blue, m.score_red), (0, 2))
        for _ in range(8):
            svc.add_goal(m.pk, scorer_id=self.p["Dana"].pk, shot_type="other", user=self.user)
        m = svc.finish(m.pk)
        self.assertEqual(m.score_red, 10)
        self.assertFalse(RatingSnapshot.objects.filter(match=m).exists())
        self.assertFalse(Forecast.objects.filter(match=m).exists())
        self.assertTrue(m.xp_entries.exists())
        resp = self.client.get(reverse("kicker:match", args=[m.pk]))
        self.assertContains(resp, "zählt nur für XP und Badges")

    def test_new_match_form_takes_head_start(self):
        url = reverse("kicker:new_match") + "?head_start_red=2"
        self.assertEqual(self.client.get(url).context["form"].initial["head_start_red"], "2")
        data = {"blue_defender": self.p["Anna"].pk, "blue_attacker": self.p["Ben"].pk,
                "red_defender": self.p["Cem"].pk, "red_attacker": self.p["Dana"].pk,
                "target_score": 10, "head_start_blue": 1, "head_start_red": 2}
        resp = self.client.post(reverse("kicker:new_match"), data)
        self.assertContains(resp, "Nur ein Team")
        data["head_start_blue"] = 0
        resp = self.client.post(reverse("kicker:new_match"), data)
        m = Match.objects.get(status=Match.LIVE)
        self.assertEqual(m.head_start_red, 2)

    def test_first_contact_and_family(self):
        self.manual(("Anna", "Ben"), ("Cem", "Dana"))
        self.manual(("Anna", "Ben"), ("Cem", "Dana"))
        badge = PlayerBadge.objects.get(player=self.p["Anna"], key="first_contact")
        self.assertEqual(badge.count, 1)  # Ben only
        self.manual(("Anna", "Cem"), ("Ben", "Dana"))
        self.manual(("Anna", "Dana"), ("Ben", "Cem"))
        self.assertEqual(PlayerBadge.objects.get(player=self.p["Anna"], key="first_contact").count, 3)
        # Emil and Fiona never played: family = Ben, Cem, Dana (< 4) -> no badge yet
        self.assertFalse(PlayerBadge.objects.filter(key="full_house").exists())
        self.manual(("Anna", "Emil"), ("Ben", "Fiona"))
        self.manual(("Anna", "Fiona"), ("Ben", "Emil"))
        self.assertTrue(PlayerBadge.objects.filter(player=self.p["Anna"], key="full_house").exists())

    def test_pairing_matrix_page(self):
        self.manual(("Anna", "Ben"), ("Cem", "Dana"))
        data = mm.pairing_matrix(self.p["Anna"])
        self.assertEqual(data["mine"]["done"], 1)
        self.assertEqual(data["mine"]["total"], 3)
        self.assertEqual(len(data["gaps"]), 4)  # 6 pairs - 2 played
        resp = self.client.get(reverse("kicker:pairings"))
        self.assertContains(resp, "Deine Sammel-Challenge")
        self.assertContains(resp, "Anna + Cem")

    def test_analysis_of_four(self):
        for _ in range(6):
            self.manual(("Anna", "Ben"), ("Cem", "Dana"))
        ctx = mm.load_context()
        ids = [self.p[n].pk for n in ("Anna", "Ben", "Cem", "Dana")]
        analysis = mm.analyse(ctx, ids)
        self.assertEqual(len(analysis), 3)
        best = analysis[0]
        self.assertTrue(best["recommended"])
        self.assertLessEqual(best["lineup"].imbalance, min(a["lineup"].imbalance for a in analysis) + 1e-9)
        # Splitting Anna and Ben is fairer and gives a new pairing
        self.assertNotIn({best["lineup"].blue[0], best["lineup"].blue[1]}, [{ids[0], ids[1]}, {ids[2], ids[3]}])
        keys = {b["badge"].key for b in best["badges"]}
        self.assertIn("first_contact", keys)
        self.assertEqual(len(best["impact"][0]["rows"]), 4)
        old_split = next(a for a in analysis if set(a["lineup"].blue) in ({ids[0], ids[1]}, {ids[2], ids[3]}))
        self.assertIsNotNone(old_split["head_start"])  # Anna+Ben won 6 times: unbalanced

    def test_matchmaker_page_four_players(self):
        self.manual(("Anna", "Ben"), ("Cem", "Dana"))
        ids = [self.p[n].pk for n in ("Anna", "Ben", "Cem", "Dana")]
        resp = self.client.get(reverse("kicker:matchmaker"), {"players": ids, "mode": "variety"})
        self.assertContains(resp, "Empfehlung · Abwechslung")
        self.assertContains(resp, "Auswirkungen auf die Rangliste")
        self.assertContains(resp, "Nur in dieser Aufstellung möglich")
        self.assertContains(resp, "Mit dieser Aufstellung starten")

    def test_queue_everybody_plays(self):
        ctx = mm.load_context()
        ids = [p.pk for p in self.p.values()]
        queue, sitting = mm.plan_queue(ctx, ids)
        self.assertEqual(len(queue), 3)
        plays = [sum(pid in lu.ids for lu in queue) for pid in ids]
        self.assertEqual(sum(plays), 12)
        self.assertLessEqual(max(plays) - min(plays), 1)
        self.assertEqual([len(s) for s in sitting], [2, 2, 2])

    def test_proof_mode_and_tailwind(self):
        # Ben always plays with strong Anna and wins; Anna also wins with others.
        for _ in range(4):
            self.manual(("Anna", "Ben"), ("Cem", "Dana"))
            self.manual(("Anna", "Emil"), ("Cem", "Fiona"))
        self.manual(("Anna", "Ben"), ("Emil", "Fiona"))
        ctx = mm.load_context()
        ben = self.p["Ben"].pk
        tw = ctx.tailwind[ben]
        self.assertGreater(tw.points, 0)
        self.assertEqual(tw.top_partner[0], self.p["Anna"].pk)
        self.assertIn(ben, [pid for pid, _ in mm.proof_candidates(ctx)])
        four = [self.p[n].pk for n in ("Anna", "Ben", "Cem", "Dana")]
        best = mm.best_lineups(ctx, four, "proof")[0]
        self.assertNotIn({self.p["Anna"].pk, ben}, [set(best.blue), set(best.red)])
        self.assertTrue(any("Ben" in r for r in best.reasons))
        # Tailwind only on the own profile
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("kicker:player", args=[self.p["Anna"].pk])), "Rückenwind")
        self.assertNotContains(self.client.get(reverse("kicker:player", args=[ben])), "Rückenwind")
        suggestion = mm.proof_suggestion()
        self.assertIsNotNone(suggestion)
        self.assertContains(self.client.get(reverse("kicker:dashboard")), "Bewährungsprobe")
