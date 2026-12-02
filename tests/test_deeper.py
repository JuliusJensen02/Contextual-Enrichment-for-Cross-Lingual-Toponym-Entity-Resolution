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

    features = deeper.compare(*deeper.encode_records([source, target]))

    assert len(features) == len(deeper.FEATURE_NAMES)
    assert features[0] == pytest.approx(0.8)              # title
    assert np.isnan(features[1])                          # name_variants missing
    assert features[2:4] == pytest.approx([1.0, 1.0])     # relational_geography, classification
    assert np.isnan(features[4])                          # description missing
    assert features[5:9] == pytest.approx([1.0, 0.0, 1.0, 0.0])
    assert np.isnan(features[9])                          # no population
    assert len(encoder.calls) == 1                        # one batched call, each text once
    assert sorted(encoder.calls[0]) == sorted(set(encoder.calls[0]))


def test_relation_fields_are_only_compared_with_the_same_field(monkeypatch):
    vectors = {"Egypt": [0.0, 1.0], "Nubia": [1.0, 0.0], "Memphis": [1.0, 0.0], "Thebes": [0.6, 0.8]}
    monkeypatch.setattr(deeper, "get_model", lambda: SimpleNamespace(
        encode=lambda texts, **kwargs: np.asarray([vectors[text] for text in texts], dtype=np.float32)))
    query = SimpleNamespace(id="q", title="", country="Egypt", capital="Memphis", neighbours="")
    candidate = SimpleNamespace(id="c", title="", country="Egypt", capital="Thebes", neighbours="Nubia")

    query_enc, candidate_enc = deeper.encode_records([query, candidate])

    # country 1.0 and capital 0.6 average to 0.8; the candidate's neighbour Nubia is never compared with Memphis
    assert deeper._similarity(query_enc["relational_geography"], candidate_enc["relational_geography"]) == pytest.approx(0.8)
    no_shared_field = deeper.encode_records([SimpleNamespace(id="n", title="", country="", capital="", neighbours="Nubia")])[0]
    assert np.isnan(deeper._similarity(query_enc["relational_geography"], no_shared_field["relational_geography"]))


def test_descriptions_are_only_split_on_bars():
    record = SimpleNamespace(description="Ancient city; capital of Egypt | Later a village", details="", described_by="",
                             text_snippets="")

    assert deeper._attribute_values(record, "description") == {
        "description": ["Ancient city; capital of Egypt", "Later a village"]}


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
