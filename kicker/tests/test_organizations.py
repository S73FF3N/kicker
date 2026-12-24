"""Two organisations with a Kickerliga each: nothing of one may show up in the other."""

import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from organizations.current import SESSION_KEY
from organizations.models import BUZZINGA, KICKER, Membership, Organization, OrgApp

from kicker.models import Match, Player, RatingSnapshot, ScheduleRun, XPEntry
from kicker.services import matches as svc
from kicker.services import schedule
from kicker.services.rating import recompute_ratings
from kicker.services.recompute import recompute_all
from kicker.tenancy import current_org_id, default_organization_id, is_kicker_admin, org_scope

from .test_api import make_member


class OrgFixtures:
    def setUp(self):
        self.noxt = Organization.objects.get(pk=default_organization_id())
        self.other = Organization.objects.create(name="Werkstatt", slug="werkstatt")
        OrgApp.objects.create(organization=self.other, app=KICKER)
        self.anna = make_member("anna")  # noxt!
        self.olga = make_member("olga", org=self.other)
        self.both = make_member("steffen")
        Membership.objects.create(user=self.both, organization=self.other)
        self.noxt_players = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]
        self.noxt_players[0].user = self.anna
        self.noxt_players[0].save()
        with org_scope(self.other):
            self.other_players = [Player.objects.create(name=n) for n in ("Olga", "Paul", "Quirin", "Rita")]
        self.other_players[0].user = self.olga
        self.other_players[0].save()

    def manual(self, players, user, blue=10, red=4):
        a, b, c, d = players
        return svc.create_manual_match(blue=[a, b], red=[c, d], score_blue=blue, score_red=red,
                                       played_at=timezone.now(), user=user)

    def login(self, user, org=None):
        self.client.force_login(user)
        if org is not None:
            session = self.client.session
            session[SESSION_KEY] = org.slug
            session.save()


class ScopeTests(OrgFixtures, TestCase):
    def test_players_and_names_per_organisation(self):
        self.assertEqual(self.other_players[0].organization, self.other)
        self.assertEqual(Player.objects.count(), 8)  # no scope: everything (admin, shell)
        with org_scope(self.noxt):
            self.assertEqual({p.name for p in Player.objects.all()}, {"Anna", "Ben", "Cem", "Dana"})
        with org_scope(self.other):
            Player.objects.create(name="Anna")  # the same name in another organisation is fine
        self.assertIsNone(current_org_id())

    def test_players_of_two_organisations_never_meet(self):
        a, b, c, _ = self.noxt_players
        with self.assertRaises(ValueError):
            Match.objects.create(blue_defender=a, blue_attacker=b, red_defender=c,
                                 red_attacker=self.other_players[0])

    def test_match_belongs_to_its_players(self):
        with org_scope(self.noxt):  # the scope does not matter, the players do
            match = Match.objects.create(blue_defender=self.other_players[0], blue_attacker=self.other_players[1],
                                         red_defender=self.other_players[2], red_attacker=self.other_players[3])
        self.assertEqual(match.organization, self.other)

    def test_ratings_and_xp_per_organisation(self):
        self.manual(self.noxt_players, self.anna)
        self.manual(self.other_players, self.olga)
        recompute_all()
        self.assertEqual(RatingSnapshot.objects.count(), 8)
        with org_scope(self.other):
            self.assertEqual({s.player.name for s in RatingSnapshot.objects.all()}, {"Olga", "Paul", "Quirin", "Rita"})
            self.assertEqual(XPEntry.objects.filter(player__name="Anna").count(), 0)
        # a recompute without scope (e.g. from the admin) still keeps the organisations apart
        self.assertEqual(recompute_ratings(), 8)
        snap = RatingSnapshot.objects.get(player=self.other_players[0])
        self.assertEqual(snap.match.organization, self.other)

    def test_admin_only_in_own_organisation(self):
        boss = make_member("boss", is_staff=True)  # admin of noxt!
        self.assertTrue(is_kicker_admin(boss, self.noxt))
        self.assertFalse(is_kicker_admin(boss, self.other))
        with org_scope(self.other):
            self.assertFalse(is_kicker_admin(boss))

    def test_schedule_runs_once_per_organisation(self):
        schedule.run(force=True)
        self.assertEqual(set(ScheduleRun.objects.values_list("organization__slug", flat=True)), {"noxt", "werkstatt"})


class PageTests(OrgFixtures, TestCase):
    def test_lists_show_only_the_own_organisation(self):
        self.manual(self.noxt_players, self.anna)
        self.manual(self.other_players, self.olga)
        self.login(self.olga)
        for url in [reverse("kicker:leaderboard"), reverse("kicker:matches"), reverse("kicker:dashboard")]:
            content = self.client.get(url).content.decode()
            self.assertIn("Olga", content, url)
            self.assertNotIn("Cem", content, url)

    def test_foreign_objects_are_404(self):
        match = self.manual(self.noxt_players, self.anna)
        self.login(self.olga)
        self.assertEqual(self.client.get(reverse("kicker:player", args=[self.noxt_players[1].pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("kicker:match", args=[match.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("kicker:player", args=[self.other_players[1].pk])).status_code, 200)

    def test_forms_offer_only_the_own_players(self):
        self.login(self.olga)
        form = self.client.get(reverse("kicker:new_match")).context["form"]
        self.assertEqual({p.name for p in form.fields["blue_defender"].queryset}, {"Olga", "Paul", "Quirin", "Rita"})
        a, b, c, _ = self.other_players
        response = self.client.post(reverse("kicker:new_match"), {
            "blue_defender": a.pk, "blue_attacker": b.pk, "red_defender": c.pk,
            "red_attacker": self.noxt_players[3].pk, "target_score": 10})
        self.assertEqual(response.status_code, 200)  # form again, with an error
        self.assertFalse(Match.objects.exists())

    def test_one_player_per_organisation(self):
        with org_scope(self.noxt):
            mine = Player.objects.create(name="Steffen", user=self.both)
        with org_scope(self.other):
            theirs = Player.objects.create(name="Steffen", user=self.both)
        self.login(self.both, self.noxt)
        self.assertEqual(self.client.get(reverse("kicker:dashboard")).wsgi_request.kicker_player, mine)
        self.login(self.both, self.other)
        self.assertEqual(self.client.get(reverse("kicker:dashboard")).wsgi_request.kicker_player, theirs)

    def test_no_access_without_kicker(self):
        family = Organization.objects.create(name="Familie", slug="familie")
        OrgApp.objects.create(organization=family, app=BUZZINGA)
        ilka = get_user_model().objects.create_user("ilka", password="pw")
        Membership.objects.create(user=ilka, organization=family)
        self.client.force_login(ilka)
        response = self.client.get(reverse("kicker:dashboard"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "Familie", status_code=403)
        loner = get_user_model().objects.create_user("loner", password="pw")
        self.client.force_login(loner)
        self.assertContains(self.client.get(reverse("kicker:dashboard")), "zu keiner", status_code=403)

    def test_api_needs_the_organisation(self):
        a, b, c, d = self.noxt_players
        match = svc.create_live_match(blue_defender=a, blue_attacker=b, red_defender=c, red_attacker=d,
                                      target_score=10, user=self.anna)
        self.login(self.olga)
        self.assertEqual(self.client.get(reverse("kicker:api_state", args=[match.pk])).status_code, 404)

    def test_season_names_per_organisation(self):
        from kicker.models import Season

        start = datetime.date(2026, 1, 1)
        Season.objects.create(name="Winter", start_date=start, end_date=start + datetime.timedelta(days=30))
        with org_scope(self.other):
            Season.objects.create(name="Winter", start_date=start, end_date=start + datetime.timedelta(days=30))
            self.assertEqual(Season.objects.count(), 1)
