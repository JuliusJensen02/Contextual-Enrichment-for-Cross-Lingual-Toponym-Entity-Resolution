"""Train the methods that need training: one model per (test set, combination, seed, method).

    python -m entity_matching.train

Models are written to entity_matching/models/<method>/<run name>/. Existing models are skipped.
"""
import json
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
    if (out / "model.json").exists():
        return
    from entity_matching.methods.bi_encoder.bi_encoder import pair_features, tune

    X_train, y_train = pair_features(load_pairs(test_set, combination, split="train"))
    X_val, y_val = pair_features(load_pairs(test_set, combination, split="validation"))
    best = tune(X_train, y_train, X_val, y_val, trials=BI_ENCODER_TRIALS, beta=BETA, seed=seed)

    out.mkdir(parents=True, exist_ok=True)
    best["clf"].save_model(out / "model.json")
    (out / "threshold.json").write_text(json.dumps({"threshold": best["threshold"], "params": best["params"]}, indent=2))


def train_deeper(test_set, combination, seed):
    """Neural network on the train split; the epoch and the decision threshold are chosen on the validation split
    (F-beta)."""
    out = model_dir("deeper", test_set, combination, seed)
    if (out / "model.pt").exists():
        return
    from entity_matching.methods.deeper.deeper import pair_features, save_classifier, train_classifier
    from entity_matching.metrics import tune_threshold

    X_train, y_train = pair_features(load_pairs(test_set, combination, split="train"))
    X_val, y_val = pair_features(load_pairs(test_set, combination, split="validation"))
    model, threshold = train_classifier(X_train, y_train, X_val, y_val,
                                        lambda y, probabilities: tune_threshold(y, probabilities, BETA), seed)

    out.mkdir(parents=True, exist_ok=True)
    save_classifier(model, out / "model.pt")
    (out / "threshold.json").write_text(json.dumps({"threshold": threshold}, indent=2))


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
    if not (out / "model.pt").exists():
        train_model(train_pairs, validation_pairs, out, lm=DITTO_LM, max_len=DITTO_MAX_LEN,
                    batch_size=DITTO_BATCH_SIZE, epochs=DITTO_EPOCHS, seed=seed, beta=BETA)
    if not (out / "model.pt").exists():
        raise RuntimeError("Ditto saved no model: its validation F-beta stayed 0 in every epoch")

    model = load_model(out / "model.pt", lm=DITTO_LM)
    probabilities = match_probabilities(model, validation_pairs, lm=DITTO_LM, max_len=DITTO_MAX_LEN)
    y_val = [int(label) for pair in validation_pairs for label in pair.labels]
    threshold, _ = tune_threshold(np.array(y_val), np.array(probabilities), BETA)
    (out / "threshold.json").write_text(json.dumps({"threshold": threshold}, indent=2))


TRAINERS = {"bi_encoder": train_bi_encoder, "deeper": train_deeper, "ditto": train_ditto}


def main():
    # Combination by combination, so combination 1 (every category) is trained for every test set first.
    for combination in COMBINATIONS:
        for test_set in TEST_SETS:
            for seed in SEEDS:
                for method in TRAINED_METHODS:
                    print(f"train {method}: {run_name(test_set, combination, seed)}")
                    try:
                        TRAINERS[method](test_set, combination, seed)
                    except (ImportError, RuntimeError) as error:
                        print(f"  skipped: {error!r}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
