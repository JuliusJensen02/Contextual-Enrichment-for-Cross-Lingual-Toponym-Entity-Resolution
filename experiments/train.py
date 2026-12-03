"""Train the methods that need training: one model per (test set, combination, seed, method).

    python -m experiments.train

Models are written to experiments/models/<method>/<run name>/. Existing models are skipped.
"""
import json
import subprocess
import sys

import numpy as np

from experiments import load_pairs
from experiments.config import (
    BETA, BI_ENCODER_TRIALS, COMBINATIONS, DITTO_BATCH_SIZE, DITTO_EPOCHS, DITTO_LM, DITTO_MAX_LEN,
    MODELS_DIR, SEEDS, TEST_SETS, TRAINED_METHODS, run_name,
)
from experiments.matching import _record_to_bi_encoder_entity, _record_to_ditto_entity

DITTO_ROOT = MODELS_DIR.parents[1] / "Methods" / "ditto"


# ------------------------------------------------------------------ bi-encoder

def bi_encoder_features(pairs) -> tuple[np.ndarray, np.ndarray]:
    """One feature row and label per query-candidate. Shared with experiments/run.py."""
    from Methods.bi_encoder.bi_encoder import compare, encode_entity

    cache, X, y = {}, [], []
    for pair in pairs:
        for candidate, label in zip(pair.candidates, pair.labels):
            for record in (pair.query, candidate):
                key = (record.dataset, record.id)   # ids are only unique within one dataset
                if key not in cache:
                    cache[key] = encode_entity(_record_to_bi_encoder_entity(record))
            X.append(compare(cache[(pair.query.dataset, pair.query.id)], cache[(candidate.dataset, candidate.id)]))
            y.append(int(label))
    return np.array(X, dtype=np.float32), np.array(y)


def train_bi_encoder(test_set, combination, seed):
    out = MODELS_DIR / "bi_encoder" / run_name(test_set, combination, seed)
    if (out / "model.json").exists():
        return
    from Methods.bi_encoder.tune_gradientboost import tune

    X_tr, y_tr = bi_encoder_features(load_pairs(test_set, attribute_categories=combination, dataset_type="train"))
    X_va, y_va = bi_encoder_features(load_pairs(test_set, attribute_categories=combination, dataset_type="validation"))
    best = tune(X_tr, y_tr, X_va, y_va, trials=BI_ENCODER_TRIALS, beta=BETA, seed=seed, verbose=False)

    out.mkdir(parents=True, exist_ok=True)
    best["clf"].save_model(out / "model.json")
    (out / "threshold.json").write_text(json.dumps({"threshold": best["threshold"], "params": best["params"]}, indent=2))


# ------------------------------------------------------------------ DeepER

def train_deeper(test_set, combination, seed):
    """Neural network on the train split; the epoch and the decision threshold are chosen on the validation split
    (F-beta)."""
    out = MODELS_DIR / "deeper" / run_name(test_set, combination, seed)
    if (out / "model.pt").exists():
        return
    from Methods.bi_encoder.tune_gradientboost import f_beta, tune_threshold
    from Methods.deepER.deeper import pair_features, save_classifier, train_classifier

    def select(y, probabilities):
        threshold = tune_threshold(y, probabilities, BETA)
        return threshold, f_beta(y, (probabilities >= threshold).astype(int), BETA)[2]

    X_tr, y_tr = pair_features(load_pairs(test_set, attribute_categories=combination, dataset_type="train"))
    X_va, y_va = pair_features(load_pairs(test_set, attribute_categories=combination, dataset_type="validation"))
    model, threshold = train_classifier(X_tr, y_tr, X_va, y_va, select, seed)

    out.mkdir(parents=True, exist_ok=True)
    save_classifier(model, out / "model.pt")
    (out / "threshold.json").write_text(json.dumps({"threshold": threshold}, indent=2))


# ------------------------------------------------------------------ Ditto

def write_ditto_split(pairs, path):
    """Ditto's training format: <left>\\t<right>\\t<label>, each record as COL <attr> VAL <value>."""
    # TODO: check that this serialization matches what matcher.to_str produces at inference time
    with open(path, "w", encoding="utf-8") as file:
        for pair in pairs:
            left = _serialize(_record_to_ditto_entity(pair.query))
            for candidate, label in zip(pair.candidates, pair.labels):
                right = _serialize(_record_to_ditto_entity(candidate))
                file.write(f"{left}\t{right}\t{int(label)}\n")


def _serialize(entity: dict) -> str:
    clean = lambda text: str(text).replace("\t", " ").replace("\n", " ")
    return " ".join(f"COL {attr} VAL {clean(value)}" for attr, value in entity.items())


def train_ditto(test_set, combination, seed):
    name = run_name(test_set, combination, seed)
    out = MODELS_DIR / "ditto"
    if (out / name / "model.pt").exists():
        return
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("Ditto training needs a CUDA build of torch; on CPU it takes weeks")

    data_dir = out / name / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    for split, file in (("train", "train.txt"), ("validation", "valid.txt"), ("test", "test.txt")):
        write_ditto_split(load_pairs(test_set, attribute_categories=combination, dataset_type=split), data_dir / file)

    # TODO: confirm train_ditto.py saves to <logdir>/<task>/model.pt, and add --fp16 once CUDA torch is installed
    subprocess.run([
        sys.executable, "train_ditto.py",
        "--task", name,
        "--trainset", str(data_dir / "train.txt"),
        "--validset", str(data_dir / "valid.txt"),
        "--testset", str(data_dir / "test.txt"),
        "--lm", DITTO_LM, "--max_len", str(DITTO_MAX_LEN),
        "--batch_size", str(DITTO_BATCH_SIZE), "--n_epochs", str(DITTO_EPOCHS),
        "--run_id", str(seed), "--logdir", str(out),
        "--class_weighted", "--save_model",
    ], cwd=DITTO_ROOT, check=True)


# ------------------------------------------------------------------ main

TRAINERS = {"bi_encoder": train_bi_encoder, "deeper": train_deeper, "ditto": train_ditto}


def main():
    for test_set in TEST_SETS:
        for combination in COMBINATIONS:
            for seed in SEEDS:
                for method in TRAINED_METHODS:
                    print(f"train {method}: {run_name(test_set, combination, seed)}")
                    try:
                        TRAINERS[method](test_set, combination, seed)
                    except (NotImplementedError, ImportError, RuntimeError, subprocess.CalledProcessError) as error:
                        print(f"  skipped: {error!r}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
