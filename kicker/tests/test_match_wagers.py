from django.urls import reverse

from kicker.models import Bet
from kicker.services import matches as svc
from kicker.services import wagers

from .test_shop_wagers import Base


class MatchWagersTests(Base):
    """The match page lists the tips, challenges and bounties of that match."""

    def page(self, match):
        self.client.force_login(self.users["eva"])
        return self.client.get(reverse("kicker:match", args=[match.pk]))

    def test_bets_on_match_page(self):
        m = svc.create_live_match(blue_defender=self.a, blue_attacker=self.b, red_defender=self.c,
                                  red_attacker=self.d, target_score=1, user=self.users["anna"])
        wagers.place_bet(self.e, m, "blue", 20)
        svc.add_goal(m.pk, scorer_id=self.a.pk, shot_type="other", user=self.users["anna"])
        svc.finish(m.pk)
        self.assertEqual(Bet.objects.get().status, Bet.WON)
        r = self.page(m)
        self.assertContains(r, "Einsätze in diesem Spiel")
        self.assertContains(r, "<strong>Eva</strong> tippt auf Weiß", html=False)
        self.assertContains(r, "Einsatz 20 🪙 · 50 % Siegchance · Auszahlung 36 🪙")
        self.assertContains(r, "+36 🪙")

    def test_challenge_and_bounty_on_match_page(self):
        c = wagers.create_challenge(self.a, self.b, self.c, self.d, 20)
        for p in (self.b, self.c, self.d):
            c = wagers.accept_challenge(c, p)
        wagers.place_bounty(self.e, self.a, 40)
        m = self.manual([self.c, self.d], [self.a, self.b], user=self.users["cem"])
        r = self.page(m)
        self.assertContains(r, "forderten")
        self.assertContains(r, "Geforderte gewinnen")
        self.assertContains(r, "Cem &amp; Dana je +40 🪙")
        self.assertContains(r, "Kopfgeld auf <strong>Anna</strong>", html=False)
        self.assertContains(r, "Cem &amp; Dana teilen 40 🪙")
        self.assertNotContains(r, "🎲 Tipps")

    def test_no_wagers_no_card(self):
        m = self.manual([self.a, self.b], [self.c, self.d])
        self.assertNotContains(self.page(m), "Einsätze in diesem Spiel")
