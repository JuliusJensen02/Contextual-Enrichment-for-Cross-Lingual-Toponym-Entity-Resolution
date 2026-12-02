from types import SimpleNamespace

import numpy as np
import pytest

import entity_matching.methods.deeper.deeper as deeper
from entity_matching.data_preparation import Pair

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


def test_train_save_load_and_match(encoder, tmp_path):
    query = record("s1", "Babylon")
    positive, negative = record("t1", "Bābili"), record("t2", "city", country="Egypt")
    pair = Pair(query, [positive, negative], [True, False])

    classifier = deeper.train_classifier([pair], n_estimators=5)
    deeper.save_classifier(classifier, tmp_path / "deeper.joblib")
    loaded = deeper.load_classifier(tmp_path / "deeper.joblib")

    X, _ = deeper.pair_features([pair])
    probabilities = loaded.predict_proba(X)[:, 1]
    assert len(probabilities) == 2
    assert all(0.0 <= p <= 1.0 for p in probabilities)


def test_train_requires_both_labels(encoder):
    pair = Pair(record("s1", "Babylon"), [record("t1", "Bābili")], [True])
    with pytest.raises(ValueError, match="both matches and non-matches"):
        deeper.train_classifier([pair])
