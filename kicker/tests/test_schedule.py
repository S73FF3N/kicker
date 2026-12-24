from collections import Counter
from datetime import date, datetime, timedelta
from io import StringIO
from unittest import mock
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from kicker.models import Availability, Match, MatchDay, Player, ScheduledMatch, ScheduleRun, Season
from kicker.services import schedule
from kicker.services.lineup import RuleError

from .test_api import make_member, make_admin

BERLIN = ZoneInfo("Europe/Berlin")
MON = date(2026, 11, 30)  # a Monday (in the past, so the test login session is still valid)
TUE, WED, THU, FRI, SAT, SUN = (MON + timedelta(days=i) for i in range(1, 7))
NEXT_MON = MON + timedelta(days=7)


def at(day, hour=10, minute=30):
    moment = datetime(day.year, day.month, day.day, hour, minute, tzinfo=BERLIN)
    return mock.patch("django.utils.timezone.now", return_value=moment)


class CalendarTests(TestCase):
    def test_weekdays_are_match_days_by_default(self):
        self.assertTrue(all(schedule.is_match_day(d) for d in (MON, TUE, WED, THU, FRI)))
        self.assertFalse(schedule.is_match_day(SAT))
        self.assertFalse(schedule.is_match_day(SUN))

    def test_admin_overrides_single_days(self):
        MatchDay.objects.create(date=WED, is_match_day=False, note="Feiertag")
        MatchDay.objects.create(date=SAT, is_match_day=True)
        self.assertEqual(schedule.next_match_days(MON, 6), [MON, TUE, THU, FRI, SAT, NEXT_MON])

    def test_switching_back_to_default_removes_the_override(self):
        schedule.set_match_day(WED, False, "Betriebsausflug")
        self.assertFalse(schedule.is_match_day(WED))
        schedule.set_match_day(WED, True)
        self.assertTrue(schedule.is_match_day(WED))
        self.assertFalse(MatchDay.objects.exists())


class PlanningTests(TestCase):
    def setUp(self):
        self.players = [Player.objects.create(name=n) for n in ("Anna", "Ben", "Cem", "Dana", "Eva", "Finn", "Gina", "Hugo")]

    def ready(self, day, players):
        for p in players:
            Availability.objects.create(player=p, date=day)

    def play(self, lineup, when, n=1):
        for _ in range(n):
            Match.objects.create(
                status=Match.FINISHED, mode=Match.MODE_MANUAL, score_blue=10, score_red=5, ended_at=when, started_at=when,
                blue_defender=lineup[0], blue_attacker=lineup[1], red_defender=lineup[2], red_attacker=lineup[3],
            )

    def test_two_provisional_matches_for_each_of_the_next_five_match_days(self):
        days = [TUE, WED, THU, FRI, NEXT_MON]
        for d in days + [SAT]:
            self.ready(d, self.players)
        with at(MON):
            planned = schedule.run_if_due()
        self.assertEqual(planned, 10)
        self.assertEqual(sorted(set(ScheduledMatch.objects.values_list("date", flat=True))), days)
        for d in days:
            self.assertEqual(ScheduledMatch.objects.filter(date=d).count(), 2)
        self.assertTrue(all(sm.status == ScheduledMatch.PROVISIONAL for sm in ScheduledMatch.objects.all()))

    def test_only_players_ready_on_that_day(self):
        ready = self.players[:5]
        self.ready(TUE, ready)
        with at(MON):
            schedule.run()
        ids = {p.pk for p in ready}
        for sm in ScheduledMatch.objects.filter(date=TUE):
            self.assertLessEqual(set(sm.lineup), ids)
        self.assertFalse(ScheduledMatch.objects.exclude(date=TUE).exists())  # nobody ready elsewhere

    def test_less_than_four_players_no_match(self):
        self.ready(TUE, self.players[:3])
        with at(MON):
            self.assertEqual(schedule.run(), 0)

    def test_eight_players_play_once_each(self):
        self.ready(TUE, self.players)
        with at(MON):
            schedule.run()
        seen = Counter(pid for sm in ScheduledMatch.objects.filter(date=TUE) for pid in sm.lineup)
        self.assertEqual(len(seen), 8)
        self.assertEqual(set(seen.values()), {1})

    def test_players_with_fewer_season_matches_first(self):
        a, b, c, d, e, f, g, h = self.players
        Season.objects.create(name="Winter", start_date=date(2026, 11, 15), end_date=date(2027, 2, 28))
        played = datetime(2026, 11, 28, 12, tzinfo=BERLIN)
        self.play([c, d, e, f], played, n=4)
        self.play([c, d, g, h], played, n=4)
        self.play([a, b, c, d], datetime(2026, 10, 1, 12, tzinfo=BERLIN), n=10)  # last season: does not count
        self.ready(TUE, [a, b, c, d, e, f])
        with at(MON):
            schedule.run()
        first = ScheduledMatch.objects.get(date=TUE, slot=1)
        self.assertIn(a.pk, first.lineup)
        self.assertIn(b.pk, first.lineup)
        self.assertNotIn(c.pk, first.lineup)
        self.assertNotIn(d.pk, first.lineup)
        self.assertTrue(any("wenige Saisonspiele" in r for r in first.reasons))

    def test_matches_spread_over_the_days(self):
        five = self.players[:5]
        for d in (TUE, WED, THU, FRI, NEXT_MON):
            self.ready(d, five)
        with at(MON):
            schedule.run()
        games = Counter(pid for sm in ScheduledMatch.objects.all() for pid in sm.lineup)
        self.assertEqual(sum(games.values()), 40)
        self.assertLessEqual(max(games.values()) - min(games.values()), 1)

    def test_runs_once_a_day_after_ten(self):
        self.ready(TUE, self.players[:4])
        with at(MON, 9, 59):
            self.assertIsNone(schedule.run_if_due())
        with at(MON, 10, 0):
            self.assertEqual(schedule.run_if_due(), 2)  # four players: two matches with mixed teams
        with at(MON, 15, 0):
            self.assertIsNone(schedule.run_if_due())
        self.assertEqual(ScheduleRun.objects.get().planned, 2)

    def test_next_run_overwrites_provisional_matches(self):
        self.ready(WED, self.players[:4])
        with at(MON):
            schedule.run()
        old = set(ScheduledMatch.objects.values_list("pk", flat=True))
        self.ready(WED, self.players[4:])
        with at(TUE):
            schedule.run()
        new = ScheduledMatch.objects.filter(date=WED)
        self.assertEqual(new.count(), 2)
        self.assertFalse(old & set(new.values_list("pk", flat=True)))

    def test_individual_matches_stay_and_take_a_slot(self):
        user = make_member("staff", is_staff=True)
        self.ready(WED, self.players)
        a, b, c, d = self.players[:4]
        with at(MON):
            own = schedule.schedule_individual(WED, [a, b, c, d], user)
            schedule.run()
        self.assertTrue(ScheduledMatch.objects.filter(pk=own.pk).exists())
        wed = ScheduledMatch.objects.filter(date=WED)
        self.assertEqual(wed.count(), 2)
        auto = wed.get(kind=ScheduledMatch.AUTO)
        self.assertEqual(auto.slot, 2)
        self.assertTrue(set(auto.lineup).isdisjoint(own.lineup))

    def test_today_is_only_filled_when_empty(self):
        self.ready(TUE, self.players)
        with at(MON):
            schedule.run()
        today = list(ScheduledMatch.objects.filter(date=TUE).values_list("pk", flat=True))
        with at(TUE, 11):
            schedule.run()  # TUE is today now: keeps its matches
        self.assertEqual(list(ScheduledMatch.objects.filter(date=TUE).values_list("pk", flat=True)), today)

        self.ready(WED, self.players[:4])
        with at(WED, 10, 5):
            schedule.run()  # nothing planned yesterday for WED (no one was ready then): fill today
        self.assertEqual(ScheduledMatch.objects.filter(date=WED).count(), 2)

    def test_cancelling_a_match_day_removes_its_matches(self):
        self.ready(TUE, self.players[:4])
        with at(MON):
            schedule.run()
            schedule.set_match_day(TUE, False, "Feiertag")
        self.assertFalse(ScheduledMatch.objects.exists())

    def test_command(self):
        self.ready(TUE, self.players[:4])
        out = StringIO()
        with at(MON, 8):
            call_command("kicker_schedule", stdout=out)
            self.assertIn("Nichts zu tun", out.getvalue())
            call_command("kicker_schedule", "--force", stdout=out)
        self.assertIn("2 vorläufige Spiele", out.getvalue())


class ConfirmationTests(TestCase):
    def setUp(self):
        self.users = [make_member(n) for n in ("anna", "ben", "cem", "dana")]
        self.players = [Player.objects.create(name=u.username.title(), user=u) for u in self.users]
        self.other = Player.objects.create(name="Eva", user=make_member("eva"))
        for p in self.players:
            Availability.objects.create(player=p, date=TUE)
        with at(MON):
            schedule.run()
        self.sm = ScheduledMatch.objects.get(slot=1)

    def test_confirm_only_on_match_day(self):
        with at(MON):
            with self.assertRaisesMessage(RuleError, "am Spieltag"):
                schedule.respond(self.sm.pk, self.players[0], self.users[0], True)

    def test_all_four_confirm(self):
        with at(TUE, 9):
            for p, u in zip(self.players[:3], self.users):
                sm = schedule.respond(self.sm.pk, p, u, True)
                self.assertEqual(sm.status, ScheduledMatch.PROVISIONAL)
            sm = schedule.respond(self.sm.pk, self.players[3], self.users[3], True)
        self.assertEqual(sm.status, ScheduledMatch.CONFIRMED)

    def test_only_for_yourself_and_only_if_you_play(self):
        with at(TUE):
            with self.assertRaisesMessage(RuleError, "nur für dich"):
                schedule.respond(self.sm.pk, self.players[1], self.users[0], True)
            with self.assertRaisesMessage(RuleError, "nicht mit"):
                schedule.respond(self.sm.pk, self.other, self.other.user, True)

    def test_decline_removes_the_match_and_frees_the_slot(self):
        with at(TUE, 9):
            schedule.respond(self.sm.pk, self.players[0], self.users[0], False, "krank")
        self.sm.refresh_from_db()
        self.assertEqual((self.sm.status, self.sm.declined_by, self.sm.decline_reason),
                         (ScheduledMatch.DECLINED, self.players[0], "krank"))
        with at(TUE, 9):
            with self.assertRaisesMessage(RuleError, "abgesagt"):
                schedule.respond(self.sm.pk, self.players[1], self.users[1], True)
        with at(TUE, 11):
            schedule.run()  # the job does not refill today's declined slot
        self.assertEqual(ScheduledMatch.objects.filter(date=TUE).count(), 2)
        with at(TUE, 12):
            new = schedule.schedule_individual(TUE, [self.players[1], self.other, self.players[2], self.players[3]],
                                               self.users[1], self.players[1])
        self.assertEqual(new.slot, 3)
        self.assertEqual(new.confirmed, [self.players[1].pk])
        self.assertEqual(new.status, ScheduledMatch.PROVISIONAL)

    def test_signing_off_on_the_day_declines(self):
        with at(TUE, 9):
            schedule.set_available(self.players[2], TUE, False)
        self.assertEqual(set(ScheduledMatch.objects.values_list("status", "declined_by")),
                         {(ScheduledMatch.DECLINED, self.players[2].pk)})


class ViewTests(TestCase):
    def setUp(self):
        self.user = make_member("anna")
        self.me = Player.objects.create(name="Anna", nickname="Anni", user=self.user)
        self.others = [Player.objects.create(name=n) for n in ("Ben", "Cem", "Dana")]
        self.client.force_login(self.user)

    def test_sign_up_and_calendar(self):
        with at(MON, 9):
            resp = self.client.post(reverse("kicker:match_day_ready", args=[TUE]), {"ready": "1"})
            self.assertRedirects(resp, reverse("kicker:match_day", args=[TUE]), fetch_redirect_response=False)
            self.assertTrue(Availability.objects.filter(player=self.me, date=TUE).exists())
            resp = self.client.post(reverse("kicker:match_day_ready", args=[SAT]), {"ready": "1"})
            self.assertFalse(Availability.objects.filter(date=SAT).exists())
            resp = self.client.get(reverse("kicker:calendar"))
        self.assertContains(resp, "Bereit")
        self.assertContains(resp, "kein Spieltag")
        self.assertFalse(ScheduleRun.objects.exists())  # before 10 o'clock

    def test_pages_trigger_the_daily_run_and_show_matches(self):
        for p in [self.me] + self.others:
            Availability.objects.create(player=p, date=TUE)
        with at(MON, 11):
            resp = self.client.get(reverse("kicker:calendar"))
        self.assertContains(resp, "vorläufig")
        self.assertEqual(ScheduledMatch.objects.count(), 2)
        with at(TUE, 9):
            resp = self.client.get(reverse("kicker:dashboard"))
            self.assertContains(resp, "Heute ist Spieltag")
            self.assertContains(resp, "Ich bin dabei")
            sm = ScheduledMatch.objects.get(slot=1)
            self.client.post(reverse("kicker:scheduled_answer", args=[sm.pk]), {"answer": "yes"})
            sm.refresh_from_db()
            self.assertEqual(sm.confirmed, [self.me.pk])
            resp = self.client.get(reverse("kicker:match_day", args=[TUE]))
        self.assertContains(resp, "warte auf die anderen")

    def test_staff_confirms_for_players_without_login_and_start_link(self):
        make_admin(self.user)
        self.user.is_staff = True
        self.user.save()
        for p in [self.me] + self.others:
            Availability.objects.create(player=p, date=TUE)
        with at(MON, 11):
            schedule.run()
        sm = ScheduledMatch.objects.get(slot=1)
        with at(TUE, 9):
            self.client.post(reverse("kicker:scheduled_answer", args=[sm.pk]), {"answer": "yes"})
            for p in self.others:
                self.client.post(reverse("kicker:scheduled_answer", args=[sm.pk]), {"answer": "yes", "player": p.pk})
            sm.refresh_from_db()
            self.assertEqual(sm.status, ScheduledMatch.CONFIRMED)
            resp = self.client.get(reverse("kicker:match_day", args=[TUE]))
        self.assertContains(resp, "bestätigt")
        self.assertContains(resp, reverse("kicker:new_match") + f"?blue_defender={sm.blue_defender_id}")

    def test_non_staff_cannot_answer_for_others_or_toggle_days(self):
        for p in [self.me] + self.others:
            Availability.objects.create(player=p, date=TUE)
        with at(MON, 11):
            schedule.run()
        sm = ScheduledMatch.objects.get(slot=1)
        with at(TUE, 9):
            self.client.post(reverse("kicker:scheduled_answer", args=[sm.pk]), {"answer": "no", "player": self.others[0].pk})
            sm.refresh_from_db()
            self.assertEqual(sm.declined_by, self.me)  # the player parameter is ignored: answered for herself
            self.client.post(reverse("kicker:match_day_toggle", args=[WED]), {"match_day": "0"})
        self.assertTrue(schedule.is_match_day(WED))

    def test_individual_match_form(self):
        with at(MON, 9):
            ids = [self.me.pk] + [p.pk for p in self.others]
            resp = self.client.post(reverse("kicker:match_day", args=[TUE]), dict(zip(
                ("blue_defender", "blue_attacker", "red_defender", "red_attacker"), ids)))
            self.assertRedirects(resp, reverse("kicker:match_day", args=[TUE]), fetch_redirect_response=False)
            sm = ScheduledMatch.objects.get()
            self.assertEqual((sm.kind, sm.status, sm.confirmed), (ScheduledMatch.INDIVIDUAL, ScheduledMatch.PROVISIONAL, []))
            resp = self.client.get(reverse("kicker:match_day", args=[TUE]))
            self.assertContains(resp, "Entfernen")
            self.client.post(reverse("kicker:scheduled_delete", args=[sm.pk]))
        self.assertFalse(ScheduledMatch.objects.exists())

    def test_staff_toggles_a_day(self):
        make_admin(self.user)
        self.user.is_staff = True
        self.user.save()
        with at(MON, 9):
            self.client.post(reverse("kicker:match_day_toggle", args=[SAT]), {"match_day": "1", "note": "Turnier"})
            resp = self.client.get(reverse("kicker:calendar"))
        self.assertTrue(schedule.is_match_day(SAT))
        self.assertContains(resp, "Turnier")


class ChallengeOnConfirmTests(TestCase):
    """Set a stake when confirming: the other team is challenged (services.wagers)."""

    def setUp(self):
        from kicker.models import CoinTransaction
        from kicker.services import wallet

        self.users = [make_member(n) for n in ("anna", "ben", "cem", "dana")]
        self.players = [Player.objects.create(name=u.username.title(), user=u) for u in self.users]
        for p in self.players:
            Availability.objects.create(player=p, date=TUE)
            wallet.book(p, 100, CoinTransaction.SHOP, "Startguthaben (Test)")
        with at(MON):
            schedule.run()
        self.sm = ScheduledMatch.objects.get(slot=1)
        self.by_id = {p.pk: (p, u) for p, u in zip(self.players, self.users)}
        self.order = [self.by_id[pid] for pid in self.sm.lineup]  # blue def, blue att, red def, red att

    def balance(self, player):
        from kicker.services import coins

        return coins.balance(player)

    def answer(self, i, **kw):
        p, u = self.order[i]
        return schedule.respond(self.sm.pk, p, u, True, **kw)

    def test_stake_creates_challenge_against_the_other_team(self):
        with at(TUE, 9):
            sm = self.answer(2, stake=20)
        c = sm.challenge
        self.assertEqual(c.created_by, self.order[2][0])
        self.assertEqual(c.partner, self.order[3][0])
        self.assertEqual({c.opponent_1_id, c.opponent_2_id}, set(self.sm.lineup[:2]))
        self.assertEqual(c.stake, 20)
        self.assertEqual(self.balance(self.order[2][0]), 80)
        self.assertIn(self.order[2][0].pk, sm.confirmed)

    def test_confirm_and_accept_until_all_four(self):
        from kicker.models import Challenge

        with at(TUE, 9):
            self.answer(0, stake=10)
            for i in (1, 2):
                self.answer(i, take_challenge=True)
            sm = self.answer(3, take_challenge=True)
        self.assertEqual(sm.status, ScheduledMatch.CONFIRMED)
        self.assertEqual(sm.challenge.status, Challenge.ACTIVE)
        self.assertTrue(all(self.balance(p) == 90 for p in self.players))

    def test_only_confirming_declines_the_challenge(self):
        from kicker.models import Challenge

        with at(TUE, 9):
            self.answer(0, stake=10)
            self.answer(1, take_challenge=True)
            sm = self.answer(2)  # just confirm
        self.assertEqual(sm.challenge.status, Challenge.DECLINED)
        self.assertIn(self.order[2][0].pk, sm.confirmed)
        self.assertTrue(all(self.balance(p) == 100 for p in self.players))
        with at(TUE, 9):
            sm = self.answer(3, stake=15)  # a new stake is possible again
        self.assertEqual(sm.challenge.stake, 15)

    def test_confirmed_earlier_answers_later(self):
        from kicker.models import Challenge

        with at(TUE, 9):
            self.answer(3)
            self.answer(0, stake=10)
            for i in (1, 2):
                self.answer(i, take_challenge=True)
            p, u = self.order[3]
            sm = schedule.answer_challenge(self.sm.pk, p, u, True)
        self.assertEqual(sm.challenge.status, Challenge.ACTIVE)

    def test_not_enough_coins_confirms_nothing(self):
        from kicker.models import CoinTransaction
        from kicker.services import wallet

        wallet.spend(self.order[1][0], 95, CoinTransaction.SHOP, "Test")
        with at(TUE, 9):
            self.answer(0, stake=10)
            with self.assertRaises(RuleError):
                self.answer(1, take_challenge=True)
        sm = ScheduledMatch.objects.get(pk=self.sm.pk)
        self.assertEqual(sm.confirmed, [self.order[0][0].pk])
        self.assertEqual(sm.challenge.accepted, [self.order[0][0].pk])

    def test_declining_the_match_refunds(self):
        from kicker.models import Challenge

        with at(TUE, 9):
            self.answer(0, stake=30)
            self.answer(1, take_challenge=True)
            p, u = self.order[2]
            sm = schedule.respond(self.sm.pk, p, u, False, "krank")
        self.assertEqual(sm.challenge.status, Challenge.CANCELLED)
        self.assertTrue(all(self.balance(p) == 100 for p in self.players))

    def test_no_stake_with_a_player_without_account(self):
        self.order[3][0].user = None
        self.order[3][0].save()
        with at(TUE, 9):
            with self.assertRaisesMessage(RuleError, "kein Einsatz"):
                self.answer(0, stake=10)

    def test_view(self):
        p, u = self.order[0]
        self.client.force_login(u)
        url = reverse("kicker:scheduled_answer", args=[self.sm.pk])
        with at(TUE, 9):
            resp = self.client.get(reverse("kicker:match_day", args=[TUE]))
            self.assertContains(resp, "Mit Einsatz")
            self.client.post(url, {"answer": "yes_stake", "stake": "25"})
            q, v = self.order[1]
            self.client.force_login(v)
            resp = self.client.get(reverse("kicker:match_day", args=[TUE]))
            self.assertContains(resp, "Dabei &amp; annehmen")
            self.assertContains(resp, "Nur bestätigen")
            self.client.post(url, {"answer": "yes_take"})
        self.sm.refresh_from_db()
        self.assertEqual(sorted(self.sm.challenge.accepted), sorted([p.pk, q.pk]))
        self.assertEqual(sorted(self.sm.confirmed), sorted([p.pk, q.pk]))
