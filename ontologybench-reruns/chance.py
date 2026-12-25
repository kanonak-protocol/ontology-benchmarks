"""How often the rule in DESIGN.md says "go on" when the two conditions don't differ.

    python chance.py path/to/questions_blind.jsonl

The questions come from the benchmark's own data package, and only the number in each data set is read.
"""
import collections
import json
import multiprocessing
import random
import sys

RUNS, BATCH = 5, 5
MISLED, DATA_SETS = 10, 5
WORKERS, PER_WORKER = 8, 1500


def misled(rng):
    a, b = (sum(rng.random() < 0.5 for _ in range(RUNS)) for _ in range(2))
    return a >= 4 and b <= 1


def experiments(job):
    seed, can_change, sizes, together = job
    rng = random.Random(seed)
    results = []
    for _ in range(PER_WORKER):
        total = data_sets = 0
        for size in sizes:
            found = 0
            for start in range(0, size, BATCH):
                batch = min(BATCH, size - start)
                if together:
                    found += batch * (rng.random() < can_change and misled(rng))
                else:
                    found += sum(rng.random() < can_change and misled(rng) for _ in range(batch))
            total += found
            data_sets += found > 0
        results.append((total, data_sets))
    return results


def main(path):
    with open(path, encoding="utf-8") as lines:
        questions = [json.loads(line) for line in lines if line.strip()]
    sizes = list(collections.Counter((q["dataset"], q["unit"]) for q in questions).values())
    print(f"{len(questions)} questions, {len(sizes)} data sets")
    with multiprocessing.Pool() as pool:
        for changes in (0.097, 0.21):
            for together in (False, True):
                # At even odds a question differs between two runs half the time, so twice as many can change.
                jobs = [(seed, 2 * changes, sizes, together) for seed in range(WORKERS)]
                results = [r for part in pool.map(experiments, jobs) for r in part]
                n = len(results)
                print(f"{changes:.1%} change, {'together' if together else 'separately'}: "
                      f"mean {sum(t for t, _ in results) / n:.1f}, "
                      f"{MISLED} or more {sum(t >= MISLED for t, _ in results) / n:.2%}, "
                      f"from {DATA_SETS} data sets {sum(t >= MISLED and d >= DATA_SETS for t, d in results) / n:.2%}")


if __name__ == "__main__":
    main(sys.argv[1])
