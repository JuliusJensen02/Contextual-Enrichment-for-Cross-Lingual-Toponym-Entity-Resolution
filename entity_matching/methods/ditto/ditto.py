"""Ditto (Li et al., 2020) on our Pairs: a record pair is serialized as one text sequence and a fine-tuned
language model classifies it. See README.md.
"""
import random
from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from torch.utils import data

from .dataset import DittoDataset
from .model import DittoModel, train


def serialize(record) -> str:
    """'COL <attribute> VAL <value> ...' for every non-empty attribute of the record."""
    values = ((field.name, getattr(record, field.name)) for field in fields(record) if field.name not in ("dataset", "id"))
    return " ".join(f"COL {name} VAL {_one_line(value)}" for name, value in values if value)


def _one_line(value: str) -> str:
    """A line of Ditto input holds one tab-separated pair, so tabs and newlines become spaces."""
    return value.replace("\t", " ").replace("\n", " ")


def _lines(pairs) -> list[str]:
    return [f"{serialize(pair.query)}\t{serialize(candidate)}\t{int(label)}"
            for pair in pairs for candidate, label in zip(pair.candidates, pair.labels)]


def train_model(train_pairs, validation_pairs, out_dir: Path, *, lm: str, max_len: int,
                batch_size: int, epochs: int, seed: int, beta: float):
    """Fine-tune on the train pairs; the epoch with the best validation F-beta is saved to out_dir/model.pt."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)

    datasets = [DittoDataset(_lines(pairs), max_len=max_len, lm=lm) for pairs in (train_pairs, validation_pairs)]
    hp = SimpleNamespace(task=out_dir.name, logdir=str(out_dir.parent), lm=lm, batch_size=batch_size,
                         n_epochs=epochs, lr=3e-5, class_weighted=True, beta=beta)
    train(*datasets, hp)


def load_model(path: Path, lm: str) -> DittoModel:
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = DittoModel(device=device, lm=lm)
    model.load_state_dict(torch.load(path, map_location=device)["model"])
    return model.to(device).eval()


def match_probabilities(model: DittoModel, pairs, *, lm: str, max_len: int) -> list[float]:
    """The match probability of every query-candidate in the Pairs, in order."""
    dataset = DittoDataset(_lines(pairs), max_len=max_len, lm=lm)
    probabilities = []
    with torch.no_grad():
        for x, _ in data.DataLoader(dataset, batch_size=64, collate_fn=DittoDataset.pad):
            probabilities += model(x).softmax(dim=1)[:, 1].cpu().numpy().tolist()
    return probabilities
