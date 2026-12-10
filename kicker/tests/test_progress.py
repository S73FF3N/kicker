from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.gamification import (
    BADGES,
    BADGES_BY_KEY,
    XP_FIRST_OF_DAY,
    XP_GOAL,
    XP_MATCH,
    XP_SHUTOUT,
    XP_WIN,
    level_for_xp,
    level_info,
    skill_info,
    title_for_level,
    xp_for_level,
)
from kicker.models import Match, PlayerBadge, Player, XPEntry
from kicker.services import matches as svc
from kicker.services import stats

from .test_api import make_member

BERLIN = ZoneInfo("Europe/Berlin")


class CatalogueTests(SimpleTestCase):
    def test_level_curve(self):
        self.assertEqual(xp_for_level(1), 0)
        self.assertEqual(level_for_xp(0), 1)
        self.assertEqual(level_for_xp(xp_for_level(2) - 1), 1)
        self.assertEqual(level_for_xp(xp_for_level(2)), 2)
        self.assertEqual(level_for_xp(10**9), 50)
        info = level_info(xp_for_level(5) + 10)
        self.assertEqual(info["level"], 5)
        self.assertEqual(info["into_level"], 10)

    def test_titles(self):
        self.assertEqual(title_for_level(1), "Bankwärmer")
        self.assertEqual(title_for_level(7), "Kurbler")
        self.assertEqual(title_for_level(50), "Kickergott")

    def test_skill_tiers(self):
        self.assertEqual(skill_info("snake", 0)["tier"], 0)
        s = skill_info("snake", 7)
        self.assertEqual((s["tier"], s["tier_name"], s["next"]), (1, "Bronze", 20))
        self.assertEqual(skill_info("snake", 100)["tier_name"], "Meister")
        self.assertEqual(skill_info("snake", 100)["radar"], 4)

    def test_badge_keys_unique(self):
        self.assertEqual(len(BADGES), len(BADGES_BY_KEY))
        for b in BADGES:
            self.assertEqual(bool(b.counter), b.target is not None, b.key)


class ProgressTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.a, self.b, self.c, self.d = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]
        self.a.user = self.user
        self.a.save()

    # -- helpers
    def manual(self, sb, sr, when=None, blue=None, red=None):
        return svc.create_manual_match(
            blue=blue or [self.a, self.b], red=red or [self.c, self.d],
            score_blue=sb, score_red=sr, played_at=when or timezone.now(), user=self.user,
        )

    def live(self, goals, swaps_after=None, target=10):
        """``goals``: list of (player, shot). ``swaps_after``: {goal_index: team}."""
        m = svc.create_live_match(
            blue_defender=self.a, blue_attacker=self.b, red_defender=self.c, red_attacker=self.d,
            target_score=target, user=self.user,
        )
        for i, (player, shot) in enumerate(goals):
            svc.add_goal(m.pk, scorer_id=player.pk, shot_type=shot, user=self.user)
            if swaps_after and i in swaps_after:
                svc.add_swap(m.pk, team=swaps_after[i], user=self.user)
        return svc.finish(m.pk)

    def badges(self, player):
        return set(PlayerBadge.objects.filter(player=player).values_list("key", flat=True))

    # -- tests
    def test_xp_for_manual_win(self):
        # Fixed time: a match before 9 am or on Friday evening earns extra badges.
        m = self.manual(10, 4, when=datetime(2026, 11, 25, 12, 0, tzinfo=BERLIN))
        entry = XPEntry.objects.get(player=self.a, match=m)
        base = XP_MATCH + XP_FIRST_OF_DAY + XP_WIN
        badge_xp = sum(BADGES_BY_KEY[k].xp for k in ("first_match", "first_win", "first_contact"))
        self.assertEqual(entry.xp, base + badge_xp)
        loser = XPEntry.objects.get(player=self.c, match=m)
        self.assertEqual(
            loser.xp, XP_MATCH + XP_FIRST_OF_DAY + BADGES_BY_KEY["first_match"].xp + BADGES_BY_KEY["first_contact"].xp
        )

    def test_first_of_day_only_once(self):
        self.manual(10, 4, when=datetime(2026, 11, 25, 12, 0, tzinfo=BERLIN))
        m2 = self.manual(10, 4, when=datetime(2026, 11, 25, 12, 30, tzinfo=BERLIN))
        labels = [b["label"] for b in XPEntry.objects.get(player=self.a, match=m2).breakdown]
        self.assertNotIn("Erstes Spiel des Tages", labels)

    def test_shutout_and_nerves_and_under_the_table(self):
        self.manual(10, 0)
        self.assertIn("shutout", self.badges(self.a))
        self.assertIn("under_the_table", self.badges(self.c))
        entry = XPEntry.objects.get(player=self.a)
        self.assertIn({"label": "Zu-Null-Sieg", "xp": XP_SHUTOUT}, entry.breakdown)
        self.manual(10, 9)
        self.assertIn("nerves", self.badges(self.a))

    def test_streak_badge(self):
        for i in range(3):
            self.manual(10, 5, when=timezone.now() - timedelta(minutes=10 * (3 - i)))
        self.assertIn("streak_3", self.badges(self.a))
        self.assertNotIn("streak_5", self.badges(self.a))

    def test_time_badges(self):
        friday_evening = datetime(2026, 11, 27, 17, 0, tzinfo=BERLIN)
        early = datetime(2026, 11, 25, 8, 30, tzinfo=BERLIN)
        self.manual(10, 5, when=friday_evening)
        self.manual(10, 5, when=early)
        self.assertTrue({"after_work", "early_bird"} <= self.badges(self.a))

    def test_live_badges_and_goal_xp(self):
        # Ben scores 3 snakes in a row (hattrick, snake charmer, specialist),
        # Anna a bandino; blue wins 10:0 with Anna's last goal as the winner.
        goals = [(self.b, "snake")] * 3 + [(self.a, "bandino")] + [(self.b, "push")] * 5 + [(self.b, "pull")]
        m = self.live(goals)
        ben = self.badges(self.b)
        self.assertTrue({"hattrick", "snake_charmer", "specialist", "match_winner", "one_man_show"} <= ben)
        self.assertIn("bandino_debut", self.badges(self.a))
        entry = XPEntry.objects.get(player=self.b, match=m)
        self.assertIn({"label": "9 Tore", "xp": 9 * XP_GOAL}, entry.breakdown)

    def test_comeback_and_swap_master(self):
        # Blue leads 6:1, red swaps early and comes back to win 10:6.
        goals = [(self.b, "other")] * 5 + [(self.d, "other")] + [(self.a, "other")] + [(self.d, "other")] * 9
        m = self.live(goals, swaps_after={5: "red"})
        self.assertEqual(m.winner, "red")
        red = self.badges(self.d)
        self.assertTrue({"comeback", "swap_master", "match_winner"} <= red)

    def test_dam_break(self):
        # Red scores 2 in a row, then blue scores 5 in a row: both blue players get it.
        self.live([(self.d, "other")] * 2 + [(self.b, "other")] * 10)
        self.assertIn("dam_break", self.badges(self.a))
        self.assertIn("dam_break", self.badges(self.b))
        self.assertNotIn("dam_break", self.badges(self.c))

    def test_dam_break_needs_two_conceded_and_five_scored(self):
        # One goal against before the run is not enough.
        self.live([(self.d, "other")] + [(self.b, "other")] * 10)
        self.assertNotIn("dam_break", self.badges(self.a))
        # Two against, but the run stops after four.
        self.live([(self.d, "other")] * 2 + [(self.b, "other")] * 4 + [(self.d, "other")] + [(self.b, "other")] * 6)
        self.assertNotIn("dam_break", self.badges(self.a))

    def test_dam_break_counts_opponent_own_goal(self):
        # The scoreboard counts: red's own goal is the fifth blue goal in a row.
        self.live([(self.d, "other")] * 2 + [(self.b, "other")] * 4 + [(self.c, "own")] + [(self.b, "other")] * 5)
        self.assertIn("dam_break", self.badges(self.a))

    def test_own_goal_unlucky_is_private(self):
        self.live([(self.a, "own")] + [(self.b, "other")] * 10)
        self.assertIn("unlucky", self.badges(self.a))
        visible_to_owner = {b["badge"].key for b in stats.visible_badges(self.a, self.a)}
        visible_to_other = {b["badge"].key for b in stats.visible_badges(self.a, self.b)}
        self.assertIn("unlucky", visible_to_owner)
        self.assertNotIn("unlucky", visible_to_other)

    def test_recompute_after_delete(self):
        m = self.manual(10, 0)
        self.assertIn("shutout", self.badges(self.a))
        svc.delete_match(m)
        self.assertFalse(PlayerBadge.objects.exists())
        self.assertFalse(XPEntry.objects.exists())

    def test_crowns(self):
        self.live([(self.b, "snake")] * 3 + [(self.d, "snake")] * 3 + [(self.b, "push")] * 7)
        crowns = stats.crowns()
        self.assertEqual(crowns["snake"]["player"], self.b)  # reached 3 first
        self.assertEqual(crowns["push"]["count"], 7)
        self.assertNotIn("bandino", crowns)

    def test_number_one_requires_established_rating(self):
        for i in range(7):
            self.manual(10, 5, when=timezone.now() - timedelta(hours=8 - i))
        self.assertNotIn("number_one", self.badges(self.a))
        self.manual(10, 5)
        self.assertIn("number_one", self.badges(self.a) | self.badges(self.b))

    def test_number_one_needs_a_field_of_four(self):
        # Anna and Ben play every match, the opponents take turns: after 8
        # matches only Anna and Ben are established, so nobody is number one yet.
        e, f = Player.objects.create(name="Emil"), Player.objects.create(name="Fiona")
        start = timezone.now() - timedelta(hours=20)
        for i in range(8):
            red = [self.c, self.d] if i % 2 else [e, f]
            self.manual(10, 5, when=start + timedelta(minutes=10 * i), red=red)
        self.assertFalse(PlayerBadge.objects.filter(key="number_one").exists())
        # Cem and Dana catch up to 8 matches: now there are four established players.
        for i in range(4):
            self.manual(10, 5, when=start + timedelta(hours=2, minutes=10 * i))
        self.assertTrue(PlayerBadge.objects.filter(key="number_one").exists())

    def test_badge_progress(self):
        self.manual(10, 5)
        progress = {r["badge"].key: r for r in stats.badge_progress(self.a)}
        self.assertNotIn("first_match", progress)
        self.assertEqual(progress["matches_10"]["current"], 1)
        self.assertFalse(any(BADGES_BY_KEY[k].hidden for k in progress))

    def test_pages_show_gamification(self):
        m = self.live([(self.b, "snake")] * 5 + [(self.b, "push")] * 5)  # Ben swaps to defense after 5
        resp = self.client.get(reverse("kicker:match", args=[m.pk]) + "?neu=1")
        self.assertContains(resp, "XP")
        self.assertContains(resp, "Badges in diesem Spiel")
        resp = self.client.get(reverse("kicker:player", args=[self.b.pk]))
        self.assertContains(resp, "skill-data")
        self.assertContains(resp, "Snake-Krone")
        resp = self.client.get(reverse("kicker:badges"))
        self.assertContains(resp, "???")  # secret badges
        self.assertEqual(self.client.get(reverse("kicker:dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("kicker:leaderboard")).status_code, 200)

    def test_rewards_on_result(self):
        m = self.manual(10, 4)
        rewards = stats.match_rewards(m)
        self.assertEqual(set(rewards), {self.a.pk, self.b.pk, self.c.pk, self.d.pk})
        self.assertIn(BADGES_BY_KEY["first_win"], rewards[self.a.pk]["badges"])
        self.assertTrue(all(r["xp"] > 0 for r in rewards.values()))

    def test_command(self):
        from django.core.management import call_command
        from io import StringIO

        self.manual(10, 4)
        out = StringIO()
        call_command("kicker_recompute", stdout=out)
        self.assertIn("Badges", out.getvalue())
        self.assertEqual(Match.objects.count(), 1)


class OutsiderTests(TestCase):
    def test_badges_page_requires_permission(self):
        user = get_user_model().objects.create_user("x")
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("kicker:badges")).status_code, 403)
