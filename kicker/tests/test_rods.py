"""Rods (goalkeeper, defender, midfield, striker) and the block shot."""

import json
from importlib import import_module

from django.apps import apps as django_apps
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from kicker.constants import ATTACK, BLUE, DEFENSE, RED, SHOT_RODS, SHOT_TYPES, infer_rod, rods_of
from kicker.models import MatchEvent, Player, PlayerBadge
from kicker.services import matches as svc
from kicker.services import stats
from kicker.services.lineup import GOAL, Event, GameState, RuleError

from .test_api import make_member

LINEUP = (1, 2, 3, 4)  # white: 1 defense, 2 attack - black: 3 defense, 4 attack


def goal(team, scorer, shot="other", rod=None):
    return Event(kind=GOAL, team=team, scorer=scorer, shot_type=shot, rod=rod)


class RodRuleTests(SimpleTestCase):
    def test_rods_belong_to_positions(self):
        self.assertEqual(rods_of(DEFENSE), ["goalie", "defender"])
        self.assertEqual(rods_of(ATTACK), ["midfield", "striker"])

    def test_block_is_an_attack_shot(self):
        self.assertEqual(SHOT_TYPES["block"][1], (ATTACK,))
        self.assertEqual(SHOT_RODS["block"][1], ("midfield", "striker"))

    def test_goal_from_rod_is_recorded(self):
        state = GameState(*LINEUP)
        self.assertEqual(state.apply(goal(BLUE, 1, "push", "goalie")).rod, "goalie")
        self.assertEqual(state.apply(goal(BLUE, 2, "block", "midfield")).rod, "midfield")
        self.assertEqual(state.apply(goal(BLUE, 1, "snake", "goalie")).rod, "goalie")
        self.assertEqual(state.apply(goal(BLUE, 1, "snake", "defender")).rod, "defender")

    def test_rod_must_match_position(self):
        state = GameState(*LINEUP)
        with self.assertRaises(RuleError):
            state.apply(goal(BLUE, 1, "other", "striker"))  # defense player at the striker rod
        with self.assertRaises(RuleError):
            state.apply(goal(BLUE, 2, "other", "goalie"))

    def test_shot_must_be_possible_from_rod(self):
        state = GameState(*LINEUP)
        with self.assertRaises(RuleError):
            state.apply(goal(BLUE, 2, "snake", "midfield"))  # no snake from midfield
        with self.assertRaises(RuleError):
            state.apply(goal(BLUE, 2, "push", "midfield"))
        with self.assertRaises(RuleError):
            state.apply(goal(BLUE, 1, "block", "defender"))  # block is an attack shot

    def test_rods_follow_the_swap(self):
        state = GameState(*LINEUP)
        for _ in range(5):
            state.apply(goal(BLUE, 2, "other", "striker"))
        # Player 2 now plays defense and may score with the goalkeeper.
        self.assertEqual(state.apply(goal(BLUE, 2, "other", "goalie")).position, DEFENSE)

    def test_goal_without_rod_still_allowed(self):
        state = GameState(*LINEUP)
        record = state.apply(goal(BLUE, 1, "bandino"))
        self.assertIsNone(record.rod)

    def test_infer_rod(self):
        self.assertEqual(infer_rod("snake", ATTACK), "striker")
        self.assertEqual(infer_rod("push", ATTACK), "striker")
        self.assertIsNone(infer_rod("push", DEFENSE))  # goalkeeper or defender
        self.assertIsNone(infer_rod("block", ATTACK))  # midfield or striker


class RodMatchTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.a, self.b, self.c, self.d = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]
        self.a.user = self.user
        self.a.save()
        self.match = svc.create_live_match(
            blue_defender=self.a, blue_attacker=self.b, red_defender=self.c, red_attacker=self.d,
            target_score=10, user=self.user,
        )

    def api_goal(self, scorer, shot, rod=None):
        body = {"scorer": scorer.pk, "shot_type": shot}
        if rod is not None:
            body["rod"] = rod
        url = reverse("kicker:api_goal", args=[self.match.pk])
        return self.client.post(url, json.dumps(body), content_type="application/json")

    def goal(self, scorer, shot="other", rod=None):
        svc.add_goal(self.match.pk, scorer_id=scorer.pk, shot_type=shot, rod=rod, user=self.user)

    def finish(self):
        svc.finish(self.match.pk)

    def badges(self, player):
        return set(PlayerBadge.objects.filter(player=player).values_list("key", flat=True))

    def test_api_stores_rod_and_state_lists_rods(self):
        data = self.api_goal(self.b, "block", "midfield").json()
        self.assertEqual(data["events"][0]["rod"], "midfield")
        self.assertEqual(data["events"][0]["position_label"], "Mittelfeld")
        self.assertEqual([r["key"] for r in data["rods"]], ["goalie", "defender", "midfield", "striker"])
        block = next(s for s in data["shot_types"] if s["key"] == "block")
        self.assertEqual(block["rods"], ["midfield", "striker"])
        self.assertEqual(MatchEvent.objects.get().scorer_rod, "midfield")

    def test_api_rejects_wrong_rod(self):
        resp = self.api_goal(self.b, "other", "goalie")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Stange", resp.json()["error"])
        self.assertEqual(self.api_goal(self.a, "block", "defender").status_code, 400)

    def test_rod_inferred_when_unique(self):
        self.api_goal(self.b, "snake")
        self.assertEqual(MatchEvent.objects.get().scorer_rod, "striker")

    def test_rod_left_empty_when_ambiguous(self):
        self.api_goal(self.a, "push")
        self.assertEqual(MatchEvent.objects.get().scorer_rod, "")

    def test_rod_badges(self):
        # Anna: 2 goalkeeper goals; Ben: 3 blocks from midfield, then 5 striker
        # goals ... and after the swap goals from the back: full width for Ben.
        self.goal(self.a, "push", "goalie")
        self.goal(self.a, "other", "goalie")
        for _ in range(3):
            self.goal(self.b, "block", "midfield")  # 5th white goal -> swap
        self.goal(self.b, "other", "goalie")  # Ben now plays defense
        self.goal(self.b, "bandino", "defender")
        self.goal(self.a, "snake", "striker")  # Anna now attacks
        self.goal(self.a, "other", "striker")
        self.goal(self.a, "other", "striker")
        self.finish()
        anna, ben = self.badges(self.a), self.badges(self.b)
        self.assertTrue({"goalie_goal", "goalie_double", "double_role"} <= anna)
        self.assertTrue({"block_debut", "block_wall", "midfield_motor", "double_role"} <= ben)
        self.assertNotIn("full_width", ben)  # no striker goal yet
        self.assertNotIn("striker_5", anna)  # only 3 striker goals

    def test_full_width_and_striker(self):
        self.goal(self.a, "other", "goalie")
        self.goal(self.a, "other", "defender")
        for _ in range(3):
            self.goal(self.b, "other", "striker")  # -> swap
        self.goal(self.a, "other", "midfield")
        for _ in range(4):
            self.goal(self.a, "other", "striker")  # 10:0
        self.finish()
        anna = self.badges(self.a)
        self.assertTrue({"full_width", "all_rods", "double_role"} <= anna, anna)
        self.assertNotIn("striker_5", anna)  # only 4 striker goals

    def test_striker_5(self):
        for _ in range(5):
            self.goal(self.b, "other", "striker")
        self.finish()
        self.assertIn("striker_5", self.badges(self.b))

    def test_rod_crowns_and_profile(self):
        for _ in range(3):
            self.goal(self.a, "other", "goalie")
        for _ in range(7):
            self.goal(self.b, "block", "midfield")  # 5th white goal swaps; Ben then defends
            if MatchEvent.objects.count() == 4:
                break
        self.finish()
        crowns = stats.crowns()
        self.assertEqual(crowns["goalie"]["player"], self.a)
        self.assertEqual(crowns["goalie"]["name"], "Torwart-Krone")
        self.assertEqual(crowns["goalie"]["kind"], "rod")
        resp = self.client.get(reverse("kicker:player", args=[self.a.pk]))
        self.assertContains(resp, "Stangen")
        self.assertContains(resp, "Lieblingsstange: Torwart")
        self.assertContains(resp, "Torwart-Krone")

    def test_export_contains_rod(self):
        self.goal(self.b, "block", "midfield")
        from kicker.services.export import full_backup

        events = [e for m in full_backup()["matches"] for e in m.get("events", [])]
        self.assertEqual(events[0]["scorer_rod"], "midfield")


class BackfillTests(TestCase):
    def test_backfill_infers_unique_rods(self):
        user = make_member()
        a, b, c, d = [Player.objects.create(name=n) for n in "ABCD"]
        m = svc.create_live_match(
            blue_defender=a, blue_attacker=b, red_defender=c, red_attacker=d, target_score=10, user=user
        )
        rows = [("snake", "attack", b), ("push", "attack", b), ("push", "defense", a), ("block", "attack", b)]
        for seq, (shot, pos, scorer) in enumerate(rows, start=1):
            MatchEvent.objects.create(
                match=m, seq=seq, kind="goal", team="blue", scorer=scorer, shot_type=shot, scorer_position=pos
            )
        migration = import_module("kicker.migrations.0005_rods_and_block")
        migration.backfill_rods(django_apps, None)
        rods = list(MatchEvent.objects.order_by("seq").values_list("scorer_rod", flat=True))
        self.assertEqual(rods, ["striker", "striker", "", ""])
