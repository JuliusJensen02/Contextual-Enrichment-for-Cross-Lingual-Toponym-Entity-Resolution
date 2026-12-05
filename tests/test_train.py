"""entity_matching/train.py must train and tune on the train and validation splits only; the test split is unseen."""
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from data_loader import DatasetName, Record, TestSetName
from entity_matching import train
from entity_matching.methods.bi_encoder import bi_encoder
from entity_matching.methods.deeper import deeper
from entity_matching.methods.ditto import ditto
from entity_matching.data_preparation import Pair

X, Y = np.zeros((2, 1)), np.array([1, 0])


class Classifier:
    def predict_proba(self, X):
        return np.array([[0.1, 0.9], [0.9, 0.1]])

    def save_model(self, path):
        path.write_text("{}")


@pytest.fixture
def loaded_splits(monkeypatch, tmp_path):
    splits = []

    def load_pairs(test_set, combination, split="test"):
        splits.append(split)
        query, candidates = Record(DatasetName.KIMA, "k1"), [Record(DatasetName.YAQUT, "y1"), Record(DatasetName.YAQUT, "y2")]
        return [Pair(query, candidates, [True, False])]

    monkeypatch.setattr(train, "load_pairs", load_pairs)
    monkeypatch.setattr(train, "model_dir", lambda method, *args: tmp_path / method)

    monkeypatch.setattr(bi_encoder, "pair_features", lambda pairs: (X, Y))
    monkeypatch.setattr(bi_encoder, "tune", lambda *a, **k: {"clf": Classifier(), "threshold": 0.5, "params": {}})

    monkeypatch.setattr(deeper, "pair_features", lambda pairs: (X, Y))
    monkeypatch.setattr(deeper, "train_classifier", lambda *args: (Classifier(), 0.5))
    monkeypatch.setattr(deeper, "save_classifier", lambda model, path: path.write_text(""))

    def train_model(train_pairs, validation_pairs, out_dir, **kwargs):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "model.pt").write_text("")

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(ditto, "train_model", train_model)
    monkeypatch.setattr(ditto, "load_model", lambda path, lm: SimpleNamespace())
    monkeypatch.setattr(ditto, "match_probabilities", lambda model, pairs, **kwargs: [0.9, 0.1])
    return splits


@pytest.mark.parametrize("method", train.TRAINERS)
def test_training_never_loads_the_test_split(loaded_splits, method):
    train.TRAINERS[method](TestSetName.MEHDIE, ["name_variants"], 13)

    assert loaded_splits and set(loaded_splits) <= {"train", "validation"}


@pytest.mark.parametrize("method", train.TRAINERS)
def test_a_model_without_threshold_is_trained_again_and_a_finished_one_skipped(loaded_splits, tmp_path, method):
    (tmp_path / method).mkdir()
    (tmp_path / method / "model.pt").write_text("from a stopped training")
    (tmp_path / method / "model.json").write_text("from a stopped training")

    train.TRAINERS[method](TestSetName.MEHDIE, ["name_variants"], 13)
    assert loaded_splits and (tmp_path / method / "threshold.json").exists()
    assert not (tmp_path / method / "threshold.json.tmp").exists()

    loaded_splits.clear()
    train.TRAINERS[method](TestSetName.MEHDIE, ["name_variants"], 13)
    assert loaded_splits == []
