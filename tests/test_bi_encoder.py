import numpy as np
import pytest

import entity_matching.methods.bi_encoder.bi_encoder as bi_encoder
from data_loader import DatasetName, Record
from entity_matching.data_preparation import Pair


class FakeEncoder:
    def encode(self, texts, **kwargs):
        return np.array([[1.0, 0.0] if text.startswith("B") else [0.0, 1.0] for text in texts], dtype=np.float32)


@pytest.fixture(autouse=True)
def encoder(monkeypatch):
    monkeypatch.setattr(bi_encoder, "get_model", lambda: FakeEncoder())


def record(dataset, record_id, title, **fields):
    return Record(dataset, record_id, title=title, **fields)


def test_features_are_read_from_the_record_fields():
    query = record(DatasetName.KIMA, "1", "Babylon", lat="30", lon="31", begin_date="-500", end_date="100")
    candidate = record(DatasetName.YAQUT, "1", "Bābil", lat="30", lon="31", inception="-200", dissolved="200",
                       instance_of_label="city")

    X, y = bi_encoder.pair_features([Pair(query, [candidate], [True])])

    features = dict(zip(bi_encoder.FEATURE_NAMES, X[0]))
    assert features["name_cos"] == pytest.approx(1.0)
    assert np.isnan(features["classification_cos"])            # the query has no type
    assert features["geo_km"] == pytest.approx(0.0)
    assert (features["temporal_overlap"], features["temporal_gap_years"]) == (1.0, 0.0)
    assert y.tolist() == [1]


def test_several_points_use_the_closest_pair():
    query = record(DatasetName.KIMA, "1", "Babylon", lat="10 | 30", lon="10 | 31")
    candidate = record(DatasetName.YAQUT, "1", "Bābil", lat="30", lon="31")

    X, _ = bi_encoder.pair_features([Pair(query, [candidate], [True])])

    assert X[0][bi_encoder.FEATURE_NAMES.index("geo_km")] == pytest.approx(0.0)


def test_text_features_compare_the_best_matching_values_of_all_category_fields():
    # FakeEncoder: texts starting with "B" point one way, all others the other way
    query = record(DatasetName.WIKIDATA_ZH, "1", "Babylon", name_variants="Xx; Yy", country="Babylonia",
                   capital="Cairo", population="1000", description="Ancient city; capital of Babylonia")
    candidate = record(DatasetName.WIKIDATA_RU, "1", "Bābil", wiki_title="Babil", country="Assyria",
                       neighbours="Kish", population="10000", described_by="Bible")

    features = dict(zip(bi_encoder.FEATURE_NAMES, bi_encoder.pair_features([Pair(query, [candidate], [True])])[0][0]))

    assert features["name_variants_cos"] == pytest.approx(0.0)           # wiki_title is used (else NaN), no value matches
    # only country vs country counts: across fields, capital "Cairo" would match neighbour "Kish" (cosine 1)
    assert features["relational_geography_cos"] == pytest.approx(0.0)
    assert features["population_log_diff"] == pytest.approx(np.log(10))
    assert bi_encoder._values(query, "name_variants") == [("name_variants", "Xx"), ("name_variants", "Yy")]
    assert bi_encoder._values(query, "description") == [("description", "Ancient city; capital of Babylonia")]


def test_relational_geography_without_a_shared_field_is_missing():
    query = record(DatasetName.WIKIDATA_ZH, "1", "Babylon", capital="Cairo")
    candidate = record(DatasetName.WIKIDATA_RU, "1", "Bābil", neighbours="Kish")

    X, _ = bi_encoder.pair_features([Pair(query, [candidate], [True])])

    assert np.isnan(X[0][bi_encoder.FEATURE_NAMES.index("relational_geography_cos")])


def test_a_nan_coordinate_is_missing_instead_of_far_away():
    query = record(DatasetName.KIMA, "1", "Babylon", lat="nan", lon="31")
    candidate = record(DatasetName.YAQUT, "1", "Bābil", lat="30", lon="31")

    X, _ = bi_encoder.pair_features([Pair(query, [candidate], [True])])

    assert np.isnan(X[0][bi_encoder.FEATURE_NAMES.index("geo_km")])


def test_tune_returns_a_model_with_its_validation_threshold():
    rng = np.random.default_rng(0)
    y = np.array([0, 1] * 20)
    X = np.c_[y + rng.normal(0, 0.1, len(y)), rng.normal(size=len(y))].astype(np.float32)
    X = np.c_[X, np.zeros((len(y), len(bi_encoder.FEATURE_NAMES) - 2), dtype=np.float32)]

    best = bi_encoder.tune(X, y, X, y, trials=2, beta=5.0, seed=13)

    assert set(best) >= {"clf", "threshold", "params"}
    assert ((best["clf"].predict_proba(X)[:, 1] >= best["threshold"]) == y).all()
