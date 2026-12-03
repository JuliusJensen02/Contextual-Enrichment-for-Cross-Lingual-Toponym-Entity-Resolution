"""Data preparation for the entity matching methods.

Reads the labelled candidates of a split (datasets/04_train_validation_test/<test set>/<split>.tsv,
one row per query-candidate with columns source_dataset, source_id, target_dataset, target_id, label),
fills in the full records from datasets/02_minimized_datasets, keeps only the requested attribute
categories, and aligns the differently named columns of a test set's datasets (ALIGNED_FIELDS). Full
records are cached per dataset, so changing the categories between runs is cheap.
"""
import re
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from data_loader import DatasetName, Record, TestSetName

DATASETS_ROOT = Path(__file__).resolve().parents[1] / "datasets"
SPLITS = ("train", "validation", "test")
_DATASETS_BY_LABEL = {dataset.label: dataset for dataset in DatasetName}

# The record fields of each attribute category, per dataset. The title (the "names" category) is always kept.
_BASE_CATEGORIES = {
    "name_variants":        ["title_ipa", "name_variants"],
    "absolute_geography":   ["lat", "lon"],
    "relational_geography": ["country"],
    "temporal":             ["begin_date", "end_date"],
    "classification":       ["types"],
}
_WIKI_CATEGORIES = {
    "name_variants":        ["title_ipa", "name_variants", "wiki_title"],
    "absolute_geography":   ["lat", "lon"],
    "relational_geography": ["country", "capital", "neighbours", "population"],
    "temporal":             ["inception", "dissolved"],
    "classification":       ["instance_of_label"],
    "description":          ["description", "described_by"],
}
DATASET_CATEGORIES = {
    DatasetName.KIMA:         {**_BASE_CATEGORIES, "description": ["description"]},
    DatasetName.THURAYYA:     {**_BASE_CATEGORIES, "description": ["description"]},
    DatasetName.YAQUT:        {**_BASE_CATEGORIES, "description": ["description"]},
    DatasetName.PLEIADES:     {**_BASE_CATEGORIES, "description": ["details", "description"]},
    DatasetName.TRISMEGISTOS: {**_BASE_CATEGORIES, "description": ["text_snippets"]},
    DatasetName.WIKIDATA_RU:  _WIKI_CATEGORIES,
    DatasetName.WIKIDATA_ZH:  _WIKI_CATEGORIES,
}
CATEGORIES = list(_WIKI_CATEGORIES)

# Within a test set the datasets share their columns, so the methods only compare a field with the same field. The
# exception is the Pleiades-Trismegistos pair, which describes a place in differently named columns: for that pair
# they are read as one description field (values separated by |).
ALIGNED_FIELDS = {
    TestSetName.PLEIADES_TRISMEGISTOS: {
        DatasetName.PLEIADES:     {"description": ("description", "details")},
        DatasetName.TRISMEGISTOS: {"description": ("text_snippets",)},
    },
}

# Language tags such as "Κόλχοι@grc" (Pleiades) and "Innsbruck@de" (Kima), at the end of each name in a cell.
_LANGUAGE_TAG = re.compile(r"@[A-Za-z-]+(?=\s*(?:[|;،]|$))")
_NAME_FIELDS = ("title", "name_variants", "wiki_title")


class Pair(NamedTuple):
    """A query record and its candidates; `labels[i]` is True when `candidates[i]` is a golden link."""
    query: Record
    candidates: list[Record]
    labels: list[bool] = []


def load_pairs(test_set: TestSetName, attribute_categories: list[str], split: str = "test") -> list[Pair]:
    """The labelled Pairs of one split, with only the title and the given attribute categories filled in, and the
    fields of the test set's datasets aligned (ALIGNED_FIELDS).

        pairs = load_pairs(TestSetName.MEHDIE, ["name_variants", "absolute_geography"], split="train")
    """
    unknown = set(attribute_categories) - set(CATEGORIES)
    if unknown:
        raise ValueError(f"Unknown attribute categories {sorted(unknown)}. Valid: {CATEGORIES}")
    if split not in SPLITS:
        raise ValueError(f"Unknown split '{split}'. Valid: {list(SPLITS)}")

    path = DATASETS_ROOT / "04_train_validation_test" / test_set.datasets[0].folder / f"{split}.tsv"
    rows = pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False, encoding="utf-8-sig")

    # One Pair per (source dataset, source id, target dataset), in file order.
    aligned = ALIGNED_FIELDS.get(test_set, {})
    pairs: dict[tuple[str, str, str], Pair] = {}
    columns = ["source_dataset", "source_id", "target_dataset", "target_id", "label"]
    for source_label, source_id, target_label, target_id, label in zip(*(rows[c] for c in columns)):
        key = (source_label, source_id, target_label)
        if key not in pairs:
            query = _load_records(_DATASETS_BY_LABEL[source_label])[source_id]
            pairs[key] = Pair(_align(_keep_categories(query, attribute_categories), aligned), [], [])
        candidate = _load_records(_DATASETS_BY_LABEL[target_label])[target_id]
        pairs[key].candidates.append(_align(_keep_categories(candidate, attribute_categories), aligned))
        pairs[key].labels.append(label == "1")
    return list(pairs.values())


@lru_cache(maxsize=None)
def _load_records(dataset: DatasetName) -> dict[str, Record]:
    """All records of a dataset with all their fields, by id. Language tags are removed from the names."""
    path = DATASETS_ROOT / "02_minimized_datasets" / dataset.folder / dataset.file
    rows = pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False, encoding="utf-8-sig")
    for field in _NAME_FIELDS:
        if field in rows:
            rows[field] = rows[field].str.replace(_LANGUAGE_TAG, "", regex=True)
    records = (Record.from_row(dataset, row) for row in rows.to_dict("records"))
    return {record.id: record for record in records}


def _keep_categories(record: Record, categories: list[str]) -> Record:
    """A copy of the record with only id, title and the fields of the given categories."""
    fields = {"id", "title"}
    for category in categories:
        fields.update(DATASET_CATEGORIES[record.dataset].get(category, []))
    return Record.from_row(record.dataset, {field: getattr(record, field) for field in fields})


def _align(record: Record, aligned: dict) -> Record:
    """The record with the source fields of its dataset (in `aligned`) joined into the target field they align to."""
    updates = {}
    for target, sources in aligned.get(record.dataset, {}).items():
        updates.update({source: "" for source in sources})
        updates[target] = " | ".join(value for source in sources if (value := getattr(record, source).strip()))
    return replace(record, **updates) if updates else record
