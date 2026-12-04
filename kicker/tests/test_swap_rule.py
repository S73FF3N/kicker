"""Swap rule follows the scoreboard; matches recorded under the old rule still work."""

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from kicker.models import Match, MatchEvent, Player
from kicker.services import matches as svc

from .test_api import make_member


class SwapRuleTests(TestCase):
    def setUp(self):
        self.user = make_member()
        self.client.force_login(self.user)
        self.a, self.b, self.c, self.d = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana")]
        self.match = svc.create_live_match(
            blue_defender=self.a, blue_attacker=self.b, red_defender=self.c, red_attacker=self.d,
            target_score=10, user=self.user,
        )

    def test_own_goal_triggers_swap_in_live_state(self):
        for _ in range(4):
            svc.add_goal(self.match.pk, scorer_id=self.b.pk, shot_type="other", user=self.user)
        _, state = svc.add_goal(self.match.pk, scorer_id=self.d.pk, shot_type="own", user=self.user)
        data = svc.state_to_dict(self.match, state)
        self.assertTrue(data["events"][-1]["forced_swap"])
        self.assertTrue(data["teams"]["blue"]["swapped"])
        self.assertEqual(data["teams"]["blue"]["defender"]["id"], self.b.pk)

    def test_match_recorded_under_old_rule(self):
        # Old rule: 2 own goals did not count, so blue swapped only after Ben's
        # 5th goal (7:0); Anna then scored a bandino from defense.
        rows = [("own", self.d, "attack")] * 2 + [("other", self.b, "attack")] * 5 + [("bandino", self.b, "defense")]
        rows += [("other", self.a, "attack")] * 2
        for seq, (shot, scorer, pos) in enumerate(rows, start=1):
            MatchEvent.objects.create(
                match=self.match, seq=seq, kind="goal", team="blue", scorer=scorer,
                shot_type=shot, scorer_position=pos,
            )
        Match.objects.filter(pk=self.match.pk).update(
            status=Match.FINISHED, score_blue=10, score_red=0, ended_at=timezone.now()
        )
        call_command("kicker_recompute", stdout=open("/dev/null", "w"))
        resp = self.client.get(reverse("kicker:match", args=[self.match.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Bandino")
