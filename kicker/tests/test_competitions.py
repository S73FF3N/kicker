"""Competitions (phase 3): matches, seasons, schedule and rankings per competition; ratings, XP and
badges stay with the organisation."""

import datetime

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from organizations.access import set_participants
from organizations.models import KICKER, Competition, Organization

from kicker.models import Match, Player, RatingSnapshot, ScheduleRun, Season, XPEntry
from kicker.services import matches as svc
from kicker.services import schedule
from kicker.services.recompute import recompute_all
from kicker.tenancy import competition_scope, default_organization_id

from .test_api import make_member


class Fixtures:
    def setUp(self):
        self.org = Organization.objects.get(pk=default_organization_id())
        self.users = {n: make_member(n) for n in ("anna", "ben", "cem", "dana", "emil")}
        self.boss = make_member("boss", is_staff=True)
        self.players = {n: Player.objects.create(name=n.title(), user=u) for n, u in self.users.items()}
        self.guest = Player.objects.create(name="Gast")
        self.league = Competition.objects.create(organization=self.org, app=KICKER, name="Liga")
        self.cup = Competition.objects.create(organization=self.org, app=KICKER, name="Pokal")
        set_participants(self.league, [self.users[n] for n in ("anna", "ben", "cem", "dana")])
        set_participants(self.cup, [self.users[n] for n in ("anna", "ben", "cem", "emil")])

    def play(self, competition, names, blue=10, red=5):
        a, b, c, d = (self.players[n] for n in names)
        with competition_scope(competition):
            return svc.create_manual_match(blue=[a, b], red=[c, d], score_blue=blue, score_red=red,
                                           played_at=timezone.now(), user=self.boss)

    def look_at(self, user, competition):
        self.client.force_login(user)
        session = self.client.session
        session[f"competition:{self.org.pk}:{KICKER}"] = competition.pk
        session.save()


class ScopeTests(Fixtures, TestCase):
    def test_players_and_matches_per_competition(self):
        league_match = self.play(self.league, ("anna", "ben", "cem", "dana"))
        cup_match = self.play(self.cup, ("anna", "ben", "cem", "emil"))
        self.assertEqual((league_match.competition, cup_match.competition), (self.league, self.cup))
        with competition_scope(self.cup):
            self.assertEqual({p.name for p in Player.objects.all()}, {"Anna", "Ben", "Cem", "Emil"})  # no guest
            self.assertEqual(list(Match.objects.all()), [cup_match])

    def test_ratings_and_xp_stay_with_the_organisation(self):
        self.play(self.league, ("anna", "ben", "cem", "dana"))
        self.play(self.cup, ("anna", "ben", "cem", "emil"))
        with competition_scope(self.cup):
            recompute_all()  # e.g. after a match in the cup: still the whole organisation
        anna = self.players["anna"]
        self.assertEqual(RatingSnapshot.objects.filter(player=anna).count(), 2)
        self.assertEqual(XPEntry.objects.filter(player=anna, match__competition=self.league).count(), 1)

    def test_schedule_runs_per_competition(self):
        schedule.run(force=True)
        self.assertEqual(set(ScheduleRun.objects.values_list("competition__name", flat=True)), {"Liga", "Pokal"})

    def test_seasons_per_competition(self):
        start = datetime.date(2026, 1, 1)
        with competition_scope(self.league):
            winter = Season(name="Winter", start_date=start, end_date=start + datetime.timedelta(days=60))
            winter.full_clean()
            winter.save()
        with competition_scope(self.cup):
            same = Season(name="Winter", start_date=start, end_date=start + datetime.timedelta(days=60))
            same.full_clean()  # another competition: no overlap, the same name is fine
            same.save()
            self.assertEqual(list(Season.objects.all()), [same])
        self.assertEqual(winter.competition, self.league)
        match = self.play(self.cup, ("anna", "ben", "cem", "emil"))
        Match.objects.filter(pk=match.pk).update(ended_at=timezone.make_aware(datetime.datetime(2026, 1, 10)))
        self.assertEqual(list(same.matches()), [match])
        self.assertEqual(list(winter.matches()), [])


class PageTests(Fixtures, TestCase):
    def test_lists_show_the_competition(self):
        self.play(self.league, ("anna", "ben", "cem", "dana"))
        self.play(self.cup, ("anna", "ben", "cem", "emil"), blue=10, red=7)
        recompute_all()
        self.look_at(self.users["anna"], self.cup)
        content = self.client.get(reverse("kicker:leaderboard")).content.decode()
        self.assertIn("Emil", content)
        self.assertNotIn("Dana", content)
        content = self.client.get(reverse("kicker:matches")).content.decode()
        self.assertEqual(content.count('class="k-match-row"'), 1)  # only the cup match
        self.assertIn("Cem &amp; Emil", content)

    def test_switcher_and_hints(self):
        self.look_at(self.users["dana"], self.cup)  # dana only plays in the league
        response = self.client.get(reverse("kicker:dashboard"))
        self.assertContains(response, 'id="competition-switcher"')
        self.assertContains(response, "nimmst an „Pokal“ nicht teil")
        self.client.post(reverse("organizations:switch-competition"), {"competition": self.league.pk})
        self.assertNotContains(self.client.get(reverse("kicker:dashboard")), "nicht teil")

    def test_new_match_only_with_participants(self):
        self.look_at(self.users["anna"], self.cup)
        form = self.client.get(reverse("kicker:new_match")).context["form"]
        self.assertEqual({p.name for p in form.fields["blue_defender"].queryset}, {"Anna", "Ben", "Cem", "Emil"})
        p = self.players
        response = self.client.post(reverse("kicker:new_match"), {
            "blue_defender": p["anna"].pk, "blue_attacker": p["ben"].pk, "red_defender": p["cem"].pk,
            "red_attacker": p["dana"].pk, "target_score": 10})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Match.objects.exists())
        self.client.post(reverse("kicker:new_match"), {
            "blue_defender": p["anna"].pk, "blue_attacker": p["ben"].pk, "red_defender": p["cem"].pk,
            "red_attacker": p["emil"].pk, "target_score": 10})
        self.assertEqual(Match.objects.get().competition, self.cup)

    def test_archived_competition_is_read_only(self):
        Competition.objects.filter(pk=self.cup.pk).update(archived=True)
        self.look_at(self.users["anna"], self.cup)
        self.assertContains(self.client.get(reverse("kicker:dashboard")), "archiviert")
        p = self.players
        self.client.post(reverse("kicker:new_match"), {
            "blue_defender": p["anna"].pk, "blue_attacker": p["ben"].pk, "red_defender": p["cem"].pk,
            "red_attacker": p["emil"].pk, "target_score": 10})
        self.assertFalse(Match.objects.exists())

    def test_profile_is_organisation_wide(self):
        self.look_at(self.users["anna"], self.cup)
        self.assertEqual(self.client.get(reverse("kicker:player", args=[self.players["dana"].pk])).status_code, 200)

    def test_season_admin(self):
        self.look_at(self.users["anna"], self.cup)
        self.assertEqual(self.client.get(reverse("kicker:season_admin")).status_code, 404)
        self.look_at(self.boss, self.cup)
        response = self.client.post(reverse("kicker:season_new"), {
            "name": "Frühling", "start_date": "2026-03-01", "end_date": "2026-05-31", "min_matches": 5})
        self.assertRedirects(response, reverse("kicker:season_admin"))
        season = Season.objects.get()
        self.assertEqual(season.competition, self.cup)
        response = self.client.post(reverse("kicker:season_new"), {
            "name": "Frühling", "start_date": "2026-06-01", "end_date": "2026-06-30", "min_matches": 5})
        self.assertContains(response, "gibt es schon")
        self.client.post(reverse("kicker:season_edit", args=[season.pk]), {"delete": "1"})
        self.assertFalse(Season.objects.exists())


class MigrationTests(TransactionTestCase):
    """0023: existing data moves into the competition "Kickerliga"; accounts of players take part."""

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        self.migrate(executor.loader.graph.leaf_nodes())

    def test_existing_data_moves_into_kickerliga(self):
        apps = self.migrate([("kicker", "0022_competitions")])
        User = apps.get_model("auth", "User")
        Organization = apps.get_model("organizations", "Organization")
        Membership = apps.get_model("organizations", "Membership")
        Player = apps.get_model("kicker", "Player")
        Match = apps.get_model("kicker", "Match")
        noxt, _ = Organization.objects.get_or_create(slug="noxt", defaults={"name": "noxt!"})
        anna = User.objects.create(username="anna")
        Membership.objects.create(user=anna, organization=noxt)
        players = [Player.objects.create(name="Anna", user=anna, organization=noxt)]
        players += [Player.objects.create(name=n, organization=noxt) for n in ("B", "C", "D")]  # guests
        Match.objects.create(organization=noxt, blue_defender=players[0], blue_attacker=players[1],
                             red_defender=players[2], red_attacker=players[3])

        apps = self.migrate([("kicker", "0023_fill_competitions")])
        competition = apps.get_model("organizations", "Competition").objects.get()
        self.assertEqual((competition.name, competition.app), ("Kickerliga", KICKER))
        self.assertEqual(list(apps.get_model("organizations", "CompetitionMember").objects
                              .values_list("user__username", flat=True)), ["anna"])
        self.assertEqual(apps.get_model("kicker", "Match").objects.get().competition_id, competition.pk)


class ClaimTests(Fixtures, TestCase):
    def test_new_member_claims_a_guest_player(self):
        newbie = make_member("neu")
        set_participants(self.cup, [self.users[n] for n in ("anna", "ben", "cem", "emil")] + [newbie])
        self.look_at(newbie, self.cup)
        form = self.client.get(reverse("kicker:claim")).context["form"]
        self.assertEqual([p.name for p in form.fields["existing"].queryset], ["Gast"])
        self.client.post(reverse("kicker:claim"), {"existing": self.guest.pk, "name": "", "nickname": ""})
        self.guest.refresh_from_db()
        self.assertEqual(self.guest.user, newbie)
        with competition_scope(self.cup):
            self.assertIn(self.guest, Player.objects.all())  # takes part now, through the account

    def test_name_clash_across_competitions(self):
        newbie = make_member("neu")
        self.look_at(newbie, self.cup)
        response = self.client.post(reverse("kicker:claim"), {"existing": "", "name": "Dana", "nickname": ""})
        self.assertEqual(response.status_code, 200)  # Dana plays in the league only, the name is still taken
        self.assertFalse(Player.objects.filter(user=newbie).exists())
