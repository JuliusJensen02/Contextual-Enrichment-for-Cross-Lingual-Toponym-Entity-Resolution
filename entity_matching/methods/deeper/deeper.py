"""
DeepER baseline: mean-pooled LaBSE vector per attribute -> attribute-wise similarity -> random forest.
"""
import math
import re
from difflib import SequenceMatcher

import joblib
import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline

MODEL_NAME = "sentence-transformers/LaBSE"
_model = None


def get_model():
    """Load LaBSE the first time it is needed, not when this file is imported."""
    global _model
    if _model is None:
        _model = SentenceTransformer(MODEL_NAME)
    return _model


# One text attribute per attribute category in entity_matching/data_preparation.py (title is always loaded),
# built from the Record fields that category covers in each dataset. title_ipa (name_variants) is compared
# phonetically, and the absolute_geography and temporal categories and population numerically, in compare().
TEXT_FIELDS = {
    "title": ("title",),
    "name_variants": ("name_variants", "wiki_title"),
    "relational_geography": ("country", "capital", "neighbours"),
    "classification": ("types", "instance_of_label"),
    "description": ("details", "described_by", "description", "text_snippets"),
}
TEXT_ATTRIBUTES = tuple(TEXT_FIELDS)
FEATURE_NAMES = (
    *(f"{attribute}_similarity" for attribute in TEXT_ATTRIBUTES),
    "phonetic_similarity",
    "geo_distance_km",
    "temporal_overlap",
    "temporal_gap_years",
    "population_log_diff",
)

_SEPARATOR = re.compile(r"\s*[|;،]\s*")


def _values(record, *names) -> list[str]:
    parts = (part.strip() for name in names for part in _SEPARATOR.split(str(getattr(record, name, "") or "")))
    return [part for part in parts if part]


def _coordinates(record) -> list[tuple[float, float]]:
    points = []
    for lat, lon in zip(_values(record, "lat"), _values(record, "lon")):
        try:
            lat, lon = float(lat), float(lon)
        except ValueError:
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            points.append((lat, lon))
    return points


def _temporal_range(record):
    for start_field, end_field in (("begin_date", "end_date"), ("inception", "dissolved")):
        try:
            start, end = float(getattr(record, start_field)), float(getattr(record, end_field))
        except (AttributeError, TypeError, ValueError):
            continue
        if math.isfinite(start) and math.isfinite(end):
            return min(start, end), max(start, end)
    return None


def _population(record):
    try:
        population = float(getattr(record, "population", ""))
    except ValueError:
        return None
    return population if population > 0 and math.isfinite(population) else None


def encode_records(records) -> list[dict]:
    """Encode records with one batched LaBSE call. Missing attributes are left out."""
    texts = [{attr: _values(record, *fields) for attr, fields in TEXT_FIELDS.items()} for record in records]
    unique = sorted({value for record in texts for values in record.values() for value in values})
    vectors = dict(zip(unique, get_model().encode(unique, normalize_embeddings=True, batch_size=256))) if unique else {}

    encoded = []
    for record, record_texts in zip(records, texts):
        enc = {}
        for attr, values in record_texts.items():
            if values:
                mean = np.mean([vectors[value] for value in values], axis=0)
                enc[attr] = mean / (np.linalg.norm(mean) or 1.0)
        if ipa := _values(record, "title_ipa"):
            enc["phonetic"] = ipa
        if points := _coordinates(record):
            enc["coordinates"] = points
        if (temporal := _temporal_range(record)) is not None:
            enc["temporal"] = temporal
        if (population := _population(record)) is not None:
            enc["population"] = population
        encoded.append(enc)
    return encoded


def haversine_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(h)))


def compare(a, b) -> list[float]:
    """Feature vector for two encoded records, in FEATURE_NAMES order. NaN when missing on either side."""
    features = [float(a[attr] @ b[attr]) if attr in a and attr in b else np.nan for attr in TEXT_ATTRIBUTES]
    features.append(max(
        (SequenceMatcher(None, x.casefold(), y.casefold()).ratio() for x in a.get("phonetic", []) for y in b.get("phonetic", [])),
        default=np.nan,
    ))
    features.append(min(
        (haversine_km(p, q) for p in a.get("coordinates", []) for q in b.get("coordinates", [])),
        default=np.nan,
    ))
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


def pair_features(pairs) -> tuple[np.ndarray, np.ndarray]:
    """One feature row and label per query-candidate in the prepared Pairs."""
    records = {}
    for pair in pairs:
        for record in (pair.query, *pair.candidates):
            records.setdefault((getattr(record, "dataset", None), record.id), record)  # ids are unique per dataset
    encoded = dict(zip(records, encode_records(list(records.values()))))

    X, y = [], []
    for pair in pairs:
        query = encoded[(getattr(pair.query, "dataset", None), pair.query.id)]
        for candidate, label in zip(pair.candidates, pair.labels):
            X.append(compare(query, encoded[(getattr(candidate, "dataset", None), candidate.id)]))
            y.append(int(label))
    return np.array(X, dtype=np.float32).reshape(-1, len(FEATURE_NAMES)), np.array(y)


def train_classifier(pairs, seed: int = 42, **params):
    """Train a balanced random forest on labelled Pairs from entity_matching.data_preparation.load_pairs.

    Missing features are set to 0 and flagged with indicator columns.
    """
    X, y = pair_features(pairs)
    if set(y.tolist()) != {0, 1}:
        raise ValueError("Training pairs need both matches and non-matches.")
    forest = {"n_estimators": 300, "min_samples_leaf": 2, "class_weight": "balanced_subsample", "n_jobs": -1}
    clf = make_pipeline(
        SimpleImputer(strategy="constant", fill_value=0.0, add_indicator=True, keep_empty_features=True),
        RandomForestClassifier(random_state=seed, **(forest | params)),
    )
    return clf.fit(X, y)


def save_classifier(clf, path):
    joblib.dump(clf, path)


def load_classifier(path):
    clf = joblib.load(path)
    if getattr(clf, "n_features_in_", None) != len(FEATURE_NAMES):
        raise ValueError(f"Model was trained with a different feature set; expected {', '.join(FEATURE_NAMES)}.")
    return clf
