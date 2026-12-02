"""
DeepER (Ebraheem et al., 2018), averaging variant: mean-pooled LaBSE vector per attribute -> attribute-wise
similarity vector -> a small neural network. See README.md.
"""
import math
import re
from difflib import SequenceMatcher

import numpy as np
import torch
from sentence_transformers import SentenceTransformer
from torch import nn

MODEL_NAME = "sentence-transformers/LaBSE"
_model = None

# The network and its training, as in the paper's experiments (Section 5.1).
SIMILARITY_LAYER_SIZE = 50
LEARNING_RATE = 0.01
WEIGHT_DECAY = 1e-3
BATCH_SIZE = 16
EPOCHS = 20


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
# Attributes whose fields are kept apart: each field gets its own mean vector and only the same field is compared
# (a capital with a capital, never with a neighbour). The feature is the mean cosine over the fields both have.
SAME_FIELD_ONLY = {"relational_geography"}
FEATURE_NAMES = (
    *(f"{attribute}_similarity" for attribute in TEXT_ATTRIBUTES),
    "phonetic_similarity",
    "geo_distance_km",
    "temporal_overlap",
    "temporal_gap_years",
    "population_log_diff",
)

_SEPARATOR = re.compile(r"\s*[|;،]\s*")
# Descriptions are prose that may contain ';', so they are only split on | (which separates Trismegistos snippets).
_DESCRIPTION_SEPARATOR = re.compile(r"\s*\|\s*")


def _values(record, *names, separator=_SEPARATOR) -> list[str]:
    parts = (part.strip() for name in names for part in separator.split(str(getattr(record, name, "") or "")))
    return [part for part in parts if part]


def _attribute_values(record, attribute) -> dict[str, list[str]]:
    """{field: its values} for an attribute in SAME_FIELD_ONLY, else {attribute: the values of all its fields}."""
    separator = _DESCRIPTION_SEPARATOR if attribute == "description" else _SEPARATOR
    fields = TEXT_FIELDS[attribute]
    if attribute in SAME_FIELD_ONLY:
        return {field: values for field in fields if (values := _values(record, field, separator=separator))}
    values = _values(record, *fields, separator=separator)
    return {attribute: values} if values else {}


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
    """Encode records with one batched LaBSE call: per text attribute {field or attribute: mean vector of its
    values} (see _attribute_values). Missing attributes are left out."""
    texts = [{attr: _attribute_values(record, attr) for attr in TEXT_FIELDS} for record in records]
    unique = sorted({value for record in texts for groups in record.values() for values in groups.values()
                     for value in values})
    vectors = dict(zip(unique, get_model().encode(unique, normalize_embeddings=True, batch_size=256))) if unique else {}

    encoded = []
    for record, record_texts in zip(records, texts):
        enc = {}
        for attr, groups in record_texts.items():
            if groups:
                enc[attr] = {group: _mean_vector([vectors[value] for value in values]) for group, values in groups.items()}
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


def _mean_vector(vectors) -> np.ndarray:
    mean = np.mean(vectors, axis=0)
    return mean / (np.linalg.norm(mean) or 1.0)


def _similarity(a: dict, b: dict) -> float:
    """Mean cosine over the groups (fields, or the whole attribute) both records have; NaN when they share none."""
    shared = a.keys() & b.keys()
    return float(np.mean([a[group] @ b[group] for group in shared])) if shared else np.nan


def haversine_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(h)))


def compare(a, b) -> list[float]:
    """Feature vector for two encoded records, in FEATURE_NAMES order. NaN when missing on either side."""
    features = [_similarity(a[attr], b[attr]) if attr in a and attr in b else np.nan for attr in TEXT_ATTRIBUTES]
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


class DeepER(nn.Module):
    """Similarity vector (standardised, missing values 0 plus a missing flag per feature) -> similarity layer
    -> match logit."""

    def __init__(self, mean: np.ndarray, std: np.ndarray):
        super().__init__()
        self.register_buffer("mean", torch.tensor(mean, dtype=torch.float32))
        self.register_buffer("std", torch.tensor(std, dtype=torch.float32))
        self.layers = nn.Sequential(nn.Linear(2 * len(FEATURE_NAMES), SIMILARITY_LAYER_SIZE), nn.ReLU(),
                                    nn.Linear(SIMILARITY_LAYER_SIZE, 1))

    def forward(self, X: torch.Tensor) -> torch.Tensor:
        missing = torch.isnan(X)
        standardised = torch.where(missing, torch.zeros_like(X), (X - self.mean) / self.std)
        return self.layers(torch.cat([standardised, missing.float()], dim=1)).squeeze(1)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        """The match probability of every row of X."""
        self.eval()
        with torch.no_grad():
            return torch.sigmoid(self(torch.tensor(X, dtype=torch.float32))).numpy()


def train_classifier(X_train, y_train, X_val, y_val, select, seed: int) -> tuple[DeepER, float]:
    """Train for EPOCHS on the train pairs, with the matches weighted up to balance the classes. After every epoch,
    select(y_val, validation probabilities) returns (threshold, score); the epoch with the best validation score is
    kept. Returns that model and its threshold."""
    for name, y in (("train", y_train), ("validation", y_val)):
        if set(y.tolist()) != {0, 1}:
            raise ValueError(f"The {name} pairs need both matches and non-matches.")
    torch.manual_seed(seed)
    mean, std = np.nanmean(X_train, axis=0), np.nanstd(X_train, axis=0)
    mean = np.nan_to_num(mean)                                 # a feature that is always missing
    std = np.where(np.isfinite(std) & (std > 0), std, 1.0)
    model = DeepER(mean, std)

    positives = int(y_train.sum())
    loss_function = nn.BCEWithLogitsLoss(pos_weight=torch.tensor((len(y_train) - positives) / positives))
    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE, weight_decay=WEIGHT_DECAY)
    data = torch.utils.data.TensorDataset(torch.tensor(X_train, dtype=torch.float32),
                                          torch.tensor(y_train, dtype=torch.float32))
    batches = torch.utils.data.DataLoader(data, batch_size=BATCH_SIZE, shuffle=True,
                                          generator=torch.Generator().manual_seed(seed))

    best = None
    for _ in range(EPOCHS):
        model.train()
        for X, y in batches:
            optimizer.zero_grad()
            loss_function(model(X), y).backward()
            optimizer.step()
        threshold, score = select(y_val, model.predict_proba(X_val))
        if best is None or score > best[0]:
            best = (score, threshold, {key: value.clone() for key, value in model.state_dict().items()})

    _, threshold, state = best
    model.load_state_dict(state)
    return model, threshold


def save_classifier(model: DeepER, path):
    torch.save(model.state_dict(), path)


def load_classifier(path) -> DeepER:
    state = torch.load(path)
    if state["mean"].shape[0] != len(FEATURE_NAMES):
        raise ValueError(f"Model was trained with a different feature set; expected {', '.join(FEATURE_NAMES)}.")
    model = DeepER(state["mean"].numpy(), state["std"].numpy())
    model.load_state_dict(state)
    return model
