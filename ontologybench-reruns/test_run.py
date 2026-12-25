import json
import tempfile
import unittest
from pathlib import Path

from run import answered_by_another, check_codex_sandbox, order, questions_with_an_ontology, set_aside_failures


class Failures(unittest.TestCase):
    def setUp(self):
        self.held = tempfile.TemporaryDirectory()
        self.folder, self.first = Path(self.held.name) / "pass1/A", Path(self.held.name) / "first-attempts/pass1/A"

    def tearDown(self):
        self.held.cleanup()

    def session(self, status):
        folder = self.folder / "config/s"
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps({"status": status}))
        return folder / "run.json"

    def test_a_first_failure_is_moved_to_run_again(self):
        run = self.session("timeout")
        self.assertEqual(set_aside_failures(self.folder, self.first), 1)
        self.assertFalse(run.exists())
        self.assertTrue((self.first / "s/run.json").exists())

    def test_a_second_failure_gets_no_third_try_however_often_it_is_restarted(self):
        for status in ("timeout", "no_output", "invalid"):
            with self.subTest(status):
                self.setUp()
                self.session(status)
                set_aside_failures(self.folder, self.first)
                run = self.session(status)
                for _ in range(3):
                    self.assertEqual(set_aside_failures(self.folder, self.first), 0)
                self.assertEqual(json.loads(run.read_text())["status"], "invalid")

    def test_answered_sessions_stay(self):
        for status in ("ok", "partial"):
            with self.subTest(status):
                self.setUp()
                run = self.session(status)
                self.assertEqual(set_aside_failures(self.folder, self.first), 0)
                self.assertEqual(json.loads(run.read_text()), {"status": status})


class Models(unittest.TestCase):
    def named(self, models, status="ok"):
        fine = {Path(f"s{n}"): {"models_used": ["right"], "status": "ok"} for n in range(3)}
        return answered_by_another({**fine, Path("odd"): {"models_used": models, "status": status}}, "right")

    def test_every_session_by_the_right_model(self):
        self.assertEqual(self.named(["right"]), [])

    def test_one_session_by_another_model(self):
        self.assertEqual(self.named(["other"]), ["odd: ['other']"])

    def test_one_session_switched_part_of_the_way(self):
        self.assertEqual(self.named(["other", "right"]), ["odd: ['other', 'right']"])

    def test_a_session_that_names_no_model(self):
        self.assertEqual(self.named([]), ["odd: no model"])

    def test_a_failed_session_may_name_none_but_not_another(self):
        self.assertEqual(self.named([], "invalid"), [])
        self.assertEqual(self.named(["other"], "invalid"), ["odd: ['other']"])


class Sandbox(unittest.TestCase):
    def check(self, inside="works", outside="reached", network="refused"):
        def run(*command):
            if command[0] != "codex":
                return outside
            return inside if "sh" in command else network
        check_codex_sandbox(run, "codex")

    def test_a_sandbox_that_works(self):
        self.check()

    def test_stops_where_a_command_does_not_run(self):
        with self.assertRaisesRegex(SystemExit, "should run a command.*\n.*loopback"):
            self.check(inside="bwrap: loopback: Failed")

    def test_stops_where_a_command_reaches_the_network(self):
        with self.assertRaisesRegex(SystemExit, "keep a command off the network"):
            self.check(network="reached")

    def test_stops_where_nothing_reaches_the_network_so_a_refusal_says_nothing(self):
        with self.assertRaisesRegex(SystemExit, "the only thing between"):
            self.check(outside="refused")


class Questions(unittest.TestCase):
    def data(self, held, ontology):
        t1 = Path(held) / "predicted-ontologies/t1"
        folder = t1 / "runs/codex-gpt/set-one/eob"
        folder.mkdir(parents=True)
        if ontology:
            (folder / "one.semantic_model.yaml").touch()
        (t1 / "summary.csv").write_text("method,model,dataset,unit,status,eob_dir\ncodex,gpt,set,one,ok,eob\n"
                                        "codex,gpt,set,two,no_output,\n")
        (Path(held) / "downstream").mkdir()
        (Path(held) / "downstream/questions_blind.jsonl").write_text(
            "".join(json.dumps({"uid": u, "dataset": "set", "unit": u}) + "\n" for u in ("one", "two")))
        return Path(held)

    def test_only_questions_whose_data_set_has_an_ontology(self):
        with tempfile.TemporaryDirectory() as held:
            found = questions_with_an_ontology(self.data(held, True), "codex-gpt")
            self.assertEqual([q["uid"] for q in found], ["one"])

    def test_refuses_an_ontology_that_is_not_there(self):
        with tempfile.TemporaryDirectory() as held, self.assertRaisesRegex(SystemExit, "1 of the 1 ontologies"):
            questions_with_an_ontology(self.data(held, False), "codex-gpt")


class Order(unittest.TestCase):
    def test_the_condition_that_goes_first_alternates(self):
        self.assertEqual([order(n) for n in range(1, 6)], ["AB", "BA", "AB", "BA", "AB"])


if __name__ == "__main__":
    unittest.main()
