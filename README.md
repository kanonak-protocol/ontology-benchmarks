# ontology-benchmarks

Experiments on whether an ontology helps an AI agent answer questions about data, and when it misleads one. Part of the
[Kanonak Protocol](https://kanonak.org), an open protocol for describing what things mean.

Each experiment's design, with the rule that decides its outcome, is merged here before its first scored run. Its
results are published whatever they show.

| Experiment | Question | Status |
|---|---|---|
| [ontologybench-reruns](ontologybench-reruns/DESIGN.md) | Does an ontology an agent built really mislead it, or do its answers change that often by chance? | Designed, not run |

## What isn't here

Some experiments use other people's benchmarks, under their own licences. This repository holds only our own code,
designs and scores, under [Apache 2.0](LICENSE). It never holds a benchmark's questions, answers or ontologies, anything
adapted from them, or a transcript that quotes them. Each design links where to get them, and on what terms.
