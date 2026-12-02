"""Bi-encoder: every text attribute of a record is encoded separately with LaBSE, a query/candidate pair
becomes a vector of attribute-wise similarities (plus distance and temporal overlap), and XGBoost
classifies the pair. See README.md.
"""
import math
import random
import re

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.metrics import roc_auc_score
from xgboost import XGBClassifier

from entity_matching.metrics import tune_threshold

MODEL_NAME = "sentence-transformers/LaBSE"
_model = None

# Text attribute -> the Record fields it is read from: every text field of the matching attribute category.
# population (relational geography) is a number, so it is compared numerically instead.
TEXT_FIELDS = {
    "name": ("title",),
    "name_variants": ("name_variants", "wiki_title"),
    "ipa": ("title_ipa",),
    "relational_geography": ("country", "capital", "neighbours"),
    "classification": ("types", "instance_of_label"),
    "description": ("description", "details", "text_snippets", "described_by"),
}
# Attributes whose values are only compared with values of the same field (a capital with a capital, never with a
# neighbour). The others compare across their fields, since datasets store the same kind of value in different fields.
SAME_FIELD_ONLY = {"relational_geography"}
FEATURE_NAMES = ([f"{attribute}_cos" for attribute in TEXT_FIELDS]
                 + ["geo_km", "temporal_overlap", "temporal_gap_years", "population_log_diff"])

# A cell can hold several values. Names, places and types are separated by | ; or ،, but descriptions are prose
# that may contain ';', so they are only split on | (which separates the Trismegistos text snippets).
_SEPARATOR = re.compile(r"\s*[|;،]\s*")
_DESCRIPTION_SEPARATOR = re.compile(r"\s*\|\s*")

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
    """Per record: {attribute: (matrix with one LaBSE vector per value, the field of each value)}, its coordinates,
    time range and population, with one batched LaBSE call. Missing attributes are left out."""
    values = [{attribute: _values(record, attribute) for attribute in TEXT_FIELDS} for record in records]
    unique = sorted({value for record_values in values for pairs in record_values.values() for _, value in pairs})
    vectors = dict(zip(unique, get_model().encode(unique, normalize_embeddings=True, batch_size=256))) if unique else {}

    encoded = []
    for record, record_values in zip(records, values):
        enc = {attribute: (np.stack([vectors[value] for _, value in pairs]), np.array([field for field, _ in pairs]))
               for attribute, pairs in record_values.items() if pairs}
        if points := _coordinates(record):
            enc["coordinates"] = points
        if (temporal := _temporal_range(record)) is not None:
            enc["temporal"] = temporal
        if (population := _population(record)) is not None:
            enc["population"] = population
        encoded.append(enc)
    return encoded


def compare(a: dict, b: dict) -> list[float]:
    """Feature vector of two encoded records, in FEATURE_NAMES order: per text attribute the cosine of the best
    matching pair of values, the distance between the closest pair of points, the temporal overlap and gap, and the
    difference in log population. NaN when either record lacks the attribute."""
    features = [_best_cosine(a[attribute], b[attribute], attribute in SAME_FIELD_ONLY)
                if attribute in a and attribute in b else np.nan for attribute in TEXT_FIELDS]
    if "coordinates" in a and "coordinates" in b:
        features.append(min(haversine_km(p, q) for p in a["coordinates"] for q in b["coordinates"]))
    else:
        features.append(np.nan)
    if "temporal" in a and "temporal" in b:
        low = max(a["temporal"][0], b["temporal"][0])
        high = min(a["temporal"][1], b["temporal"][1])
        features.extend([1.0 if low <= high else 0.0, max(0.0, low - high)])
    else:
        features.extend([np.nan, np.nan])
    if "population" in a and "population" in b:
        features.append(abs(math.log(a["population"]) - math.log(b["population"])))
    else:
        features.append(np.nan)
    return features


def _best_cosine(a, b, same_field_only: bool) -> float:
    """The highest cosine between a value of a and a value of b; NaN when same_field_only and no field is shared."""
    (vectors_a, fields_a), (vectors_b, fields_b) = a, b
    cosines = vectors_a @ vectors_b.T
    if same_field_only:
        cosines = np.where(fields_a[:, None] == fields_b[None, :], cosines, -np.inf)
    best = cosines.max()
    return float(best) if np.isfinite(best) else np.nan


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


def _values(record, attribute) -> list[tuple[str, str]]:
    """The distinct (field, value) pairs of the attribute's fields, each multi-value cell split into its values."""
    separator = _DESCRIPTION_SEPARATOR if attribute == "description" else _SEPARATOR
    pairs = ((field, value) for field in TEXT_FIELDS[attribute]
             for value in separator.split(getattr(record, field).strip()))
    return list(dict.fromkeys((field, value) for field, value in pairs if value))


def _coordinates(record) -> list[tuple[float, float]]:
    """The record's valid points; a value such as "nan" would otherwise give a distance of half the globe."""
    return [(lat, lon) for lat, lon in record.coordinates if -90 <= lat <= 90 and -180 <= lon <= 180]


def _population(record):
    try:
        population = float(record.population)
    except ValueError:
        return None
    return population if population > 0 and math.isfinite(population) else None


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
