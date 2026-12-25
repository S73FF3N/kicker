"""Competition settings: games per match day and shot types."""

from django.test import TestCase
from django.urls import reverse

from organizations import joining
from organizations.access import set_participants
from organizations.models import KICKER, AuditEntry, Competition, Organization

from kicker.models import Availability, CompetitionSettings, MatchEvent, Player, ScheduledMatch
from kicker.services import matches as svc
from kicker.services import schedule
from kicker.services import settings as competition_settings
from kicker.services import stats
from kicker.services.lineup import RuleError
from kicker.tenancy import competition_scope, default_organization_id

from .test_api import make_member
from .test_schedule import FRI, MON, NEXT_MON, THU, TUE, WED, at

NAMES = ("anna", "ben", "cem", "dana", "eva", "finn", "gina", "hugo")


class Fixtures:
    def setUp(self):
        self.org = Organization.objects.get(pk=default_organization_id())
        self.boss = make_member("boss", is_staff=True)
        self.users = {n: make_member(n) for n in NAMES}
        self.players = [Player.objects.create(name=n.title(), user=u) for n, u in self.users.items()]
        self.league = Competition.objects.create(organization=self.org, app=KICKER, name="Liga")
        set_participants(self.league, list(self.users.values()))

    def settings(self, **values):
        CompetitionSettings.objects.update_or_create(competition=self.league, defaults=values)

    def look_at(self, user):
        self.client.force_login(user)
        session = self.client.session
        session[f"competition:{self.org.pk}:{KICKER}"] = self.league.pk
        session.save()


class GamesPerDayTests(Fixtures, TestCase):
    def ready_everyone(self):
        with competition_scope(self.league):
            for day in (TUE, WED, THU, FRI, NEXT_MON):
                for p in self.players:
                    Availability.objects.create(player=p, date=day)

    def test_default_is_two(self):
        self.ready_everyone()
        with at(MON):
            self.assertEqual(schedule.run_if_due(), 10)

    def test_setting_limits_the_plan(self):
        self.settings(games_per_day=1)
        self.ready_everyone()
        with at(MON):
            schedule.run_if_due()
        for day in (TUE, WED, THU, FRI, NEXT_MON):
            self.assertEqual(ScheduledMatch.objects.filter(date=day).count(), 1)

    def test_zero_plans_nothing(self):
        self.settings(games_per_day=0)
        self.ready_everyone()
        with at(MON):
            schedule.run_if_due()
        self.assertFalse(ScheduledMatch.objects.exists())


class ShotTypeTests(Fixtures, TestCase):
    def live_match(self):
        a, b, c, d = self.players[:4]
        with competition_scope(self.league):
            return svc.create_live_match(blue_defender=a, blue_attacker=b, red_defender=c, red_attacker=d,
                                         target_score=10, user=self.boss)

    def test_live_screen_offers_only_goal_and_own_goal(self):
        self.settings(track_shots=False)
        match = self.live_match()
        kinds = {s["key"]: s["label"] for s in svc.state_to_dict(match)["shot_types"]}
        self.assertEqual(kinds, {"other": "Tor", "own": "Eigentor"})
        with self.assertRaises(RuleError):
            svc.add_goal(match.pk, scorer_id=self.players[0].pk, shot_type="push", user=self.boss)
        svc.add_goal(match.pk, scorer_id=self.players[0].pk, shot_type="other", user=self.boss)
        self.assertEqual(MatchEvent.objects.get().shot_type, "other")

    def test_with_shot_types_everything_as_before(self):
        match = self.live_match()
        self.assertIn("push", {s["key"] for s in svc.state_to_dict(match)["shot_types"]})

    def test_badges_and_skills_go_when_no_competition_records_shots(self):
        self.settings(track_shots=False)
        self.assertFalse(competition_settings.shots_shown(self.org))
        player = self.players[0]
        profile = stats.player_gamification(player, player)
        self.assertEqual((profile["skills"], profile["crowns"], profile["shots_shown"]), ([], [], False))
        with competition_scope(self.league):
            categories = [c["key"] for c in stats.badge_gallery(player)["categories"]]
        self.assertNotIn("shots", categories)
        self.assertIn("rods", categories)  # rods are no shot types
        # another running competition still records shot types: they stay
        Competition.objects.create(organization=self.org, app=KICKER, name="Pokal")
        self.assertTrue(competition_settings.shots_shown(self.org))
        self.assertTrue(stats.player_gamification(player, player)["shots_shown"])

    def test_pages(self):
        self.settings(track_shots=False)
        self.look_at(self.users["anna"])
        self.assertEqual(self.client.get(reverse("kicker:dashboard")).context["crowns"], [])
        page = self.client.get(reverse("kicker:player", args=[self.players[0].pk]))
        self.assertNotContains(page, "Skill-Radar")


class SettingsPageTests(Fixtures, TestCase):
    def test_lead_edits(self):
        self.look_at(self.users["anna"])
        self.assertEqual(self.client.get(reverse("kicker:competition_settings")).status_code, 404)
        joining.set_leads(self.league, [self.users["anna"]])
        self.assertEqual(self.client.get(reverse("kicker:competition_settings")).status_code, 200)
        self.client.post(reverse("kicker:competition_settings"), {"games_per_day": 3})  # checkbox off
        current = CompetitionSettings.objects.get(competition=self.league)
        self.assertEqual((current.games_per_day, current.track_shots), (3, False))
        self.assertTrue(AuditEntry.objects.filter(action="settings.changed").exists())
        response = self.client.post(reverse("kicker:competition_settings"), {"games_per_day": 20})
        self.assertIn("games_per_day", response.context["form"].errors)

    def test_listed_in_the_organisation_management(self):
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("organizations:manage")), reverse("kicker:competition_settings"))
