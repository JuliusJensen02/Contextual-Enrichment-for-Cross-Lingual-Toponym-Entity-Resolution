from types import SimpleNamespace

import numpy as np
import pytest

import entity_matching.methods.deeper.deeper as deeper

VECTORS = {
    "Babylon": [1.0, 0.0],
    "Bābili": [0.8, 0.6],
    "Egypt": [0.0, 1.0],
    "Aegyptus": [0.0, 1.0],
    "city": [1.0, 0.0],
}


class FakeEncoder:
    def __init__(self):
        self.calls = []

    def encode(self, texts, **kwargs):
        self.calls.append(list(texts))
        return np.asarray([VECTORS[text] for text in texts], dtype=np.float32)


@pytest.fixture
def encoder(monkeypatch):
    fake = FakeEncoder()
    monkeypatch.setattr(deeper, "get_model", lambda: fake)
    return fake


def record(record_id, title, *, country="", lat="", lon="", begin="", end="", ipa=""):
    return SimpleNamespace(
        id=record_id, title=title, name_variants="", title_ipa=ipa, country=country, types="city",
        lat=lat, lon=lon, begin_date=begin, end_date=end,
    )


def test_features_combine_text_similarity_and_toponym_attributes(encoder):
    source = record("s1", "Babylon", country="Egypt", lat="30", lon="31", begin="-500", end="100", ipa="bæbɪlən")
    target = record("t1", "Bābili", country="Aegyptus", lat="30", lon="31", begin="-200", end="200", ipa="bæbɪlən")

    features = dict(zip(deeper.FEATURE_NAMES, deeper.compare(*deeper.encode_records([source, target]))))

    assert len(features) == len(deeper.FEATURE_NAMES)
    assert features["title_similarity"] == pytest.approx(0.8)
    assert np.isnan(features["name_variants_similarity"])
    assert features["country_similarity"] == pytest.approx(1.0)
    assert np.isnan(features["capital_similarity"])
    assert features["types_similarity"] == pytest.approx(1.0)
    assert np.isnan(features["description_similarity"])
    assert [features[name] for name in ("phonetic_similarity", "geo_distance_km", "temporal_overlap",
                                        "temporal_gap_years")] == pytest.approx([1.0, 0.0, 1.0, 0.0])
    assert np.isnan(features["population_log_diff"])
    assert len(encoder.calls) == 1                        # one batched call, each text once
    assert sorted(encoder.calls[0]) == sorted(set(encoder.calls[0]))


def test_text_fields_are_only_compared_with_the_same_field(monkeypatch):
    vectors = {"Babylon": [1.0, 0.0], "Bābili": [0.0, 1.0], "Egypt": [1.0, 0.0], "Nubia": [0.0, 1.0],
               "Ancient city; capital of Egypt": [1.0, 0.0], "Later a village": [0.0, 1.0]}
    monkeypatch.setattr(deeper, "get_model", lambda: SimpleNamespace(
        encode=lambda texts, **kwargs: np.asarray([vectors[text] for text in texts], dtype=np.float32)))
    query = SimpleNamespace(id="q", title="Babylon", name_variants="Babylon | Bābili; Babylon", wiki_title="Babylon",
                            country="Egypt", description="Ancient city; capital of Egypt | Later a village")
    candidate = SimpleNamespace(id="c", title="Babylon", name_variants="Bābili", country="Egypt",
                                neighbours="Nubia", description="Ancient city; capital of Egypt")

    features = dict(zip(deeper.FEATURE_NAMES, deeper.compare(*deeper.encode_records([query, candidate]))))

    assert features["name_variants_similarity"] == pytest.approx(np.sqrt(0.5))  # the repeated "Babylon" counts once
    assert np.isnan(features["wiki_title_similarity"])
    # the candidate's neighbour does not dilute the matching country
    assert features["country_similarity"] == pytest.approx(1.0)
    assert np.isnan(features["neighbours_similarity"])
    assert features["description_similarity"] == pytest.approx(np.sqrt(0.5))  # split on | only, not on ;


def separable_data(seed=0, n=200):
    """Features where the first one tells matches apart; a third of the other values is missing."""
    rng = np.random.default_rng(seed)
    y = np.array([0, 1] * (n // 2))
    X = rng.normal(size=(n, len(deeper.FEATURE_NAMES))).astype(np.float32)
    X[:, 0] = y * 2.0 + rng.normal(0, 0.3, n)
    X[:, 1:][rng.random((n, len(deeper.FEATURE_NAMES) - 1)) < 0.33] = np.nan
    return X, y


def test_the_network_learns_keeps_the_best_epoch_and_survives_save_and_load(tmp_path, monkeypatch):
    monkeypatch.setattr(deeper, "EPOCHS", 4)
    X, y = separable_data()
    scores = []

    def select(labels, probabilities):
        score = float(np.mean((probabilities >= 0.5) == labels)) - len(scores) * 0.01  # earlier epochs score higher
        scores.append(score)
        return 0.1 * len(scores), score

    model, threshold = deeper.train_classifier(X, y, X, y, select, seed=13)

    assert len(scores) == 4
    assert threshold == pytest.approx(0.1 * (int(np.argmax(scores)) + 1))  # the threshold of the best epoch
    probabilities = model.predict_proba(X)
    assert np.mean((probabilities >= 0.5) == y) > 0.9

    deeper.save_classifier(model, tmp_path / "deeper.pt")
    assert np.allclose(deeper.load_classifier(tmp_path / "deeper.pt").predict_proba(X), probabilities)


def test_training_is_reproducible_with_a_seed(monkeypatch):
    monkeypatch.setattr(deeper, "EPOCHS", 2)
    X, y = separable_data()
    select = lambda labels, probabilities: (0.5, 0.0)  # noqa: E731

    first, _ = deeper.train_classifier(X, y, X, y, select, seed=13)
    second, _ = deeper.train_classifier(X, y, X, y, select, seed=13)

    assert np.array_equal(first.predict_proba(X), second.predict_proba(X))


def test_train_requires_both_labels():
    X, y = separable_data()
    with pytest.raises(ValueError, match="both matches and non-matches"):
        deeper.train_classifier(X, np.ones_like(y), X, y, lambda *_: (0.5, 0.0), seed=13)
