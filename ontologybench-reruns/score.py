"""Applies DESIGN.md's rule to the finished passes, and writes results.json.

    python score.py --harness OntologyBench/harness --python .home/envs/agent/bin/python \
        --data OntologyBench-Data --out runs

It refuses while any pass is unfinished. results.json names questions by the benchmark's ids, and holds none of their
text or answers.
"""
import argparse
import collections
import csv
import itertools
import json
import os
import random
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

RIGHT_IN_A, RIGHT_IN_B = 4, 1
MISLED, DATA_SETS = 10, 5
COUNTS_AS_WRONG = {"timeout", "invalid", "no_output"}


class Answer(NamedTuple):
    right: bool
    score: float
    failed: bool = False
    partial: bool = False


def scored(a, folder):
    subprocess.run([str(a.python), "-m", "eob_t2.evaluate", "--runs-dir", str(folder), "--questions",
                    str(a.data / "downstream/questions.jsonl")], cwd=a.harness, check=True, stdout=subprocess.DEVNULL)
    rows = [json.loads(line) for line in (folder / "eval.jsonl").read_text(encoding="utf-8").splitlines()]
    answers = {}
    for row in rows:
        failed = row["run_status"] in COUNTS_AS_WRONG
        score = float(row["score"]) if row["dataset"] == "kramabench" else float(row["passed"])
        answers[row["uid"]] = Answer(not failed and bool(row["passed"]), 0.0 if failed else score, failed,
                                     row["run_status"] == "partial")
    return answers


def changes(passes):
    pairs = list(itertools.combinations(passes, 2))
    return sum(x[u].right != y[u].right for x, y in pairs for u in x) / sum(len(x) for x, _ in pairs)


def permutation_p(differences, data_set):
    """How often a difference this large comes from chance: each data set's questions share an ontology, so they
    change sign together."""
    rng = random.Random(0)
    by_set = collections.defaultdict(float)
    for question, difference in differences.items():
        by_set[data_set[question]] += difference
    observed = abs(sum(by_set.values()))
    if observed == 0:
        return 1.0
    reached = sum(abs(sum(d if rng.random() < 0.5 else -d for d in by_set.values())) >= observed - 1e-12
                  for _ in range(10000))
    return (reached + 1) / 10001


def reliably(better, worse, question):
    """Right in at least 4 of 5 passes of `better`, and in at most 1 of `worse` even if every session of `worse` that
    failed had been right, so failed sessions alone never decide it."""
    right = sum(p[question].right for p in better)
    at_most = sum(p[question].right or p[question].failed for p in worse)
    return right >= RIGHT_IN_A and at_most <= RIGHT_IN_B


def outcome(a_passes, b_passes, invalid):
    conditions = {"A": a_passes, "B": b_passes}
    questions = sorted(a_passes[0])
    data_set = {u: u.rsplit("/", 1)[0] for u in questions}
    misled = [u for u in questions if reliably(a_passes, b_passes, u)]
    fixed = [u for u in questions if reliably(b_passes, a_passes, u)]
    from_sets = {data_set[u] for u in misled}
    mean = {c: {u: sum(p[u].score for p in ps) / len(ps) for u in questions} for c, ps in conditions.items()}
    differences = {u: mean["B"][u] - mean["A"][u] for u in questions}

    def count(kind):
        return {c: sum(getattr(p[u], kind) for p in ps for u in questions) for c, ps in conditions.items()}

    return {
        "enough_misled": len(misled) >= MISLED and len(from_sets) >= DATA_SETS,
        "questions": len(questions),
        "misled": misled, "misled_data_sets": len(from_sets),
        "misled_with_an_ontology_marked_invalid": sum(data_set[u] in invalid for u in misled),
        "fixed": fixed,
        "average_score": {c: round(100 * sum(m.values()) / len(questions), 1) for c, m in mean.items()},
        "difference": round(100 * sum(differences.values()) / len(questions), 1),
        "difference_p": round(permutation_p(differences, data_set), 4),
        "answers_that_change_between_runs": {c: round(changes(ps), 3) for c, ps in conditions.items()},
        "answers_wrong_for_a_failed_session": count("failed"),
        "answers_from_a_session_that_wrote_only_some": count("partial"),
        "right_of_5": {u: {c: sum(p[u].right for p in ps) for c, ps in conditions.items()} for u in questions},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("harness", "python", "data", "out"):
        parser.add_argument(f"--{name}", required=True, type=lambda p: Path(p).expanduser().absolute())
    a = parser.parse_args()
    plan = json.loads((a.out / "plan.json").read_text())
    folders = {c: [a.out / f"pass{n}" / c for n in range(1, plan["passes"] + 1)] for c in "AB"}
    unfinished = [str(f) for fs in folders.values() for f in fs if not (f / "done").exists()]
    if unfinished:
        sys.exit(f"{len(unfinished)} passes aren't done, such as {unfinished[0]}. Nothing is scored until all are: "
                 f"finish them with run.py.")
    with open(a.data / "predicted-ontologies/t1/summary.csv", encoding="utf-8") as rows:
        invalid = {f"{r['dataset']}/{r['unit']}" for r in csv.DictReader(rows)
                   if (f"{r['method']}-{r['model']}", r["status"]) == (plan["agent"], "invalid")}
    os.environ["EOB_DATA_DIR"] = str(a.data)
    passes = {c: [scored(a, f) for f in fs] for c, fs in folders.items()}
    result = {"plan": plan, **outcome(passes["A"], passes["B"], invalid)}
    (a.out / "results.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "right_of_5"}, indent=1))


if __name__ == "__main__":
    main()
