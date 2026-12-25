import unittest

from score import Answer, outcome


def passes(right_counts):
    return [{u: Answer(n < right, float(n < right)) for u, right in right_counts.items()} for n in range(5)]


def result(misled, data_sets, a=5, b=0, invalid=()):
    questions = {f"set/{i % data_sets}/q{i}": (a, b) for i in range(misled)}
    questions.update({f"set/other/q{i}": (5, 5) for i in range(20)})
    return outcome(passes({u: x for u, (x, _) in questions.items()}), passes({u: y for u, (_, y) in questions.items()}),
                   set(invalid))


class Rule(unittest.TestCase):
    def test_enough_at_ten_misled_from_five_data_sets(self):
        self.assertTrue(result(10, 5)["enough_misled"])

    def test_not_enough_at_nine(self):
        self.assertFalse(result(9, 5)["enough_misled"])

    def test_not_enough_from_four_data_sets(self):
        self.assertFalse(result(10, 4)["enough_misled"])

    def test_four_of_five_against_one_is_misled(self):
        self.assertEqual(len(result(10, 5, a=4, b=1)["misled"]), 10)

    def test_three_of_five_is_not_reliably_right(self):
        self.assertEqual(result(10, 5, a=3, b=0)["misled"], [])

    def test_two_of_five_is_not_reliably_wrong(self):
        self.assertEqual(result(10, 5, a=5, b=2)["misled"], [])

    def test_the_opposite_is_fixed_and_not_misled(self):
        found = result(10, 5, a=0, b=5)
        self.assertEqual((len(found["fixed"]), found["misled"], found["enough_misled"]), (10, [], False))

    def test_counts_the_misled_whose_ontology_is_marked_invalid(self):
        self.assertEqual(result(10, 5, invalid=["set/0"])["misled_with_an_ontology_marked_invalid"], 2)

    def test_reports_the_difference_and_the_changes(self):
        found = result(10, 5, a=5, b=0)
        self.assertEqual((found["average_score"], found["difference"]), ({"A": 100.0, "B": 66.7}, -33.3))
        self.assertEqual(found["answers_that_change_between_runs"], {"A": 0.0, "B": 0.0})

    def test_failed_sessions_alone_do_not_mislead(self):
        questions = {f"set/{i % 5}/q{i}": 5 for i in range(10)}
        for failed, expected in ((1, 10), (2, 0), (4, 0)):
            b = [{u: Answer(False, 0.0, failed=n < failed) for u in questions} for n in range(5)]
            found = outcome(passes(questions), b, set())
            self.assertEqual((len(found["misled"]), found["enough_misled"]), (expected, expected == 10), failed)
            self.assertEqual(found["answers_wrong_for_a_failed_session"], {"A": 0, "B": 10 * failed})

    def test_one_right_and_one_failed_could_have_been_two_right(self):
        questions = {f"set/{i % 5}/q{i}": 5 for i in range(10)}
        b = [{u: Answer(n == 0, float(n == 0), failed=n == 1) for u in questions} for n in range(5)]
        self.assertEqual(outcome(passes(questions), b, set())["misled"], [])

    def test_questions_of_one_data_set_count_as_one_when_judging_chance(self):
        shared = {f"set/0/q{i}": 5 for i in range(40)}
        apart = {f"set/{i}/q{i}": 5 for i in range(40)}
        p = [outcome(passes(q), passes({u: 0 for u in q}), set())["difference_p"] for q in (shared, apart)]
        self.assertEqual(p[0], 1.0)
        self.assertLess(p[1], 0.001)

    def test_reports_answers_from_sessions_that_wrote_only_some(self):
        b = [{"set/0/q": Answer(False, 0.0, partial=n < 2)} for n in range(5)]
        self.assertEqual(outcome(passes({"set/0/q": 5}), b, set())["answers_from_a_session_that_wrote_only_some"],
                         {"A": 0, "B": 2})


if __name__ == "__main__":
    unittest.main()
