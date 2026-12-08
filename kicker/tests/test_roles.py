"""Defense/attack phases, profile card, rankings and the position badges."""

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from kicker.constants import ATTACK, BLUE, DEFENSE, RED
from kicker.models import PlayerBadge, Player
from kicker.services import matches as svc
from kicker.services import roles
from kicker.services.lineup import GOAL, SWAP, Event

from .test_api import make_member

LINEUP = (1, 2, 3, 4)  # white: 1 defense, 2 attack - black: 3 defense, 4 attack


def goal(team, scorer, shot="other"):
    return Event(kind=GOAL, team=team, scorer=scorer, shot_type=shot)


def by_player(phases):
    out = {}
    for p in phases:
        out.setdefault(p.player, []).append(p)
    return out


class PhaseTests(SimpleTestCase):
    def setUp(self):
        events = [goal(BLUE, 2)] * 3 + [goal(RED, 3), goal(BLUE, 4, "own"), goal(BLUE, 1)]  # 5:1, white swaps
        events += [goal(RED, 4), goal(RED, 4), goal(BLUE, 2)]  # 6:3
        self.phases = by_player(roles.match_phases(1, LINEUP, events))

    def test_phases_split_at_swap(self):
        first, second = self.phases[1]
        self.assertEqual((first.position, first.goals_for, first.goals_against), (DEFENSE, 5, 1))
        self.assertEqual(first.my_goals, 1)
        self.assertEqual(first.by_opp_defender, 1)  # goal of black's defender
        self.assertEqual((second.position, second.goals_for, second.goals_against), (ATTACK, 1, 2))
        self.assertEqual(second.index, 1)

    def test_conceded_by_whom(self):
        [black_def] = self.phases[3]  # black never swaps
        self.assertEqual((black_def.goals_for, black_def.goals_against), (3, 6))
        self.assertEqual(black_def.own_goals_against, 1)
        self.assertEqual(black_def.by_opp_attacker, 3)  # Ben (2) before the swap
        self.assertEqual(black_def.by_opp_defender, 2)  # Anna before, Ben after the swap
        self.assertEqual(dict(black_def.vs_attacker), {2: [3, 6], 1: [0, 3]})

    def test_voluntary_swap_starts_new_phase(self):
        events = [goal(BLUE, 2)] * 5 + [goal(RED, 4), Event(kind=SWAP, team=RED), goal(RED, 3)]
        phases = by_player(roles.match_phases(1, LINEUP, events))
        self.assertEqual([p.position for p in phases[4]], [ATTACK, DEFENSE])
        self.assertEqual(phases[4][1].my_goals, 0)
        self.assertEqual(phases[3][1].my_goals, 1)

    def test_role_line(self):
        line = roles.role_lines(sum(self.phases.values(), []))[3][DEFENSE].as_dict()
        self.assertEqual(line["for10"], 3.3)
        self.assertEqual(line["against10"], 6.7)
        self.assertEqual(line["by_attacker10"], 3.3)
        self.assertEqual(line["plus_minus"], -3)


class RoleViewTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.a, self.b, self.c, self.d = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]
        self.a.user = self.user
        self.a.save()

    def play(self, goals):
        m = svc.create_live_match(
            blue_defender=self.a, blue_attacker=self.b, red_defender=self.c, red_attacker=self.d,
            target_score=10, user=self.user,
        )
        for scorer, shot in goals:
            svc.add_goal(m.pk, scorer_id=scorer.pk, shot_type=shot, user=self.user)
        return svc.finish(m.pk)

    def badges(self, player):
        return set(PlayerBadge.objects.filter(player=player).values_list("key", flat=True))

    def test_bulwark_and_turnaround(self):
        # 5:0 for white while Anna defends -> bulwark for Anna.
        self.play([(self.b, "other")] * 5 + [(self.d, "other")] * 5 + [(self.a, "other")] * 5)
        self.assertIn("bulwark", self.badges(self.a))
        # Black: before its swap (at 5:5) it trailed 0:5, after the swap it lost 0:5 again -> no turnaround.
        self.assertNotIn("turnaround", self.badges(self.c))

    def test_turnaround(self):
        # White leads 5:0 and swaps; black swaps early at 0:5 and wins its second phase 10:?.
        m = svc.create_live_match(
            blue_defender=self.a, blue_attacker=self.b, red_defender=self.c, red_attacker=self.d,
            target_score=10, user=self.user,
        )
        for _ in range(5):
            svc.add_goal(m.pk, scorer_id=self.b.pk, shot_type="other", user=self.user)
        svc.add_swap(m.pk, team="red", user=self.user)
        for _ in range(10):
            svc.add_goal(m.pk, scorer_id=self.d.pk, shot_type="other", user=self.user)
        svc.finish(m.pk)
        self.assertIn("turnaround", self.badges(self.c))
        self.assertIn("turnaround", self.badges(self.d))

    def test_interceptor_counter(self):
        for _ in range(5):
            self.play([(self.b, "other")] * 10)  # Ben attacks 5 goals, then defends
        counters = roles.player_role_counters(self.b)
        self.assertEqual(counters["intercept_phases"], 5)
        self.assertNotIn("interceptor", self.badges(self.b))
        for _ in range(5):
            self.play([(self.b, "other")] * 10)
        self.assertIn("interceptor", self.badges(self.b))

    def test_profile_card(self):
        for _ in range(3):
            self.play([(self.b, "other")] * 5 + [(self.d, "other")] * 3 + [(self.a, "other")] * 5)
        resp = self.client.get(reverse("kicker:player", args=[self.a.pk]))
        self.assertContains(resp, "Hinten &amp; Vorne")
        self.assertContains(resp, "Beste Rollenverteilung")
        self.assertContains(resp, "Härteste Gegenspieler")
        self.assertContains(resp, "Eher")
        # Another player's profile: no private rival list
        resp = self.client.get(reverse("kicker:player", args=[self.c.pk]))
        self.assertNotContains(resp, "Härteste Gegenspieler")
        roles_data = roles.player_roles(self.a, self.a)
        self.assertEqual(roles_data["role_defense"]["against10"], 0.0)  # Anna defends only during 5:0 phases
        self.assertEqual(roles_data["role_rivals"], [])

    def test_rankings_page(self):
        for _ in range(4):
            self.play([(self.b, "other")] * 5 + [(self.d, "other")] * 3 + [(self.a, "other")] * 5)
        ranking = roles.role_rankings()
        # Anna defended only 4 x 5 = 20 goals: not ranked yet; Ben 4 x 8 = 32.
        self.assertEqual([r["player"] for r in ranking[DEFENSE]["ranked"]][:1], [self.b])
        self.assertIn(self.a, [r["player"] for r in ranking[DEFENSE]["pending"]])
        for _ in range(2):
            self.play([(self.b, "other")] * 5 + [(self.d, "other")] * 3 + [(self.a, "other")] * 5)
        ranking = roles.role_rankings()
        self.assertEqual(ranking[DEFENSE]["ranked"][0]["player"], self.a)
        resp = self.client.get(reverse("kicker:roles"))
        self.assertContains(resp, "Beste Abwehr")
        self.assertContains(resp, "Bester Sturm")
        self.assertContains(resp, "Anna")
        self.assertContains(self.client.get(reverse("kicker:leaderboard")), reverse("kicker:roles"))

    def test_manual_matches_ignored(self):
        from django.utils import timezone

        svc.create_manual_match(blue=[self.a, self.b], red=[self.c, self.d], score_blue=10, score_red=2,
                                played_at=timezone.now(), user=self.user)
        self.assertFalse(roles.player_roles(self.a)["roles_any"])
