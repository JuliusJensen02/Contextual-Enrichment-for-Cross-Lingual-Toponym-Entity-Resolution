"""Train the methods that need training: one model per (test set, combination, seed, method).

    python -m entity_matching.train

    python -m entity_matching.train --methods ditto     # only these

Models are written to entity_matching/models/<method>/<run name>/. A model is finished when its threshold.json
exists: it is written last, and whole or not at all. Finished models are skipped and unfinished ones trained again
from the start, so training can be stopped and started again at any time.
"""
import argparse
import json
import os
import sys

import numpy as np

from entity_matching.config import (
    BETA, BI_ENCODER_TRIALS, COMBINATIONS, DITTO_BATCH_SIZE, DITTO_EPOCHS, DITTO_LM, DITTO_MAX_LEN, SEEDS,
    TEST_SETS, TRAINED_METHODS, model_dir, run_name,
)
from entity_matching.data_preparation import load_pairs


def train_bi_encoder(test_set, combination, seed):
    """XGBoost settings and decision threshold are both chosen on the validation split (F-beta)."""
    out = model_dir("bi_encoder", test_set, combination, seed)
    if (out / "threshold.json").exists():
        return
    from entity_matching.methods.bi_encoder.bi_encoder import pair_features, tune

    X_train, y_train = pair_features(load_pairs(test_set, combination, split="train"))
    X_val, y_val = pair_features(load_pairs(test_set, combination, split="validation"))
    best = tune(X_train, y_train, X_val, y_val, trials=BI_ENCODER_TRIALS, beta=BETA, seed=seed)

    out.mkdir(parents=True, exist_ok=True)
    best["clf"].save_model(out / "model.json")
    write_threshold(out, {"threshold": best["threshold"], "params": best["params"]})


def train_deeper(test_set, combination, seed):
    """Neural network on the train split; the epoch and the decision threshold are chosen on the validation split
    (F-beta)."""
    out = model_dir("deeper", test_set, combination, seed)
    if (out / "threshold.json").exists():
        return
    from entity_matching.methods.deeper.deeper import pair_features, save_classifier, train_classifier
    from entity_matching.metrics import tune_threshold

    X_train, y_train = pair_features(load_pairs(test_set, combination, split="train"))
    X_val, y_val = pair_features(load_pairs(test_set, combination, split="validation"))
    model, threshold = train_classifier(X_train, y_train, X_val, y_val,
                                        lambda y, probabilities: tune_threshold(y, probabilities, BETA), seed)

    out.mkdir(parents=True, exist_ok=True)
    save_classifier(model, out / "model.pt")
    write_threshold(out, {"threshold": threshold})


def train_ditto(test_set, combination, seed):
    """Fine-tuned on the train split; the epoch and the decision threshold are chosen on the validation split
    (F-beta)."""
    out = model_dir("ditto", test_set, combination, seed)
    if (out / "threshold.json").exists():
        return
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("Ditto training needs a CUDA build of torch; on CPU it takes weeks")
    from entity_matching.methods.ditto.ditto import load_model, match_probabilities, train_model
    from entity_matching.metrics import tune_threshold

    train_pairs = load_pairs(test_set, combination, split="train")
    validation_pairs = load_pairs(test_set, combination, split="validation")
    (out / "model.pt").unlink(missing_ok=True)  # from a stopped training: its best epoch may not be the best one
    train_model(train_pairs, validation_pairs, out, lm=DITTO_LM, max_len=DITTO_MAX_LEN,
                batch_size=DITTO_BATCH_SIZE, epochs=DITTO_EPOCHS, seed=seed, beta=BETA)
    if not (out / "model.pt").exists():
        raise RuntimeError("Ditto saved no model: its validation F-beta stayed 0 in every epoch")

    model = load_model(out / "model.pt", lm=DITTO_LM)
    probabilities = match_probabilities(model, validation_pairs, lm=DITTO_LM, max_len=DITTO_MAX_LEN)
    y_val = [int(label) for pair in validation_pairs for label in pair.labels]
    threshold, _ = tune_threshold(np.array(y_val), np.array(probabilities), BETA)
    write_threshold(out, {"threshold": threshold})


def write_threshold(out, content: dict):
    """threshold.json, written last: via a temporary file, so it is never half-written."""
    temporary = out / "threshold.json.tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        file.write(json.dumps(content, indent=2))
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary, out / "threshold.json")


TRAINERS = {"bi_encoder": train_bi_encoder, "deeper": train_deeper, "ditto": train_ditto}


def main(methods: list[str]):
    # Combination by combination, so combination 1 (every category) is trained for every test set first.
    for combination in COMBINATIONS:
        for test_set in TEST_SETS:
            for seed in SEEDS:
                for method in methods:
                    print(f"train {method}: {run_name(test_set, combination, seed)}")
                    try:
                        TRAINERS[method](test_set, combination, seed)
                    except (ImportError, RuntimeError) as error:
                        print(f"  skipped: {error!r}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--methods", nargs="+", choices=TRAINED_METHODS, default=TRAINED_METHODS)
    chosen = parser.parse_args().methods
    main([method for method in TRAINED_METHODS if method in chosen])
