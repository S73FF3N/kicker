"""Tournaments (plan section 6, no. 7) and the other extensions as they show in the Kickerliga."""

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from organizations import joining
from organizations.access import set_participants
from organizations.models import KICKER, AuditEntry, Competition, Organization

from kicker.models import Fixture, Match, Player, Season, Tournament
from kicker.services import matches as match_service
from kicker.services import tournaments as svc
from kicker.tenancy import competition_scope, default_organization_id

from .test_api import make_member

NAMES = ("anna", "ben", "cem", "dana", "emil", "fritz", "gabi", "hans", "ida", "jan")


class Fixtures:
    def setUp(self):
        self.org = Organization.objects.get(pk=default_organization_id())
        self.boss = make_member("boss", is_staff=True)  # organisation admin
        self.users = {n: make_member(n) for n in NAMES}
        self.players = {n: Player.objects.create(name=n.title(), user=u) for n, u in self.users.items()}
        self.cup = Competition.objects.create(organization=self.org, app=KICKER, name="Sommerturnier",
                                              kind=Competition.TOURNAMENT)
        set_participants(self.cup, list(self.users.values()))
        self.t = svc.tournament_for(self.cup)

    def teams(self, count):
        p = [self.players[n] for n in NAMES]
        return [svc.add_team(self.t, f"T{i + 1}", p[2 * i], p[2 * i + 1]) for i in range(count)]

    def play(self, fixture, a_wins=True, score=(10, 6)):
        """Enter the game of ``fixture`` as the admin (counts right away), team A in white."""
        fixture.refresh_from_db()
        blue, red = list(fixture.team_a.players), list(fixture.team_b.players)
        win, lose = score
        with competition_scope(self.cup):
            return match_service.create_manual_match(
                blue=blue, red=red, score_blue=win if a_wins else lose, score_red=lose if a_wins else win,
                played_at=timezone.now(), user=self.boss)

    def ko(self, round_):
        return list(self.t.fixtures.filter(stage=Fixture.KO, round=round_).order_by("slot"))


class BracketTests(Fixtures, TestCase):
    def test_bracket_order(self):
        self.assertEqual(svc.bracket_order(4), [1, 4, 2, 3])
        self.assertEqual(svc.bracket_order(8), [1, 8, 4, 5, 2, 7, 3, 6])

    def test_knock_out_with_byes_to_the_final(self):
        teams = self.teams(5)
        with competition_scope(self.cup):
            svc.draw(self.t)
        first = self.ko(1)
        self.assertEqual(len(first), 4)
        byes = [f for f in first if f.winner_id and not f.match_id]
        self.assertEqual(len(byes), 3)
        self.assertEqual(byes[0].winner.seed, 1)  # the best seed gets a bye
        game = next(f for f in first if f.team_a_id and f.team_b_id)
        self.play(game, a_wins=False)
        game.refresh_from_db()
        self.assertEqual(game.winner, game.team_b)
        semis = self.ko(2)
        self.assertTrue(all(f.team_a_id and f.team_b_id for f in semis))
        for f in semis:
            self.play(f)
        final = self.ko(3)[0]
        self.assertTrue(final.team_a_id and final.team_b_id)
        self.play(final)
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tournament.FINISHED)
        final.refresh_from_db()
        self.assertEqual(self.t.winner, final.team_a)
        self.assertEqual(len(teams), 5)

    def test_matches_count_like_any_other(self):
        self.teams(2)
        with competition_scope(self.cup):
            svc.draw(self.t)
        match = self.play(self.ko(1)[0])
        self.assertEqual(match.competition, self.cup)
        self.assertEqual(match.ratings.count(), 4)

    def test_deleting_the_match_frees_the_fixture(self):
        self.teams(2)
        with competition_scope(self.cup):
            svc.draw(self.t)
        match = self.play(self.ko(1)[0])
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tournament.FINISHED)
        with competition_scope(self.cup):
            match_service.delete_match(match)
        final = self.ko(1)[0]
        self.assertIsNone(final.winner_id)
        self.assertIsNone(final.match_id)
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tournament.RUNNING)

    def test_group_stage_then_knock_out(self):
        Tournament.objects.filter(pk=self.t.pk).update(format=Tournament.GROUPS, groups=2, advance=1)
        self.t.refresh_from_db()
        self.teams(4)
        with competition_scope(self.cup):
            svc.draw(self.t)
        groups = self.t.fixtures.filter(stage=Fixture.GROUP)
        self.assertEqual(groups.count(), 2)  # two teams per group, one game each
        self.assertFalse(self.t.fixtures.filter(stage=Fixture.KO).exists())
        for f in list(groups):
            self.play(f, a_wins=True)
        final = self.ko(1)
        self.assertEqual(len(final), 1)
        winners = {f.team_a_id for f in groups}
        self.assertEqual({final[0].team_a_id, final[0].team_b_id}, winners)
        table = svc.standings(self.t, 1)
        self.assertEqual(table[0]["points"], 2)

    def test_rules(self):
        a, b, c, *_ = (self.players[n] for n in NAMES)
        svc.add_team(self.t, "Eins", a, b)
        with self.assertRaises(svc.TournamentError):
            svc.add_team(self.t, "Zwei", b, c)  # b plays in "Eins"
        with self.assertRaises(svc.TournamentError):
            svc.draw(self.t)  # one team only


class PageTests(Fixtures, TestCase):
    def look_at(self, user, competition):
        self.client.force_login(user)
        session = self.client.session
        session[f"competition:{self.org.pk}:{KICKER}"] = competition.pk
        session.save()

    def test_lead_sets_up_and_draws(self):
        joining.set_leads(self.cup, [self.users["anna"]])
        self.look_at(self.users["anna"], self.cup)
        page = self.client.get(reverse("kicker:tournament"))
        self.assertContains(page, "Team anmelden")
        p = self.players
        self.client.post(reverse("kicker:tournament"), {"action": "team", "name": "", "player_1": p["anna"].pk,
                                                         "player_2": p["ben"].pk})
        self.client.post(reverse("kicker:tournament"), {"action": "team", "name": "Die Blitze",
                                                         "player_1": p["cem"].pk, "player_2": p["dana"].pk})
        self.assertEqual([t.name for t in self.t.teams.order_by("id")], ["Anna & Ben", "Die Blitze"])
        self.client.post(reverse("kicker:tournament"), {"action": "draw"})
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, Tournament.RUNNING)
        page = self.client.get(reverse("kicker:tournament"))
        self.assertContains(page, "Finale")
        self.assertContains(page, "?blue_defender=")  # "Starten" with the teams filled in
        self.assertTrue(AuditEntry.objects.filter(action="tournament.drawn").exists())

    def test_participants_only_watch(self):
        self.look_at(self.users["ben"], self.cup)
        self.assertContains(self.client.get(reverse("kicker:dashboard")), reverse("kicker:tournament"))
        self.assertNotContains(self.client.get(reverse("kicker:tournament")), "Team anmelden")
        self.assertEqual(self.client.post(reverse("kicker:tournament"), {"action": "draw"}).status_code, 404)

    def test_league_has_no_tournament_page(self):
        league = Competition.objects.create(organization=self.org, app=KICKER, name="Liga")
        set_participants(league, [self.users["ben"]])
        self.look_at(self.users["ben"], league)
        self.assertEqual(self.client.get(reverse("kicker:tournament")).status_code, 404)

    def test_manual_entry_prefilled(self):
        self.look_at(self.users["ben"], self.cup)
        p = self.players
        url = reverse("kicker:manual_match") + f"?blue_1={p['anna'].pk}&blue_2={p['ben'].pk}&red_1={p['cem'].pk}"
        form = self.client.get(url).context["form"]
        self.assertEqual(form.initial["blue_1"], str(p["anna"].pk))


class LeadSeasonAndAuditTests(Fixtures, TestCase):
    def test_lead_manages_seasons(self):
        league = Competition.objects.create(organization=self.org, app=KICKER, name="Liga")
        set_participants(league, [self.users["anna"], self.users["ben"]])
        joining.set_leads(league, [self.users["anna"]])
        for user, status in ((self.users["ben"], 404), (self.users["anna"], 200)):
            self.client.force_login(user)
            session = self.client.session
            session[f"competition:{self.org.pk}:{KICKER}"] = league.pk
            session.save()
            self.assertEqual(self.client.get(reverse("kicker:season_admin")).status_code, status)
        self.client.post(reverse("kicker:season_new"), {"name": "Frühling", "start_date": "2026-03-01",
                                                        "end_date": "2026-05-31", "min_matches": 5})
        self.assertEqual(Season.objects.get().competition, league)
        self.assertTrue(AuditEntry.objects.filter(action="season.saved", actor=self.users["anna"]).exists())

    def test_deleting_a_match_is_logged(self):
        self.teams(2)
        with competition_scope(self.cup):
            svc.draw(self.t)
        match = self.play(self.ko(1)[0])
        self.client.force_login(self.boss)
        self.client.post(reverse("kicker:match_delete", args=[match.pk]))
        self.assertFalse(Match.objects.filter(pk=match.pk).exists())
        self.assertTrue(AuditEntry.objects.filter(action="match.deleted", actor=self.boss).exists())

    def test_standard_shirt_in_the_organisation_colour(self):
        Organization.objects.filter(pk=self.org.pk).update(primary_color="#1d4ed8", short_name="noxt!")
        anna = self.players["anna"]
        anna.avatar = {"top": "noxt_shirt"}
        anna.save()
        anna = Player.objects.get(pk=anna.pk)
        self.assertIn("#1d4ed8", anna.avatar_figure)
