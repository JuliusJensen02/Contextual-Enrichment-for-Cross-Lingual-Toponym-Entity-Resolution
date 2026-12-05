"""Run the methods on the test split and write one row per run to entity_matching/results/<method>.csv.

    python -m entity_matching.train                        # first, for the trained methods (GPU)
    python -m entity_matching.run --methods trained        # bi-encoder, DeepER, Ditto (GPU)
    python -m entity_matching.run --methods llm            # the three LLMs (only calls, no GPU)
    python -m entity_matching.run --methods llm_llama      # one method; without --methods: every method

Columns: dataset, combination (name), combination_number (1-13, as in the experiment table), method, seed,
metrics. The trained methods run once per seed, the LLMs once (seed empty). Runs already in a results file are
skipped, and the LLM answers are saved as they arrive, so the command can be stopped and started again at any
time: it continues where it stopped. Every method has its own results file, so two computers running different
methods never write the same file.
"""
import argparse
import csv
import os
import sys

from entity_matching.config import (
    BETA, COMBINATIONS, METHOD_GROUPS, METHODS, RESULTS_DIR, SEEDS, TEST_SETS, TRAINED_METHODS, combination_name,
    combination_number,
)
from entity_matching.data_preparation import load_pairs
from entity_matching.matching import PREDICTORS
from entity_matching.methods.llm.llm import LLMError
from entity_matching.metrics import calculate_metrics, f_beta

COLUMNS = ["dataset", "combination", "combination_number", "method", "seed",
           "true_positives", "false_positives", "false_negatives", "precision", "recall", "f1", f"f{BETA:g}"]


def ground_truth(pairs) -> set[tuple[str, str]]:
    """The labelled matches among the candidates. Matches lost in candidate generation are not counted."""
    return {(pair.query.id, candidate.id)
            for pair in pairs for candidate, label in zip(pair.candidates, pair.labels) if label}


def results_file(method: str):
    return RESULTS_DIR / f"{method}.csv"


def finished_runs(method: str) -> set[tuple[str, str, str, str]]:
    """(dataset, combination, method, seed) of the complete rows in the method's results file."""
    if not results_file(method).exists():
        return set()
    with open(results_file(method), encoding="utf-8") as file:
        return {(row["dataset"], row["combination"], row["method"], row["seed"]) for row in csv.DictReader(file)
                if None not in row.values() and row[COLUMNS[-1]]}  # a row cut off by a crash is not finished


def append_row(method: str, row: dict):
    """Appends the row and flushes it to disk at once."""
    path = results_file(method)
    path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not path.exists() or not path.stat().st_size
    if not new_file:
        with open(path, "rb") as file:  # a row cut off by a crash: start the next one on a new line
            file.seek(-1, os.SEEK_END)
            needs_newline = file.read(1) != b"\n"
    with open(path, "a", encoding="utf-8", newline="") as file:
        if not new_file and needs_newline:
            file.write("\n")
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        if new_file:
            writer.writeheader()
        writer.writerow(row)
        file.flush()
        os.fsync(file.fileno())


def main(methods: list[str]):
    done = set().union(*(finished_runs(method) for method in methods))
    stopped = set()  # methods whose calls keep failing: not tried again until the next start
    # Combination by combination, so combination 1 (every category) is run for every test set and method first.
    for combination in COMBINATIONS:
        for test_set in TEST_SETS:
            pairs = true_pairs = None
            for method in methods:
                for seed in SEEDS if method in TRAINED_METHODS else [""]:
                    key = (test_set.name, combination_name(combination), method, str(seed))
                    if key in done or method in stopped:
                        continue
                    if pairs is None:
                        pairs = load_pairs(test_set, combination, split="test")
                        true_pairs = ground_truth(pairs)
                    print("run", *key, flush=True)
                    try:
                        predicted = PREDICTORS[method](pairs, test_set, combination, seed)
                    except LLMError as error:
                        print(f"  stopped {method} for now: {error}\n  Its saved answers are kept; start run.py "
                              "again to continue.", flush=True)
                        stopped.add(method)
                        continue
                    except (ImportError, FileNotFoundError, RuntimeError) as error:
                        print(f"  skipped: {error!r}", flush=True)
                        continue

                    metrics = calculate_metrics(predicted, true_pairs)
                    metrics[f"f{BETA:g}"] = f_beta(metrics["precision"], metrics["recall"], BETA)
                    row = {"dataset": key[0], "combination": key[1], "combination_number": combination_number(combination),
                           "method": method, "seed": seed}
                    append_row(method, row | metrics)
    if stopped:
        print(f"\nStopped because their calls kept failing: {sorted(stopped)}. Start run.py again to continue.")
    return 1 if stopped else 0


def parse_methods(names: list[str]) -> list[str]:
    """Method names and groups (trained, llm) -> method names, in METHODS order."""
    chosen = {method for name in names for method in METHOD_GROUPS.get(name, [name])}
    return [method for method in METHODS if method in chosen]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--methods", nargs="+", choices=[*METHOD_GROUPS, *METHODS], default=METHODS,
                        help="methods or groups to run (default: every method)")
    sys.exit(main(parse_methods(parser.parse_args().methods)))
