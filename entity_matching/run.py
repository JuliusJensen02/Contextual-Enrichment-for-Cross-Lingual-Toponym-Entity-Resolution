"""Run every method on the test split and write one row per run to entity_matching/results/results.csv.

    python -m entity_matching.train   # first, for the trained methods
    python -m entity_matching.run

Columns: dataset, combination, method, seed, metrics. Runs already in the file are skipped.
"""
import csv
import sys

from entity_matching.config import BETA, COMBINATIONS, METHODS, RESULTS_FILE, SEEDS, TEST_SETS, combination_name
from entity_matching.data_preparation import load_pairs
from entity_matching.matching import PREDICTORS
from entity_matching.metrics import calculate_metrics, f_beta

COLUMNS = ["dataset", "combination", "method", "seed",
           "true_positives", "false_positives", "false_negatives", "precision", "recall", "f1", f"f{BETA:g}"]


def ground_truth(pairs) -> set[tuple[str, str]]:
    """The labelled matches among the candidates. Matches lost in candidate generation are not counted."""
    return {(pair.query.id, candidate.id)
            for pair in pairs for candidate, label in zip(pair.candidates, pair.labels) if label}


def finished_runs() -> set[tuple[str, str, str, str]]:
    if not RESULTS_FILE.exists():
        return set()
    with open(RESULTS_FILE, encoding="utf-8") as file:
        return {(row["dataset"], row["combination"], row["method"], row["seed"]) for row in csv.DictReader(file)}


def append_row(row: dict):
    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    new_file = not RESULTS_FILE.exists()
    with open(RESULTS_FILE, "a", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        if new_file:
            writer.writeheader()
        writer.writerow(row)


def main():
    done = finished_runs()
    for test_set in TEST_SETS:
        for combination in COMBINATIONS:
            pairs = load_pairs(test_set, combination, split="test")
            true_pairs = ground_truth(pairs)
            for seed in SEEDS:
                for method in METHODS:
                    key = (test_set.name, combination_name(combination), method, str(seed))
                    if key in done:
                        continue
                    print("run", *key)
                    try:
                        predicted = PREDICTORS[method](pairs, test_set, combination, seed)
                    except (ImportError, FileNotFoundError, RuntimeError) as error:
                        print(f"  skipped: {error!r}")
                        continue

                    metrics = calculate_metrics(predicted, true_pairs)
                    metrics[f"f{BETA:g}"] = f_beta(metrics["precision"], metrics["recall"], BETA)
                    append_row(dict(zip(COLUMNS[:4], key)) | metrics)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
