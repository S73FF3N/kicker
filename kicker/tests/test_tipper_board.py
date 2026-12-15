from datetime import date

from django.urls import reverse

from kicker.models import Season
from kicker.services import matches as svc
from kicker.services import wagers

from .test_api import make_member
from .test_shop_wagers import Base, credit
from kicker.models import Player


class TipperBoardTests(Base):
    def live_and_finish(self, tips, blue_wins=True):
        m = svc.create_live_match(blue_defender=self.a, blue_attacker=self.b, red_defender=self.c,
                                  red_attacker=self.d, target_score=1, user=self.users["anna"])
        for player, team, stake in tips:
            wagers.place_bet(player, m, team, stake)
        scorer = self.a if blue_wins else self.c
        svc.add_goal(m.pk, scorer_id=scorer.pk, shot_type="other", user=self.users["anna"])
        svc.finish(m.pk)
        return m

    def test_ranking_by_net(self):
        f = Player.objects.create(name="Fritz", user=make_member("fritz"))
        credit(f, 500)
        self.live_and_finish([(self.e, "blue", 20), (f, "red", 30)])   # Eva +16, Fritz -30
        self.live_and_finish([(self.e, "red", 10), (f, "red", 10)])    # Eva -10, Fritz -10
        board = wagers.tipper_ranking()
        self.assertEqual([r["player"] for r in board], [self.e, f])
        eva = board[0]
        self.assertEqual((eva["bets"], eva["hits"], eva["won"], eva["lost"], eva["net"], eva["quote"]),
                         (2, 1, 16, 10, 6, 50))
        self.assertEqual((board[1]["net"], board[1]["hits"]), (-40, 0))

    def test_refunded_ignored_and_season_filter(self):
        m = svc.create_live_match(blue_defender=self.a, blue_attacker=self.b, red_defender=self.c,
                                  red_attacker=self.d, target_score=1, user=self.users["anna"])
        wagers.place_bet(self.e, m, "red", 10)
        svc.abort(m.pk)
        self.assertEqual(wagers.tipper_ranking(), [])
        self.live_and_finish([(self.e, "blue", 20)])
        old = Season.objects.create(name="Alt", start_date=date(2020, 1, 1), end_date=date(2020, 12, 31))
        self.assertEqual(wagers.tipper_ranking(old), [])
        self.assertEqual(len(wagers.tipper_ranking()), 1)

    def test_view(self):
        self.live_and_finish([(self.e, "blue", 20)])
        self.client.force_login(self.users["ben"])
        r = self.client.get(reverse("kicker:tippers") + "?saison=gesamt")
        self.assertContains(r, "Bester Tipper")
        self.assertContains(r, "1 Tipp · 1 richtig (100 %)")
        self.assertContains(r, "+16 🪙")
        self.assertContains(self.client.get(reverse("kicker:leaderboard")), reverse("kicker:tippers"))
