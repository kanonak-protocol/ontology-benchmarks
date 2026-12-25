"""Runs the passes DESIGN.md describes, with the benchmark's own harness, and scores nothing.

    podman build -t ontology-test-agent .
    python run.py --agent codex-gpt --binary path/to/bin/codex --harness OntologyBench/harness \
        --python .home/envs/agent/bin/python --data OntologyBench-Data --lake eob-lake --out runs [--trial]

Each session of the agent runs in a container of that image, which holds the session's own folder and nothing else of
the benchmark's. --binary is the agent's native program: for Codex, bin/codex in the vendor folder of its npm package.
The agent's key is read from the environment, as CODEX_API_KEY or ANTHROPIC_API_KEY. Run it again to carry on where it
stopped.
"""
import argparse
import csv
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PASSES = 5
AGENTS = {
    "codex-gpt": {"method": "codex", "family": "gpt", "model": "gpt-6.1-sol", "key": "CODEX_API_KEY"},
    "claude-claude": {"method": "claude", "family": "claude", "model": "claude-opus-5-5", "key": "ANTHROPIC_API_KEY"},
}
IMAGE = "localhost/ontology-test-agent:latest"
SESSION_SECONDS = 1800
# What the harness tells the agent its Python has.
TOOLS = ("pandas", "pyarrow", "duckdb", "openpyxl", "scipy", "sklearn", "cdflib", "pyogrio", "geopandas")
# Certificates and the proxy are this computer's way to the agent's model.
CERTIFICATES = ("/etc/ssl/certs", "/usr/share/ca-certificates", "/usr/local/share/ca-certificates")
NETWORK = ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy", "SSL_CERT_FILE",
           "NODE_EXTRA_CA_CERTS", "NODE_USE_ENV_PROXY")
REACHES = """
import urllib.error, urllib.request
try:
    urllib.request.urlopen("https://huggingface.co", timeout=10)
    print("reached")
except urllib.error.HTTPError:
    print("reached")
except OSError:
    print("refused")
"""
FAILED = {"timeout", "invalid", "no_output"}
# The harness starts this as if it were the agent, in the session's folder. Each session gets a home folder of its own,
# so it can't read another's, and its log is then put where the harness looks for it, after a timeout too.
START = """#!/bin/bash
trap : TERM
own=$(mktemp -d {homes}/XXXXXX)
{container} "$@"
code=$?
if [ -d "$own/.codex/sessions" ]; then mkdir -p {home}/.codex && cp -r "$own/.codex/sessions" {home}/.codex/; fi
rm -rf "$own"
exit $code
"""


def questions_with_an_ontology(data, agent):
    with open(data / "predicted-ontologies/t1/summary.csv", encoding="utf-8") as rows:
        built = {(r["dataset"], r["unit"]): r["eob_dir"] for r in csv.DictReader(rows)
                 if f"{r['method']}-{r['model']}" == agent and r["status"] in ("ok", "invalid")}
    lines = (data / "downstream/questions_blind.jsonl").read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    questions = [q for q in questions if (q["dataset"], q["unit"]) in built]
    folders = {data / f"predicted-ontologies/t1/runs/{agent}/{q['dataset']}-{q['unit']}" / built[q["dataset"], q["unit"]]
               for q in questions}
    absent = sorted(str(f) for f in folders if not list(f.glob("*.semantic_model.yaml")))
    if absent:
        sys.exit(f"{len(absent)} of the {len(folders)} ontologies aren't in {data}, such as {absent[0]}, and the "
                 f"harness would run condition B without them and not say so. Download predicted-ontologies/t1/runs/"
                 f"{agent}.")
    return questions


def container(a, agent, home, session, own_home):
    """The command that starts the agent's program where it sees its session's folder and its own home, and no more."""
    # Codex keeps the programs it needs beside its bin folder.
    program = a.binary.parents[1] if agent["method"] == "codex" else a.binary
    read_only = [program, a.python.parents[1], *(p for p in CERTIFICATES if Path(p).exists())]
    path = f"{a.python.parent}:/usr/local/bin:/usr/bin:/bin"
    podman = {name: os.environ[name] for name in ("HOME", "XDG_RUNTIME_DIR") if name in os.environ}
    return ["env", *(f"{name}={value}" for name, value in podman.items()),
            "podman", "run", "--rm", "--init", "--network=host", "--pull=never", f"--timeout={SESSION_SECONDS + 60}",
            f"--volume={session}:{session}", f"--volume={own_home}:{home}", f"--workdir={session}",
            *(f"--volume={p}:{p}:ro" for p in read_only),
            f"--env=HOME={home}", f"--env=PATH={path}", "--env=DISABLE_AUTOUPDATER=1",
            "--env=CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1", f"--env={agent['key']}",
            *(f"--env={name}" for name in NETWORK if name in os.environ), IMAGE]


def check_codex_sandbox(run, codex):
    """Stops unless Codex's own sandbox runs a command and keeps it off the network, as the harness asks of it. Without
    the first every command fails, in both conditions, and only the scores show it. The benchmark's answers are public,
    so without the second a command could fetch them. The same command must get through outside the sandbox, or its
    refusal inside would say nothing."""
    ask = ["python3", "-c", REACHES]
    sandboxed = [codex, "sandbox", "-c", 'sandbox_mode="workspace-write"', "-c",
                 "sandbox_workspace_write.network_access=false"]
    for name, command, expected in (
            ("run a command", [*sandboxed, "sh", "-c", "echo works > tried && cat tried"], "works"),
            ("be the only thing between a command and the network", ask, "reached"),
            ("keep a command off the network", [*sandboxed, *ask], "refused")):
        said = run(*command)
        if said.splitlines()[-1:] != [expected]:
            sys.exit(f"Codex's sandbox should {name} in its container, and trying it should end in {expected!r}. It "
                     f"said:\n{said}")


def refuse_a_leak(a, agent, home):
    """Stops unless a session's container is without the benchmark's folders and settings, and can run its tools."""
    with tempfile.TemporaryDirectory(dir=a.out) as session, tempfile.TemporaryDirectory(dir=a.out) as own_home:
        look = "; ".join(f"[ ! -e {shlex.quote(str(p))} ] || echo it can see {shlex.quote(str(p))}"
                         for p in (a.data, a.lake, a.harness, a.out / "plan.json", Path.home() / ".ssh"))
        found = subprocess.run([*container(a, agent, home, session, own_home), "sh", "-c",
                                f"{look}; env | grep ^EOB_; python -c 'import {', '.join(TOOLS)}' 2>&1"],
                               text=True, stdout=subprocess.PIPE).stdout.strip()
        version = subprocess.run([*container(a, agent, home, session, own_home), a.binary, "--version"], text=True,
                                 check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.strip()
        if agent["method"] == "codex":
            check_codex_sandbox(lambda *command: subprocess.run(
                [*container(a, agent, home, session, own_home), *command], text=True, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT).stdout.strip(), a.binary)
    if found:
        sys.exit(f"The agent's container should hold only its session and run the harness's Python tools, and:\n{found}")
    return version


def environment(a, agent, out):
    home = out / "agent-home"
    homes = out / "homes"
    for folder in (home, homes):
        folder.mkdir(parents=True, exist_ok=True)
    version = refuse_a_leak(a, agent, home)
    # The session's folder is the one the harness starts it in, and its home is the script's own.
    command = shlex.join(map(str, [*container(a, agent, home, "@session@", "@own@"), a.binary]))
    start = out / "start-agent"
    start.write_text(START.format(homes=shlex.quote(str(homes)), home=shlex.quote(str(home)),
                                  container=command.replace("@session@", '"$PWD"').replace("@own@", '"$own"')),
                     encoding="utf-8")
    start.chmod(0o755)
    env = {name: os.environ[name] for name in ("PATH", "LANG", *NETWORK, agent["key"]) if name in os.environ}
    env.update({"HOME": str(home), "EOB_LAKE_DIR": str(a.lake), "EOB_DATA_DIR": str(a.data),
                "EOB_T1_DIR": str(a.data / "predicted-ontologies/t1"), "EOB_PYTHON_BIN": str(a.python),
                f"EOB_{agent['method'].upper()}_BIN": str(start),
                f"EOB_CLI_MODEL_{agent['method'].upper()}_{agent['family'].upper()}": agent["model"]})
    return env, version


def harness(a, agent, env, folder, ontology, blind):
    command = [str(a.python), "scripts/run_t2.py", "--methods", agent["method"], "--model", agent["family"],
               "--effort", "high", "--ontologies", ontology, "--max-batch-size", "5", "--timeout", str(SESSION_SECONDS),
               "--jobs", str(a.jobs), "--questions", str(blind), "--out-dir", str(folder)]
    subprocess.run(command + (["--smoke"] if a.trial else []), cwd=a.harness, env=env, check=True)


def sessions(folder):
    return {p.parent: json.loads(p.read_text(encoding="utf-8")) for p in folder.rglob("run.json")}


def ended_in_error(session):
    info = json.loads((session / "cli-info.json").read_text(encoding="utf-8"))
    return info["exit"] != 0 and not info["timed_out"]


def answered_by_another(results, model):
    """The sessions that name any model but `model`, or none, and what they name. One that failed twice may name none:
    it was stopped, and its answers count as wrong."""
    return [f"{session.name}: {run['models_used'] or 'no model'}" for session, run in results.items()
            if set(run["models_used"]) != {model} and (run["models_used"] or run["status"] not in FAILED)]


def set_aside_failures(folder, first):
    """Moves each session that failed for the first time to `first`, for the harness to run once more. One that failed
    again is marked invalid, a status the harness never runs again, however often this script is restarted."""
    moved = 0
    for session, run in sessions(folder).items():
        if run["status"] not in FAILED:
            continue
        if (first / session.name).exists():
            if run["status"] != "invalid":
                run.update(status="invalid", failed_twice_with=run["status"])
                (session / "run.json").write_text(json.dumps(run, indent=1, ensure_ascii=False), encoding="utf-8")
        else:
            first.mkdir(parents=True, exist_ok=True)
            shutil.move(session, first / session.name)
            moved += 1
    return moved


def run_condition(a, agent, env, out, name, condition, blind, expected):
    folder = out / name / condition
    done = folder / "done"
    if done.exists():
        return
    print(f"== {name}, condition {condition}", flush=True)
    ontology = "none" if condition == "A" else f"pred:{a.agent}"
    first = out / "first-attempts" / name / condition

    def once():
        harness(a, agent, env, folder, ontology, blind)
        broken = [s for s in sessions(folder) if ended_in_error(s)]
        errors = out / "errors" / name / condition
        for session in broken:
            errors.mkdir(parents=True, exist_ok=True)
            shutil.move(session, errors / f"{session.name}-{len(list(errors.iterdir()))}")
        if broken:
            sys.exit(f"{a.agent} ended with an error in {len(broken)} sessions, such as {broken[0].name}. That "
                     f"answers nothing about the ontology, so they're set aside in {errors}. Read their stderr.log and "
                     f"transcript.jsonl, put the cause right, and run this again.")
        return set_aside_failures(folder, first)

    if folder.exists():
        set_aside_failures(folder, first)
    if once():
        once()
    results = sessions(folder)
    wrong = [s.name for s, run in results.items() if bool(run["ontology_files"]) != (condition == "B")]
    if wrong:
        sys.exit(f"In condition {condition}, {len(wrong)} sessions of {folder} were "
                 f"{'not given' if condition == 'B' else 'given'} an ontology, such as {wrong[0]}. Delete them, put the "
                 f"cause right, and run this again.")
    asked = {uid for run in results.values() for uid in run["question_uids"]}
    if asked != expected:
        sys.exit(f"{folder} holds {len(asked)} questions, and {len(expected)} were expected: "
                 f"{sorted(expected ^ asked)[:5]}. Run this again to run what is missing.")
    others = answered_by_another(results, agent["model"])
    if others:
        sys.exit(f"Every session of {folder} was to be answered by {agent['model']} alone, and {len(others)} say "
                 f"otherwise, such as {others[0]}. Find out why, delete those sessions, and run this again.")
    run_again = len(list(first.iterdir())) if first.exists() else 0
    done.write_text(json.dumps({"sessions": len(results), "run_again": run_again}))


def order(number):
    return "AB" if number % 2 else "BA"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agent", required=True, choices=sorted(AGENTS))
    for name in ("binary", "harness", "python", "data", "lake", "out"):
        parser.add_argument(f"--{name}", required=True, type=lambda p: Path(p).expanduser().absolute())
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--trial", action="store_true", help="the harness's 12 trial questions, once, to measure cost")
    parser.add_argument("--units", nargs="*", help="only these data sets, to test this script")
    a = parser.parse_args()
    agent = AGENTS[a.agent]
    if not os.environ.get(agent["key"]):
        sys.exit(f"{agent['key']} isn't set, and the agent under test needs it.")

    out = a.out / "trial" if a.trial else a.out
    out.mkdir(parents=True, exist_ok=True)
    questions = questions_with_an_ontology(a.data, a.agent)
    if a.units:
        questions = [q for q in questions if q["unit"] in a.units]
    if a.trial:
        listed = subprocess.run([str(a.python), "-c", "import sys, json; sys.path[:0] = ['scripts', '.']; import run_t2; "
                                 "print(json.dumps(sorted(run_t2.SMOKE_QIDS)))"], cwd=a.harness, text=True, check=True,
                                stdout=subprocess.PIPE).stdout
        questions = [q for q in questions if q["uid"] in json.loads(listed)]
    blind = out / "questions.jsonl"
    blind.write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions), encoding="utf-8")
    env, version = environment(a, agent, out)
    plan = {
        "agent": a.agent, "questions": len(questions), "passes": 1 if a.trial else PASSES, "model": agent["model"],
        "agent_version": version,
        "image": subprocess.run(["podman", "image", "inspect", "--format", "{{.Id}}", IMAGE], text=True, check=True,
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
        for condition in order(number):
            run_condition(a, agent, env, out, f"pass{number}", condition, blind, expected)
    used = [run["usage_norm"] for run in sessions(out).values()]
    print(f"Done: {plan['passes']} pass(es) of {len(questions)} questions in each condition, with "
          f"{sum(u.get('input_total') or 0 for u in used):,} tokens in, "
          f"{sum(u.get('cache_read') or 0 for u in used):,} of them read from a cache, and "
          f"{sum(u.get('output_total') or 0 for u in used):,} out. By the agent's own count, "
          f"${sum(u.get('cost_usd') or 0 for u in used):.2f}, where it gives one.")


if __name__ == "__main__":
    main()
