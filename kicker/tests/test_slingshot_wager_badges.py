from datetime import timedelta
from unittest import mock

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from kicker.constants import BLUE, SHOT_RODS, infer_rod
from kicker.gamification import BADGES_BY_KEY, SKILL_KEYS
from kicker.models import CoinTransaction, PlayerBadge, Player
from kicker.services import stats, wagers, wallet
from kicker.services import matches as svc
from kicker.services.lineup import GOAL, Event, GameState, RuleError
from kicker.services.recompute import recompute_all

from .test_api import make_member


class SlingshotRuleTests(SimpleTestCase):
    def test_only_from_the_striker_rod(self):
        self.assertEqual(SHOT_RODS["slingshot"], ("Slingshot", ("striker",)))
        self.assertEqual(infer_rod("slingshot", "attack"), "striker")
        state = GameState(1, 2, 3, 4)
        self.assertEqual(state.apply(Event(kind=GOAL, team=BLUE, scorer=2, shot_type="slingshot", rod="striker")).rod, "striker")
        with self.assertRaises(RuleError):
            state.apply(Event(kind=GOAL, team=BLUE, scorer=1, shot_type="slingshot"))  # defense player
        with self.assertRaises(RuleError):
            state.apply(Event(kind=GOAL, team=BLUE, scorer=2, shot_type="slingshot", rod="midfield"))

    def test_collector_badges(self):
        self.assertIn("slingshot", SKILL_KEYS)
        self.assertEqual(len(SKILL_KEYS), 10)
        self.assertEqual([BADGES_BY_KEY[k].target for k in ("collector_4", "collector_6", "collector")], [4, 6, 10])
        self.assertEqual(BADGES_BY_KEY["collector"].rarity, "rare")


class Base(TestCase):
    def setUp(self):
        self.users = {n: make_member(n) for n in ("anna", "ben", "cem", "dana", "eva")}
        self.a, self.b, self.c, self.d, self.e = [
            Player.objects.create(name=n.capitalize(), user=u) for n, u in self.users.items()
        ]
        for p in (self.a, self.b, self.c, self.d, self.e):
            wallet.book(p, 1000, CoinTransaction.SHOP, "Startguthaben (Test)")

    def badges(self, player):
        return set(PlayerBadge.objects.filter(player=player).values_list("key", flat=True))

    def live(self, goals, blue=None, red=None):
        blue, red = blue or (self.a, self.b), red or (self.c, self.d)
        m = svc.create_live_match(blue_defender=blue[0], blue_attacker=blue[1], red_defender=red[0],
                                  red_attacker=red[1], target_score=len(goals), user=self.users["anna"])
        for scorer, shot in goals:
            svc.add_goal(m.pk, scorer_id=scorer.pk, shot_type=shot, user=self.users["anna"])
        return svc.finish(m.pk)


class CollectorTests(Base):
    def test_four_and_six_kinds(self):
        shots = ["push", "pull", "slingshot", "johnwayne"]
        self.live([(self.b, s) for s in shots])  # Ben attacks: striker shots
        self.assertIn("collector_4", self.badges(self.b))
        self.assertNotIn("collector_6", self.badges(self.b))
        self.live([(self.b, s) for s in ("dribbling", "frontpin")])
        self.assertIn("collector_6", self.badges(self.b))
        self.assertNotIn("collector", self.badges(self.b))
        self.assertEqual(stats.player_counters(self.b)["shot_kinds"], 6)

    def test_allrounder_needs_five_kinds_in_one_match(self):
        self.assertEqual(BADGES_BY_KEY["allrounder"].description, "5 verschiedene Schussarten in einem Spiel.")
        self.live([(self.b, s) for s in ("push", "pull", "slingshot", "johnwayne", "push")])
        self.assertNotIn("allrounder", self.badges(self.b))  # nur 4 verschiedene
        self.live([(self.b, s) for s in ("dribbling", "frontpin")])
        self.assertNotIn("allrounder", self.badges(self.b))  # 6 insgesamt, aber verteilt auf zwei Spiele
        self.live([(self.b, s) for s in ("push", "pull", "slingshot", "johnwayne", "dribbling")])
        self.assertIn("allrounder", self.badges(self.b))


class ChallengeBadgeTests(Base):
    def challenge(self, stake=20):
        c = wagers.create_challenge(self.a, self.b, self.c, self.d, stake)
        for p in (self.b, self.c, self.d):
            c = wagers.accept_challenge(c, p)
        return c

    def test_decided_challenge(self):
        self.challenge(stake=100)
        self.live([(self.c, "other")], blue=(self.c, self.d), red=(self.a, self.b))  # challenged team wins
        for p in (self.c, self.d):
            self.assertTrue({"challenge_first", "challenge_won", "challenge_turned", "challenge_all_in"}
                            <= self.badges(p))
        self.assertIn("challenge_first", self.badges(self.a))
        self.assertNotIn("challenge_won", self.badges(self.a))
        counters = stats.player_counters(self.c)
        self.assertEqual((counters["challenges"], counters["challenges_won"]), (1, 1))

    def test_issued_counts_only_accepted_challenges(self):
        for _ in range(5):
            self.challenge(stake=5)
        wagers.create_challenge(self.a, self.b, self.c, self.d, 5)  # not accepted yet: does not count
        self.assertIn("challenges_issued_5", self.badges(self.a))
        self.assertEqual(stats.player_counters(self.a)["challenges_issued"], 5)

    def test_recompute_is_stable(self):
        self.challenge()
        self.live([(self.a, "other")])
        before = sorted(PlayerBadge.objects.values_list("player_id", "key", "count"))
        recompute_all()
        self.assertEqual(sorted(PlayerBadge.objects.values_list("player_id", "key", "count")), before)


class BountyBadgeTests(Base):
    def test_placed_claimed_and_most_wanted(self):
        wagers.place_bounty(self.e, self.a, 60)
        self.assertIn("bounty_placed", self.badges(self.e))
        self.assertNotIn("most_wanted", self.badges(self.a))
        wagers.place_bounty(self.b, self.a, 40)
        self.assertIn("most_wanted", self.badges(self.a))
        self.live([(self.c, "other")])  # Cem & Dana beat Anna
        self.assertIn("bounty_claimed", self.badges(self.c))
        self.assertIn("bounty_claimed", self.badges(self.d))
        self.assertEqual(stats.player_counters(self.c)["bounties_claimed"], 2)

    def test_escaped(self):
        wagers.place_bounty(self.e, self.a, 20)
        with mock.patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(days=31)):
            wagers.settle()
        self.assertIn("bounty_escaped", self.badges(self.a))
        self.assertEqual(stats.player_counters(self.e)["bounties_placed"], 1)
