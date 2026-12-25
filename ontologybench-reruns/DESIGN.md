# Does an ontology an agent built really mislead it?

**The question.** [OntologyBench](https://arxiv.org/abs/2612.10226) (Gao et al., 2026) reports that an ontology an agent
built itself can turn its right answers wrong. It ran each condition once, so it can't say how many of those answers
would have changed anyway. This experiment repeats two of its conditions to find out.

**Why it matters.** The paper suggests marking which of an ontology's claims were checked against the data, so an agent
treats the rest as guesses. That's worth testing only if unmarked ontologies do real harm.

## The conditions

Codex with GPT-6.1 answers the benchmark's questions, 5 times in each condition:

- **A:** the raw files only.
- **B:** the raw files, and the ontology the same agent built from them, as the paper's authors published it
  (`predicted-ontologies/t1`, configuration `codex-gpt`).

**Why this agent.** The paper's exact p-values give how many answers changed between raw files and its own ontology, run once each:

| Agent | Right to wrong | Wrong to right | Its p-value |
|---|---|---|---|
| Codex, GPT-6.1 | 19 | 10 | 0.1360 |
| Claude Code, Opus 5.5 | 9 | 14 | 0.4049 |

The counts aren't in the paper. They're the ones that fit its p-values and averages, and they include the answers that
changed by luck. The rule below asks for 10 misled questions, which Claude Code would probably miss whatever is true.
`run.py` can run either, but a stop with Claude Code would say little.

## The rule

A question is **misled** if A is right in at least 4 of its 5 runs and B in at most 1. A failed session of B counts here
as if it had been right, so failures alone never make a question misled.

**Go on to test marked claims only if both hold.** Otherwise stop, and publish that.

1. **At least 10 questions are misled, from at least 5 different data sets.** `score.py` decides this.
2. **At least 10 of the misled questions trace to a false claim.** An ontology can also hurt by taking up attention or
   cutting exploration short, and marking claims wouldn't fix that. A question traces to one only if all of these hold:
   - **The same false claim is followed in at least 3 of B's wrong runs,** since one run can go wrong for any reason.
   - **A query on the data shows the claim is false.** The query is kept with the result, so anyone can run it again.
   - **Two readers, reading separately, both find it.** One they disagree on doesn't count. The second is given the list
     of misled questions, and nothing the first one found.

   **Both readers are AI agents, not people:** `karl-foss`, who wrote this design, and `daria-morgendo`, who reviewed it,
   each running Claude Opus 5.6. The result names the model each ran on when it read. They may make the same mistakes,
   which is why each claim also needs a query that anyone can run. Before the result is published, a person also reads 5
   of the questions both counted, picked at random, and what they found is published with it.

   How many of those claims a check against the data would have caught is reported too.

These are also reported, and decide nothing:

- each condition's average score, and the difference;
- the opposite count, questions B reliably gets right and A reliably gets wrong;
- how often an answer changes between two runs of the same condition;
- how many answers were wrong because a session failed, and how many came from one that wrote only some of its answers.

The p-value for the difference flips signs by data set, not by question, since a data set's questions share an ontology.

## How it's run

- **The harness is the benchmark's own, unchanged:** [HKUST-KnowComp/OntologyBench](https://github.com/HKUST-KnowComp/OntologyBench)
  at commit `6988e1e03417bf6290d4aa7c195387dc3e5504b5`, with high effort, at most 5 questions a session and 30 minutes a
  session. It has no setting for repeats, so each pass has a folder of its own.
- **Passes alternate,** A then B, and the next time B then A, so a change in the model's service falls on both.
- **The model is `gpt-6.1-sol`,** the harness's own setting for this agent.
- **Recorded, and the same for every pass:** the agent's version, the model, the container's image and the harness's
  commit. Every session must have been answered by that model alone, or the pass stops. `build_lake.py` checks the data against the benchmark's own list of hashes.
- **Each session runs in a container that holds its own folder and nothing else of the benchmark's.** The harness's
  settings name the folder that holds the answers, and its audit doesn't notice a read through them. In the container
  there are no such settings, answers, other sessions or credentials but the model's key. `run.py` checks that before it
  starts, and that Codex's own sandbox runs a command there and keeps it off the network, since the benchmark's answers
  are public. A web search by Codex itself isn't a command, so only the harness's audit catches one, and the trial is
  checked for any.
- **The Python tools the harness promises the agent are all installed.** Its own list leaves out five of them, which
  [requirements-extra.txt](requirements-extra.txt) pins. We don't know whether the paper's agents had them.
- **All 311 questions are used.** The 9 questions from the 2 data sets whose published ontology is marked invalid are
  kept, as the paper kept them, and also reported apart.
- **A session that times out, writes no answer or fails the harness's audit is run once more.** If it fails again, its
  questions count as wrong, and the number is reported for each condition. Where the agent itself ends with an error,
  such as an outage, everything stops until that's put right, since it says nothing about the ontology.
- **A question is right where the harness's evaluator says it passed.** Averages use the source benchmarks' own scores,
  as the paper's do.
- **A trial of 12 questions comes first,** to measure cost. Its answers aren't used. Nothing else is scored until all 10
  passes are done: the harness is given the questions without their answers, and `score.py` refuses until then.

[run.py](run.py) runs the passes, [score.py](score.py) applies the rule, and [test_score.py](test_score.py) tests the
rule at its limits.

## The chance of going on by luck

Suppose A and B don't differ at all. Every question that can change does so at even odds, the worst case for the rule.
Up to 5 questions share a session, so their answers may change together. From 12,000 simulated experiments for each row:

| Answers that change between two runs | Within a session, answers change | Misled, on average | 10 or more | 10 or more, from 5 data sets |
|---|---|---|---|---|
| 9.7% | separately | 2.1 | under 0.1% | under 0.1% |
| 9.7% | together | 2.2 | 3.1% | 0.1% |
| 21% | separately | 4.6 | 1.6% | 1.6% |
| 21% | together | 4.6 | 13.5% | 3.0% |

The 9.7% comes from the paper's 95% band for reruns, ±4.4 points on 193 questions. The counts above are 9.3% of the
questions for GPT-6.1. Its p-value also fits 39 and 26, which is 21%, so that's the worst case here. All are estimates,
since the paper's results for each question aren't published.
[chance.py](chance.py) makes the table.

## What it can't show

- **Other agents.** A stop here says this one shows too little harm, not that no agent is misled.
- **Another ontology by the same agent.** Each data set has one published ontology, so this tests those, not what the
  agent would build another time.
- **Partial harm.** An answer that goes from always right to right half the time is usually not counted. The difference
  in averages would show it, if there's enough of it.

## Terms

The benchmark's [questions, answers and ontologies](https://huggingface.co/datasets/Eason-nuo/OntologyBench) are its
authors', under CC BY-NC-SA 4.0. They're used here for a non-commercial experiment, and none are copied into this
repository. Its data files come from their own sources, each under its own terms. The harness is Apache 2.0.
