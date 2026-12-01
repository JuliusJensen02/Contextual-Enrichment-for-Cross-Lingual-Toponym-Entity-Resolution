"""Run every method on the test split and write one row per run to experiments/results/results.csv.

    python -m experiments.train   # first, for the trained methods
    python -m experiments.run

Columns: dataset, combination, method, seed, metrics. Runs already in the file are skipped.
"""
import csv
import json
import sys

from experiments import load_pairs
from experiments.config import (
    BETA, COMBINATIONS, DITTO_LM, DITTO_MAX_LEN, LLM_PROVIDER, METHODS, MODELS_DIR, RESULTS_FILE, SEEDS,
    TEST_SETS, combination_name, run_name,
)
from experiments.metrics import calculate_metrics

COLUMNS = ["dataset", "combination", "method", "seed",
           "true_positives", "false_positives", "false_negatives", "precision", "recall", "f1", f"f{BETA:g}"]


# ------------------------------------------------------------------ methods
# Each returns the predicted (query id, candidate id) matches for the given pairs.

def predict_bi_encoder(pairs, test_set, combination, seed):
    from Methods.bi_encoder.bi_encoder import load_classifier
    from experiments.train import bi_encoder_features

    model_dir = MODELS_DIR / "bi_encoder" / run_name(test_set, combination, seed)
    classifier = load_classifier(str(model_dir / "model.json"))
    threshold = json.loads((model_dir / "threshold.json").read_text())["threshold"]

    X, _ = bi_encoder_features(pairs)
    probabilities = iter(classifier.predict_proba(X)[:, 1])
    return {(pair.query.id, candidate.id)
            for pair in pairs for candidate in pair.candidates if next(probabilities) >= threshold}


def predict_deeper(pairs, test_set, combination, seed):
    from Methods.deepER.deeper import load_classifier, pair_features

    model_dir = MODELS_DIR / "deeper" / run_name(test_set, combination, seed)
    classifier = load_classifier(model_dir / "model.joblib")
    threshold = json.loads((model_dir / "threshold.json").read_text())["threshold"]

    X, _ = pair_features(pairs)
    probabilities = iter(classifier.predict_proba(X)[:, 1])
    return {(pair.query.id, candidate.id)
            for pair in pairs for candidate in pair.candidates if next(probabilities) >= threshold}


def predict_ditto(pairs, test_set, combination, seed):
    from experiments.matching import load_ditto_model, match_with_ditto

    model = load_ditto_model(str(MODELS_DIR / "ditto"), run_name(test_set, combination, seed), lm=DITTO_LM, use_gpu=True)
    predicted = set()
    for pair in pairs:
        # TODO: use a threshold tuned on the validation split instead of 0.5
        for result in match_with_ditto(model, pair.query, pair.candidates, lm=DITTO_LM, max_len=DITTO_MAX_LEN):
            if result["match"]:
                predicted.add((pair.query.id, result["candidate"]))
    return predicted


def predict_llm_zero_shot(pairs, test_set, combination, seed):
    from experiments.matching import match_with_llm

    # TODO: parallel calls, retries, and saving answers as they arrive so a crash does not lose the run
    predicted = set()
    for pair in pairs:
        number = match_with_llm(pair.query, pair.candidates, provider=LLM_PROVIDER)
        if 0 < number <= len(pair.candidates):
            predicted.add((pair.query.id, pair.candidates[number - 1].id))
    return predicted


def predict_llm_few_shot(pairs, test_set, combination, seed):
    # TODO: pick examples from the train split (seeded) and add them to the prompt
    raise NotImplementedError("few-shot prompting is not implemented yet")


PREDICTORS = {
    "bi_encoder": predict_bi_encoder,
    "deeper": predict_deeper,
    "ditto": predict_ditto,
    "llm_zero_shot": predict_llm_zero_shot,
    "llm_few_shot": predict_llm_few_shot,
}


# ------------------------------------------------------------------ main

def ground_truth(pairs) -> set[tuple[str, str]]:
    """The labelled matches among the candidates. Matches lost in blocking are not counted."""
    return {(pair.query.id, candidate.id)
            for pair in pairs for candidate, label in zip(pair.candidates, pair.labels) if label}


def f_beta(precision: float, recall: float, beta: float = BETA) -> float:
    b2 = beta ** 2
    return (1 + b2) * precision * recall / (b2 * precision + recall) if precision + recall else 0.0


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
            pairs = load_pairs(test_set, attribute_categories=combination, dataset_type="test")
            true_pairs = ground_truth(pairs)
            for seed in SEEDS:
                for method in METHODS:
                    key = (test_set.name, combination_name(combination), method, str(seed))
                    if key in done:
                        continue
                    print("run", *key)
                    try:
                        predicted = PREDICTORS[method](pairs, test_set, combination, seed)
                    except (NotImplementedError, ImportError, FileNotFoundError, RuntimeError) as error:
                        print(f"  skipped: {error!r}")
                        continue

                    metrics = calculate_metrics(predicted, true_pairs)
                    metrics[f"f{BETA:g}"] = f_beta(metrics["precision"], metrics["recall"])
                    append_row(dict(zip(COLUMNS[:4], key)) | metrics)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
