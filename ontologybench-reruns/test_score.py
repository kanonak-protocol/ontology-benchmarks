import unittest

from score import outcome


def passes(right_counts):
    return [{u: (n < right, float(n < right), False) for u, right in right_counts.items()} for n in range(5)]


def result(misled, data_sets, a=5, b=0, invalid=()):
    questions = {f"set/{i % data_sets}/q{i}": (a, b) for i in range(misled)}
    questions.update({f"set/other/q{i}": (5, 5) for i in range(20)})
    return outcome(passes({u: x for u, (x, _) in questions.items()}), passes({u: y for u, (_, y) in questions.items()}),
                   set(invalid))


class Rule(unittest.TestCase):
    def test_goes_on_at_ten_misled_from_five_data_sets(self):
        self.assertTrue(result(10, 5)["go_on"])

    def test_stops_at_nine_misled(self):
        self.assertFalse(result(9, 5)["go_on"])

    def test_stops_at_four_data_sets(self):
        self.assertFalse(result(10, 4)["go_on"])

    def test_four_of_five_against_one_is_misled(self):
        self.assertEqual(len(result(10, 5, a=4, b=1)["misled"]), 10)

    def test_three_of_five_is_not_reliably_right(self):
        self.assertEqual(result(10, 5, a=3, b=0)["misled"], [])

    def test_two_of_five_is_not_reliably_wrong(self):
        self.assertEqual(result(10, 5, a=5, b=2)["misled"], [])

    def test_the_opposite_is_fixed_and_not_misled(self):
        found = result(10, 5, a=0, b=5)
        self.assertEqual((len(found["fixed"]), found["misled"], found["go_on"]), (10, [], False))

    def test_counts_the_misled_whose_ontology_is_marked_invalid(self):
        self.assertEqual(result(10, 5, invalid=["set/0"])["misled_with_an_ontology_marked_invalid"], 2)

    def test_reports_the_difference_and_the_changes(self):
        found = result(10, 5, a=5, b=0)
        self.assertEqual((found["average_score"], found["difference"]), ({"A": 100.0, "B": 66.7}, -33.3))
        self.assertEqual(found["answers_that_change_between_runs"], {"A": 0.0, "B": 0.0})


if __name__ == "__main__":
    unittest.main()
