"""Applies DESIGN.md's rule to the finished passes, and writes results.json.

    python score.py --harness OntologyBench/harness --python .home/envs/agent/bin/python \
        --data OntologyBench-Data --out runs

It refuses while any pass is unfinished. results.json names questions by the benchmark's ids, and holds none of their
text or answers.
"""
import argparse
import csv
import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

RIGHT_IN_A, RIGHT_IN_B = 4, 1
MISLED, DATA_SETS = 10, 5
COUNTS_AS_WRONG = {"timeout", "invalid", "no_output"}


def scored(a, folder):
    subprocess.run([str(a.python), "-m", "eob_t2.evaluate", "--runs-dir", str(folder), "--questions",
                    str(a.data / "downstream/questions.jsonl")], cwd=a.harness, check=True, stdout=subprocess.DEVNULL)
    rows = [json.loads(line) for line in (folder / "eval.jsonl").read_text(encoding="utf-8").splitlines()]
    answers = {}
    for row in rows:
        failed = row["run_status"] in COUNTS_AS_WRONG
        score = float(row["score"]) if row["dataset"] == "kramabench" else float(row["passed"])
        answers[row["uid"]] = (not failed and bool(row["passed"]), 0.0 if failed else score, failed)
    return answers


def changes(passes):
    pairs = list(itertools.combinations(passes, 2))
    return sum(x[u][0] != y[u][0] for x, y in pairs for u in x) / sum(len(x) for x, _ in pairs)


def permutation_p(differences):
    import random
    rng = random.Random(0)
    observed = abs(sum(differences))
    if observed == 0:
        return 1.0
    reached = sum(abs(sum(d if rng.random() < 0.5 else -d for d in differences)) >= observed - 1e-12
                  for _ in range(10000))
    return (reached + 1) / 10001


def outcome(a_passes, b_passes, invalid):
    questions = sorted(a_passes[0])
    right = {u: (sum(p[u][0] for p in a_passes), sum(p[u][0] for p in b_passes)) for u in questions}
    data_set = {u: u.rsplit("/", 1)[0] for u in questions}
    misled = [u for u, (x, y) in right.items() if x >= RIGHT_IN_A and y <= RIGHT_IN_B]
    fixed = [u for u, (x, y) in right.items() if y >= RIGHT_IN_A and x <= RIGHT_IN_B]
    from_sets = {data_set[u] for u in misled}
    mean = {c: {u: sum(p[u][1] for p in ps) / len(ps) for u in questions} for c, ps in (("A", a_passes), ("B", b_passes))}
    differences = [mean["B"][u] - mean["A"][u] for u in questions]
    return {
        "go_on": len(misled) >= MISLED and len(from_sets) >= DATA_SETS,
        "questions": len(questions),
        "misled": misled, "misled_data_sets": len(from_sets),
        "misled_with_an_ontology_marked_invalid": sum(data_set[u] in invalid for u in misled),
        "fixed": fixed,
        "average_score": {c: round(100 * sum(m.values()) / len(questions), 1) for c, m in mean.items()},
        "difference": round(100 * sum(differences) / len(questions), 1),
        "difference_p": round(permutation_p(differences), 4),
        "answers_that_change_between_runs": {"A": round(changes(a_passes), 3), "B": round(changes(b_passes), 3)},
        "answers_wrong_for_a_failed_session": {c: sum(p[u][2] for p in ps for u in questions)
                                               for c, ps in (("A", a_passes), ("B", b_passes))},
        "right_of_5": {u: {"A": x, "B": y} for u, (x, y) in right.items()},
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
                   if (r["method"], r["model"], r["status"]) == ("claude", "claude", "invalid")}
    os.environ["EOB_DATA_DIR"] = str(a.data)
    passes = {c: [scored(a, f) for f in fs] for c, fs in folders.items()}
    result = {"plan": plan, **outcome(passes["A"], passes["B"], invalid)}
    (a.out / "results.json").write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "right_of_5"}, indent=1))


if __name__ == "__main__":
    main()
