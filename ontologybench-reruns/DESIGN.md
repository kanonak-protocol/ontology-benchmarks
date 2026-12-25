# Does an ontology an agent built really mislead it?

**The question.** [OntologyBench](https://arxiv.org/abs/2612.10226) (Gao et al., 2026) reports that an ontology an agent
built itself can turn its right answers wrong. It ran each condition once, so it can't say how many of those answers
would have changed anyway. This experiment repeats two of its conditions to find out.

**Why it matters.** The paper suggests marking which of an ontology's claims were checked against the data, so an agent
treats the rest as guesses. That's worth testing only if unmarked ontologies do real harm.

## The conditions

Claude Code with Claude Opus 5.5 answers the benchmark's questions, 5 times in each condition:

- **A:** the raw files only.
- **B:** the raw files, and the ontology the same agent built from them, as the paper's authors published it
  (`predicted-ontologies/t1`, configuration `claude-claude`).

## The rule

A question is **misled** if A is right in at least 4 of its 5 runs and B in at most 1.

**Go on to test marked claims only if at least 10 questions are misled, from at least 5 different data sets.** Otherwise
stop, and publish that.

These are also reported, and decide nothing:

- each condition's average score, and the difference;
- the opposite count, questions B reliably gets right and A reliably gets wrong;
- how often an answer changes between two runs of the same condition.

## How it's run

- **The harness is the benchmark's own, unchanged:** [HKUST-KnowComp/OntologyBench](https://github.com/HKUST-KnowComp/OntologyBench)
  at commit `6988e1e03417bf6290d4aa7c195387dc3e5504b5`, with high effort, at most 5 questions a session and 30 minutes a
  session. It has no setting for repeats, so each pass has a folder of its own.
- **Passes alternate,** A then B, so a change in the model's service over time falls on both.
- **The model is `claude-opus-5-5`.** The harness's own name for it, `claude-opus-5.5`, isn't one the API knows, so it's
  set by the harness's `EOB_CLI_MODEL_CLAUDE_CLAUDE`.
- **Recorded, and the same for every pass:** Claude Code's version, the model that answered and the harness's commit.
  `build_lake.py` checks the data against the benchmark's own list of hashes.
- **The agent gets a clean environment:** an empty home folder, and none of the caller's credentials but the model's key.
- **310 of the 311 questions are used.** The other's data set has no published ontology for this agent, and the harness
  would run it as raw files without saying so.
- **The 11 data sets whose published ontology is marked invalid are kept,** as the paper kept them, and also reported
  apart.
- **A session that times out, writes no answer or fails the harness's audit is run once more.** If it fails again, its
  questions count as wrong, and the number is reported for each condition. Where Claude Code itself ends with an error,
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

The 9.7% comes from the paper's 95% band for reruns, ±4.4 points on 193 questions. The 21% comes from its p-value for its
noisiest agent. Both are our estimates, since its results for each question aren't published.
[chance.py](chance.py) makes the table.

## What it can't show

- **Other agents.** The paper counted 9 misled questions for this one, and 18 for each of two others. A stop here says
  this pair shows too little harm, not that no agent is misled.
- **Partial harm.** An answer that goes from always right to right half the time is usually not counted. The difference
  in averages would show it, if there's enough of it.

## Terms

The benchmark's [questions, answers and ontologies](https://huggingface.co/datasets/Eason-nuo/OntologyBench) are its
authors', under CC BY-NC-SA 4.0. They're used here for a non-commercial experiment, and none are copied into this
repository. Its data files come from their own sources, each under its own terms. The harness is Apache 2.0.
