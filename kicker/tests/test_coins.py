from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.gamification import BADGES_BY_KEY
from kicker.models import CoinEntry, Match, Player
from kicker.services import coins
from kicker.services import matches as svc
from kicker.services.recompute import recompute_all
from kicker.templatetags.kicker_origin import make_token, read_token

from .test_api import make_member

BERLIN = ZoneInfo("Europe/Berlin")
NOON = datetime(2026, 11, 25, 12, 0, tzinfo=BERLIN)


class CoinTests(TestCase):
    def setUp(self):
        self.anna_user = make_member("anna")
        self.cem_user = make_member("cem")
        self.a = Player.objects.create(name="Anna", user=self.anna_user)
        self.b = Player.objects.create(name="Ben")
        self.c = Player.objects.create(name="Cem", user=self.cem_user)
        self.d = Player.objects.create(name="Dana")

    def manual(self, when=NOON, sb=10, sr=4, user=None):
        return svc.create_manual_match(
            blue=[self.a, self.b], red=[self.c, self.d], score_blue=sb, score_red=sr,
            played_at=when, user=user or self.anna_user,
        )

    def live(self, origin="", proof_player_id=None):
        m = svc.create_live_match(
            blue_defender=self.a, blue_attacker=self.b, red_defender=self.c, red_attacker=self.d,
            target_score=1, user=self.anna_user, origin=origin, proof_player_id=proof_player_id,
        )
        svc.add_goal(m.pk, scorer_id=self.a.pk, shot_type="other", user=self.anna_user)
        return svc.finish(m.pk)

    def reasons(self, player, match=None):
        qs = CoinEntry.objects.filter(player=player)
        if match is not None:
            qs = qs.filter(match=match)
        return {e.reason: e.amount for e in qs}

    def test_play_coins_need_confirmation(self):
        m = self.manual()
        self.assertEqual(coins.balance(self.a), 0)
        svc.confirm(m, self.cem_user)
        winner = self.reasons(self.a, m)
        self.assertEqual(winner["Spiel"], coins.COIN_MATCH)
        self.assertEqual(winner["Sieg"], coins.COIN_WIN)
        self.assertEqual(winner["Erstes Spiel des Tages"], coins.COIN_FIRST_OF_DAY)
        self.assertNotIn("Sieg", self.reasons(self.c, m))
        self.assertEqual(self.reasons(self.c, m)["Ergebnis bestätigt"], coins.COIN_CONFIRMED)
        self.assertNotIn("Ergebnis bestätigt", self.reasons(self.a, m))

    def test_badge_and_pairing_coins(self):
        m = svc.confirm(self.manual(), self.cem_user)
        got = self.reasons(self.a, m)
        first_match = BADGES_BY_KEY["first_match"]
        self.assertEqual(got[f"Badge {first_match.name} (neu)"], coins.COIN_BADGE_NEW[first_match.rarity])
        self.assertEqual(got["Neue Paarung"], coins.COIN_NEW_PAIRING)
        m2 = svc.confirm(self.manual(when=NOON + timedelta(minutes=20)), self.cem_user)
        self.assertNotIn("Neue Paarung", self.reasons(self.a, m2))
        self.assertNotIn("Erstes Spiel des Tages", self.reasons(self.a, m2))

    def test_level_up_coins(self):
        svc.confirm(self.manual(), self.cem_user)
        levels = CoinEntry.objects.filter(player=self.a, kind=coins.LEVEL)
        self.assertTrue(levels.exists())
        for e in levels:
            level = int(e.reason.split()[1])
            self.assertEqual(e.amount, coins.COIN_PER_LEVEL * level)

    def test_daily_limit(self):
        for i in range(coins.DAILY_MATCH_LIMIT + 2):
            svc.confirm(self.manual(when=NOON + timedelta(minutes=15 * i)), self.cem_user)
        played = CoinEntry.objects.filter(player=self.b, kind=coins.PLAY, reason="Spiel").count()
        self.assertEqual(played, coins.DAILY_MATCH_LIMIT)
        self.assertEqual(CoinEntry.objects.filter(player=self.b, reason__startswith="Tageslimit").count(), 1)
        # A new day starts fresh.
        svc.confirm(self.manual(when=NOON + timedelta(days=1)), self.cem_user)
        self.assertEqual(CoinEntry.objects.filter(player=self.b, reason="Spiel").count(), coins.DAILY_MATCH_LIMIT + 1)

    def test_live_recorder_and_queue_origin(self):
        m = self.live(origin=Match.ORIGIN_QUEUE)
        self.assertEqual(self.reasons(self.a, m)["Spiel live erfasst"], coins.COIN_LIVE_RECORDED)
        self.assertNotIn("Spiel live erfasst", self.reasons(self.b, m))
        for p in (self.a, self.b, self.c, self.d):
            self.assertEqual(self.reasons(p, m)["Spiel aus dem Matchmaker-Spielplan"], coins.COIN_QUEUE)

    def test_proof_origin(self):
        m = self.live(origin=Match.ORIGIN_PROOF, proof_player_id=self.c.pk)
        self.assertEqual(self.reasons(self.c, m)["Bewährungsprobe gespielt"], coins.COIN_PROOF)
        self.assertEqual(self.reasons(self.a, m)["Bei einer Bewährungsprobe mitgespielt"], coins.COIN_PROOF_OTHERS)

    def test_recompute_is_stable(self):
        svc.confirm(self.manual(), self.cem_user)
        self.live(origin=Match.ORIGIN_QUEUE)
        before = coins.balances()
        recompute_all()
        self.assertEqual(coins.balances(), before)
        self.assertGreater(before[self.a.pk], 0)

    def test_origin_token(self):
        ids = [self.a.pk, self.b.pk, self.c.pk, self.d.pk]
        token = make_token("proof", ids, self.c.pk)
        self.assertEqual(read_token(token, list(reversed(ids))), ("proof", self.c.pk))
        other = Player.objects.create(name="Eva")
        self.assertEqual(read_token(token, ids[:3] + [other.pk]), ("", None))
        self.assertEqual(read_token(token + "x", ids), ("", None))
        self.assertEqual(read_token(make_token("queue", ids), ids), ("queue", None))
        self.assertEqual(read_token(make_token("bogus", ids), ids), ("", None))

    def lineup_post(self, token, red_attacker=None):
        return {
            "blue_defender": self.a.pk, "blue_attacker": self.b.pk, "red_defender": self.c.pk,
            "red_attacker": (red_attacker or self.d).pk, "target_score": 10,
            "head_start_blue": 0, "head_start_red": 0, "quelle": token,
        }

    def test_new_match_view_reads_origin(self):
        self.client.force_login(self.anna_user)
        ids = [self.a.pk, self.b.pk, self.c.pk, self.d.pk]
        token = make_token("proof", ids, self.c.pk)
        url = reverse("kicker:new_match")
        get = self.client.get(url, {"blue_defender": self.a.pk, "blue_attacker": self.b.pk,
                                    "red_defender": self.c.pk, "red_attacker": self.d.pk, "quelle": token})
        self.assertContains(get, "Bewährungsprobe: Cem bekommt +10 Kickcoins")
        self.client.post(url, self.lineup_post(token))
        m = Match.objects.latest("id")
        self.assertEqual((m.origin, m.proof_player_id), (Match.ORIGIN_PROOF, self.c.pk))
        svc.abort(m.pk)
        # Changing the line-up drops the bonus.
        eva = Player.objects.create(name="Eva")
        self.client.post(url, self.lineup_post(token, red_attacker=eva))
        m = Match.objects.latest("id")
        self.assertEqual((m.origin, m.proof_player_id), ("", None))

    def test_views(self):
        m = svc.confirm(self.manual(), self.cem_user)
        self.client.force_login(self.anna_user)
        own = self.client.get(reverse("kicker:player", args=[self.a.pk]))
        self.assertContains(own, "Kickcoin-Konto")
        self.assertContains(own, "So verdienst du Kickcoins")
        self.assertContains(own, f"🪙 {coins.balance(self.a)}")
        other = self.client.get(reverse("kicker:player", args=[self.c.pk]))
        self.assertNotContains(other, "Kickcoin-Konto")
        self.assertContains(other, f"🪙 {coins.balance(self.c)}")
        detail = self.client.get(reverse("kicker:match", args=[m.pk]))
        self.assertContains(detail, "k-coin-chip")
        dash = self.client.get(reverse("kicker:dashboard"))
        self.assertContains(dash, f"🪙 {coins.balance(self.a)}")
