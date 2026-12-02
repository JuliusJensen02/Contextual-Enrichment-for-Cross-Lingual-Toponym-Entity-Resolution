"""Bi-encoder: every text attribute of a record is encoded separately with LaBSE, a query/candidate pair
becomes a vector of attribute-wise similarities (plus distance and temporal overlap), and XGBoost
classifies the pair. See README.md.
"""
import math
import random

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.metrics import roc_auc_score
from xgboost import XGBClassifier

from entity_matching.metrics import tune_threshold

MODEL_NAME = "sentence-transformers/LaBSE"
_model = None

# Text attribute -> the Record fields it is read from (the first non-empty one is used).
TEXT_FIELDS = {
    "name": ("title",),
    "name_variants": ("name_variants",),
    "ipa": ("title_ipa",),
    "relational_geography": ("country",),
    "classification": ("types", "instance_of_label"),
    "description": ("description", "details", "text_snippets"),
}
FEATURE_NAMES = [f"{attribute}_cos" for attribute in TEXT_FIELDS] + ["geo_km", "temporal_overlap", "temporal_gap_years"]

DEFAULT_PARAMS = {"n_estimators": 300, "max_depth": 4, "learning_rate": 0.05}
SEARCH_SPACE = {
    "max_depth": [2, 3, 4, 5, 6],
    "learning_rate": [0.02, 0.05, 0.1],
    "n_estimators": [100, 300, 600],
    "min_child_weight": [1, 3, 5],
    "subsample": [0.7, 1.0],
    "colsample_bytree": [0.7, 1.0],
    "reg_lambda": [1, 5, 10],
}


def get_model():
    """Load LaBSE the first time it is needed, not when this file is imported."""
    global _model
    if _model is None:
        _model = SentenceTransformer(MODEL_NAME)
    return _model


# ------------------------------------------------------------------ features

def encode_records(records) -> list[dict]:
    """{attribute: encoding} per record, with one batched LaBSE call. Missing attributes are left out."""
    texts = [{attribute: _first(record, fields) for attribute, fields in TEXT_FIELDS.items()} for record in records]
    unique = sorted({text for record_texts in texts for text in record_texts.values() if text})
    vectors = dict(zip(unique, get_model().encode(unique, normalize_embeddings=True, batch_size=256))) if unique else {}

    encoded = []
    for record, record_texts in zip(records, texts):
        enc = {attribute: vectors[text] for attribute, text in record_texts.items() if text}
        if (coordinates := _coordinates(record)) is not None:
            enc["coordinates"] = coordinates
        if (temporal := _temporal_range(record)) is not None:
            enc["temporal"] = temporal
        encoded.append(enc)
    return encoded


def compare(a: dict, b: dict) -> list[float]:
    """Feature vector of two encoded records, in FEATURE_NAMES order. NaN when either record lacks the attribute."""
    features = [float(a[attribute] @ b[attribute]) if attribute in a and attribute in b else np.nan
                for attribute in TEXT_FIELDS]
    if "coordinates" in a and "coordinates" in b:
        features.append(haversine_km(a["coordinates"], b["coordinates"]))
    else:
        features.append(np.nan)
    if "temporal" in a and "temporal" in b:
        low = max(a["temporal"][0], b["temporal"][0])
        high = min(a["temporal"][1], b["temporal"][1])
        features.extend([1.0 if low <= high else 0.0, max(0.0, low - high)])
    else:
        features.extend([np.nan, np.nan])
    return features


def pair_features(pairs) -> tuple[np.ndarray, np.ndarray]:
    """One feature row and label per query-candidate in the Pairs. Every record is encoded once."""
    records = {}
    for pair in pairs:
        for record in (pair.query, *pair.candidates):
            records.setdefault((record.dataset, record.id), record)  # ids are only unique within one dataset
    encoded = dict(zip(records, encode_records(list(records.values()))))

    X, y = [], []
    for pair in pairs:
        query = encoded[(pair.query.dataset, pair.query.id)]
        for candidate, label in zip(pair.candidates, pair.labels):
            X.append(compare(query, encoded[(candidate.dataset, candidate.id)]))
            y.append(int(label))
    return np.array(X, dtype=np.float32).reshape(-1, len(FEATURE_NAMES)), np.array(y)


def haversine_km(p, q) -> float:
    lat1, lon1, lat2, lon2 = *p, *q
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(a)))


def _first(record, fields) -> str:
    return next((value for field in fields if (value := getattr(record, field).strip())), "")


def _coordinates(record):
    try:
        return float(record.lat), float(record.lon)
    except ValueError:  # empty, or several points
        return None


def _temporal_range(record):
    for start_field, end_field in (("begin_date", "end_date"), ("inception", "dissolved")):
        try:
            start, end = float(getattr(record, start_field)), float(getattr(record, end_field))
        except ValueError:
            continue
        return min(start, end), max(start, end)
    return None


# ------------------------------------------------------------------ training

def train(X, y, seed: int, **params) -> XGBClassifier:
    """XGBoost with the matches weighted up to balance the classes. NaN features are treated as missing."""
    positives, negatives = int((y == 1).sum()), int((y == 0).sum())
    clf = XGBClassifier(scale_pos_weight=negatives / max(positives, 1), eval_metric="logloss", random_state=seed,
                        **(DEFAULT_PARAMS | params))
    return clf.fit(X, y)


def tune(X_train, y_train, X_val, y_val, trials: int, beta: float, seed: int) -> dict:
    """Train with the default settings and `trials` random settings from SEARCH_SPACE. For each, the decision
    threshold with the best F-beta on the validation pairs is chosen; the model with the best validation F-beta
    (ties: best ROC-AUC) is returned as {"clf", "threshold", "params"}."""
    for name, y in (("train", y_train), ("validation", y_val)):
        if len(set(y.tolist())) != 2:
            raise ValueError(f"The {name} pairs need both matches and non-matches.")

    best = None
    for params in [{}] + _sample_settings(trials, seed):
        clf = train(X_train, y_train, seed, **params)
        probabilities = clf.predict_proba(X_val)[:, 1]
        threshold, f = tune_threshold(y_val, probabilities, beta)
        score = (f, roc_auc_score(y_val, probabilities))
        if best is None or score > best["score"]:
            best = {"clf": clf, "threshold": threshold, "params": params, "score": score}
    return best


def _sample_settings(n: int, seed: int) -> list[dict]:
    """n different random settings from SEARCH_SPACE."""
    if n > math.prod(len(values) for values in SEARCH_SPACE.values()):
        raise ValueError(f"SEARCH_SPACE has fewer than {n} settings.")
    rng = random.Random(seed)
    settings = {}
    while len(settings) < n:
        params = {key: rng.choice(values) for key, values in SEARCH_SPACE.items()}
        settings[tuple(sorted(params.items()))] = params
    return list(settings.values())


def load_classifier(path) -> XGBClassifier:
    clf = XGBClassifier()
    clf.load_model(path)
    if clf.get_booster().num_features() != len(FEATURE_NAMES):
        raise ValueError(f"The model was trained with a different feature set; expected {', '.join(FEATURE_NAMES)}.")
    return clf
