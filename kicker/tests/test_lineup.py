from django.test import SimpleTestCase

from kicker.constants import ATTACK, BLUE, DEFENSE, RED
from kicker.services.lineup import GOAL, SWAP, Event, GameState, RuleError, replay

# blue: 1 (defense), 2 (attack) — red: 3 (defense), 4 (attack)
LINEUP = (1, 2, 3, 4)


def goal(team, scorer, shot="other"):
    return Event(kind=GOAL, team=team, scorer=scorer, shot_type=shot)


def swap(team):
    return Event(kind=SWAP, team=team)


class LineupTests(SimpleTestCase):
    def test_requires_four_distinct_players(self):
        with self.assertRaises(RuleError):
            GameState(1, 2, 3, 1)

    def test_goal_counts_and_records_position(self):
        state = GameState(*LINEUP)
        record = state.apply(goal(BLUE, 2, "snake"))
        self.assertEqual(state.score, {BLUE: 1, RED: 0})
        self.assertEqual(record.position, ATTACK)

    def test_forced_swap_after_five_own_goals(self):
        state = replay(LINEUP, [goal(BLUE, 2)] * 4)
        self.assertFalse(state.teams[BLUE].swapped)
        record = state.apply(goal(BLUE, 1))
        self.assertTrue(record.forced_swap)
        self.assertTrue(state.teams[BLUE].swapped)
        self.assertEqual(state.teams[BLUE].defender, 2)
        self.assertEqual(state.teams[BLUE].attacker, 1)
        # Positions after the swap are used for the next goal.
        self.assertEqual(state.apply(goal(BLUE, 1)).position, ATTACK)

    def test_swap_happens_only_once(self):
        state = replay(LINEUP, [goal(BLUE, 2)] * 9)
        self.assertEqual(state.teams[BLUE].defender, 2)
        self.assertEqual(sum(r.forced_swap for r in state.records), 1)

    def test_own_goals_count_towards_swap(self):
        # Red player 3 scores four own goals for blue, then blue scores once:
        # 5 goals on the scoreboard, blue swaps.
        events = [goal(BLUE, 3, "own")] * 4 + [goal(BLUE, 2)]
        state = replay(LINEUP, events)
        self.assertEqual(state.score[BLUE], 5)
        self.assertTrue(state.teams[BLUE].swapped)
        self.assertTrue(state.records[-1].forced_swap)

    def test_own_goal_can_trigger_swap(self):
        # Blue scores 4, then red's own goal makes it 5:0 -> blue swaps; red does not.
        events = [goal(BLUE, 2)] * 4 + [goal(BLUE, 4, "own")]
        state = replay(LINEUP, events)
        self.assertTrue(state.records[-1].forced_swap)
        self.assertEqual(state.teams[BLUE].defender, 2)
        self.assertFalse(state.teams[RED].swapped)

    def test_early_swap_counts_opponent_score_incl_own_goals(self):
        # Blue: 3 goals + 2 own goals by red = 5 (blue swaps); red trails 0:5 and may swap.
        events = [goal(BLUE, 2)] * 3 + [goal(BLUE, 3, "own")] * 2
        state = replay(LINEUP, events)
        self.assertTrue(state.can_swap(RED)[0])

    def test_lenient_replay_tolerates_old_rules(self):
        # Recorded under the old rule (own goals did not count for the swap):
        # under the new rule blue already swapped at 5:0, so the later bandino
        # by player 1 and the voluntary swap would be invalid. Lenient replay
        # (used for stored events) must still accept them.
        events = [goal(BLUE, 3, "own")] * 2 + [goal(BLUE, 2)] * 3 + [goal(BLUE, 1, "bandino")] * 2
        events += [goal(BLUE, 1), Event(kind=SWAP, team=BLUE)]
        with self.assertRaises(RuleError):
            replay(LINEUP, events)
        state = replay(LINEUP, events, lenient=True)
        self.assertEqual(state.score[BLUE], 8)

    def test_own_goal_must_be_scored_by_opponent(self):
        state = GameState(*LINEUP)
        with self.assertRaises(RuleError):
            state.apply(goal(BLUE, 1, "own"))

    def test_scorer_must_play_for_team(self):
        state = GameState(*LINEUP)
        with self.assertRaises(RuleError):
            state.apply(goal(BLUE, 3))

    def test_shot_type_position_rules(self):
        state = GameState(*LINEUP)
        with self.assertRaises(RuleError):
            state.apply(goal(BLUE, 2, "bandino"))  # attacker cannot bandino
        self.assertEqual(state.apply(goal(BLUE, 1, "bandino")).position, DEFENSE)

    def test_voluntary_swap_not_before_opponent_has_five(self):
        state = replay(LINEUP, [goal(BLUE, 2)] * 4)
        allowed, _ = state.can_swap(RED)
        self.assertFalse(allowed)
        with self.assertRaises(RuleError):
            state.apply(swap(RED))

    def test_voluntary_swap_allowed_for_trailing_team(self):
        state = replay(LINEUP, [goal(BLUE, 2)] * 5 + [goal(RED, 4)])
        allowed, _ = state.can_swap(RED)
        self.assertTrue(allowed)
        state.apply(swap(RED))
        self.assertEqual(state.teams[RED].defender, 4)
        # Red already swapped, so reaching 5 goals later triggers no second swap.
        for _ in range(4):
            state.apply(goal(RED, 3))
        self.assertEqual(state.teams[RED].defender, 4)

    def test_leading_team_may_not_swap_early(self):
        # Red scores 5 (forced swap); blue scores 4 plus 2 own goals by red -> 6:5.
        events = [goal(RED, 4)] * 5 + [goal(BLUE, 2)] * 4 + [goal(BLUE, 3, "own")] * 2
        # The own goal to 5:5 already triggers blue's forced swap.
        state = replay(LINEUP, events)
        self.assertEqual(state.score, {BLUE: 6, RED: 5})
        self.assertTrue(state.teams[BLUE].swap_forced)
        self.assertFalse(state.can_swap(BLUE)[0])

    def test_tied_team_may_not_swap_early(self):
        events = [goal(BLUE, 2)] * 5 + [goal(RED, 4)] * 4 + [goal(RED, 1, "own")]
        state = replay(LINEUP, events)
        self.assertEqual(state.score, {BLUE: 5, RED: 5})
        self.assertFalse(state.can_swap(RED)[0])

    def test_game_is_decided_at_target(self):
        state = replay(LINEUP, [goal(BLUE, 2)] * 10)
        self.assertTrue(state.decided)
        self.assertEqual(state.winner, BLUE)
        with self.assertRaises(RuleError):
            state.apply(goal(RED, 4))

    def test_short_game_to_five_does_not_swap_on_winning_goal(self):
        state = replay(LINEUP, [goal(BLUE, 2)] * 5, target=5)
        self.assertTrue(state.decided)
        self.assertFalse(state.records[-1].forced_swap)
