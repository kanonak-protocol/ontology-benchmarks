"""Runs the passes DESIGN.md describes, with the benchmark's own harness, and scores nothing.

    python run.py --harness OntologyBench/harness --python .home/envs/agent/bin/python \
        --data OntologyBench-Data --lake eob-lake --out runs [--trial]

ANTHROPIC_API_KEY is read from the environment. Run it again to carry on where it stopped.
"""
import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PASSES = 5
AGENT = "claude-claude"
CONDITIONS = {"A": "none", "B": f"pred:{AGENT}"}
MODEL = "claude-opus-5-5"
# The agent under test runs code, so it is given only what it needs, never the caller's other credentials.
KEPT = ("PATH", "LANG", "ANTHROPIC_API_KEY", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy",
        "no_proxy", "NODE_EXTRA_CA_CERTS", "NODE_USE_ENV_PROXY", "SSL_CERT_FILE", "EOB_CLAUDE_BIN")
RUN_ONCE_MORE = {"timeout", "invalid", "no_output"}


def questions_with_an_ontology(data):
    with open(data / "predicted-ontologies/t1/summary.csv", encoding="utf-8") as rows:
        built = {(r["dataset"], r["unit"]) for r in csv.DictReader(rows)
                 if f"{r['method']}-{r['model']}" == AGENT and r["status"] in ("ok", "invalid")}
    lines = (data / "downstream/questions_blind.jsonl").read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    return [q for q in questions if (q["dataset"], q["unit"]) in built]


def environment(a, out):
    home = out / "agent-home"
    home.mkdir(parents=True, exist_ok=True)
    env = {name: os.environ[name] for name in KEPT if name in os.environ}
    env.update(HOME=str(home), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1",
               EOB_LAKE_DIR=str(a.lake), EOB_T1_DIR=str(a.data / "predicted-ontologies/t1"), EOB_DATA_DIR=str(a.data),
               EOB_PYTHON_BIN=str(a.python), EOB_CLI_MODEL_CLAUDE_CLAUDE=MODEL)
    return env


def harness(a, env, folder, ontology, blind):
    command = [str(a.python), "scripts/run_t2.py", "--methods", "claude", "--model", "claude", "--effort", "high",
               "--ontologies", ontology, "--max-batch-size", "5", "--timeout", "1800", "--jobs", str(a.jobs),
               "--questions", str(blind), "--out-dir", str(folder)] + (["--smoke"] if a.trial else [])
    subprocess.run(command, cwd=a.harness, env=env, check=True)


def sessions(folder):
    return {p.parent: json.loads(p.read_text(encoding="utf-8")) for p in folder.rglob("run.json")}


def failed_to_run(session):
    info = json.loads((session / "cli-info.json").read_text(encoding="utf-8"))
    return info["exit"] != 0 and not info["timed_out"]


def run_condition(a, env, out, name, condition, blind, expected):
    folder = out / name / condition
    done = folder / "done"
    if done.exists():
        return
    print(f"== {name}, condition {condition}", flush=True)
    harness(a, env, folder, CONDITIONS[condition], blind)
    again = [s for s, run in sessions(folder).items() if run["status"] in RUN_ONCE_MORE]
    first = out / "first-attempts" / name / condition
    again = [s for s in again if not (first / s.name).exists()]
    first.mkdir(parents=True, exist_ok=True)
    for session in again:
        shutil.move(session, first / session.name)
    if again:
        harness(a, env, folder, CONDITIONS[condition], blind)
    results = sessions(folder)
    broken = [s.name for s in results if failed_to_run(s)]
    if broken:
        sys.exit(f"Claude Code ended with an error in {len(broken)} sessions of {folder}, such as {broken[0]}, so they "
                 f"answer nothing about the ontology. Read their stderr.log and transcript.jsonl, put the cause right, "
                 f"delete those sessions' folders, and run this again.")
    asked = {uid for run in results.values() for uid in run["question_uids"]}
    if asked != expected:
        sys.exit(f"{folder} holds {len(asked)} questions, and {len(expected)} were expected: "
                 f"{sorted(expected ^ asked)[:5]}. Run this again to run what is missing.")
    models = {m for run in results.values() for m in run["models_used"]}
    if MODEL not in models:
        sys.exit(f"{folder} was to be answered by {MODEL}, and Claude Code says {sorted(models)} answered.")
    done.write_text(json.dumps({"sessions": len(results), "run_again": len(again), "models_used": sorted(models)}))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("harness", "python", "data", "lake", "out"):
        parser.add_argument(f"--{name}", required=True, type=lambda p: Path(p).expanduser().absolute())
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--trial", action="store_true", help="the harness's 12 trial questions, once, to measure cost")
    parser.add_argument("--units", nargs="*", help="only these data sets, to test this script")
    a = parser.parse_args()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY isn't set, and the agent under test needs it.")

    out = a.out / "trial" if a.trial else a.out
    out.mkdir(parents=True, exist_ok=True)
    questions = questions_with_an_ontology(a.data)
    if a.units:
        questions = [q for q in questions if q["unit"] in a.units]
    if a.trial:
        listed = subprocess.run([str(a.python), "-c", "import sys, json; sys.path[:0] = ['scripts', '.']; import run_t2; "
                                 "print(json.dumps(sorted(run_t2.SMOKE_QIDS)))"], cwd=a.harness, text=True, check=True,
                                stdout=subprocess.PIPE).stdout
        questions = [q for q in questions if q["uid"] in json.loads(listed)]
    blind = out / "questions.jsonl"
    blind.write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions), encoding="utf-8")
    env = environment(a, out)
    claude = env.get("EOB_CLAUDE_BIN", "claude")
    plan = {
        "questions": len(questions), "passes": 1 if a.trial else PASSES, "model": MODEL,
        "claude_code": subprocess.run([claude, "--version"], env=env, text=True, check=True,
                                      stdout=subprocess.PIPE).stdout.strip(),
        "harness": subprocess.run(["git", "rev-parse", "HEAD"], cwd=a.harness, text=True, check=True,
                                  stdout=subprocess.PIPE).stdout.strip(),
    }
    saved = out / "plan.json"
    if saved.exists() and json.loads(saved.read_text()) != plan:
        sys.exit(f"{saved} says {saved.read_text()}, and this run would be {json.dumps(plan)}. Every pass must run "
                 f"alike: put back what changed, or start again in another folder.")
    saved.write_text(json.dumps(plan, indent=1))
    expected = {q["uid"] for q in questions}
    for number in range(1, plan["passes"] + 1):
        for condition in CONDITIONS:
            run_condition(a, env, out, f"pass{number}", condition, blind, expected)
    cost = sum((run["usage_norm"].get("cost_usd") or 0) for run in sessions(out).values())
    print(f"Done: {plan['passes']} pass(es) of {len(questions)} questions in each condition, ${cost:.2f} by Claude "
          f"Code's own count.")


if __name__ == "__main__":
    main()
