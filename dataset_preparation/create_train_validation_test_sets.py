"""Split the stored candidates of every test set into train, validation and test sets.

    python -m dataset_preparation.create_train_validation_test_sets

Reads the candidates in datasets/03_candidate_generation/ and writes
datasets/04_train_validation_test/<test set>/{train,validation,test}.tsv, one row per query-candidate:
source_dataset, source_id, target_dataset, target_id, label (1 = golden link in datasets/em/).

Every candidate that is a golden link is kept, plus the HARD_NEGATIVES_PER_RECORD best-scoring other candidates.
All candidates of one query record go to the same split. Records with and without a golden link among their
candidates are split separately, so every split gets its share of the matches. The candidates of a query record
are shuffled, so the golden link is not always the first candidate (the LLM would see that).
"""
import csv
import random
from pathlib import Path

from data_loader import DatasetName, TestSetLoader, TestSetName

OUT_DIR = Path(__file__).resolve().parents[1] / "datasets" / "04_train_validation_test"
SPLIT = (0.6, 0.2, 0.2)  # train, validation, test
HARD_NEGATIVES_PER_RECORD = 20  # per query record and candidate set, best score first
SEED = 42
EXCLUDED_DATASETS = {DatasetName.THURAYYA}  # candidate sets with one of these datasets are left out

# One labelled query-candidate: (source dataset, source id, target dataset, target id, is golden link)
Row = tuple[DatasetName, str, DatasetName, str, bool]


def rows_per_query_record(test_set: TestSetName) -> list[list[Row]]:
    """The labelled candidates of each query record, in candidate file order."""
    rows: dict[tuple[DatasetName, str], list[Row]] = {}
    for candidate_set in TestSetLoader().load_candidates(test_set):
        source, target = candidate_set.source.name, candidate_set.target.name
        if EXCLUDED_DATASETS & {source, target}:
            continue
        for source_id in candidate_set.candidates:
            positives, negatives = candidate_set.split_candidates(source_id)
            rows.setdefault((source, source_id), []).extend(
                [(source, source_id, target, target_id, True) for target_id in positives]
                + [(source, source_id, target, target_id, False) for target_id in negatives[:HARD_NEGATIVES_PER_RECORD]])
    return list(rows.values())


def split(records: list[list[Row]]) -> tuple[list[Row], list[Row], list[Row]]:
    """Shuffled records go to train until it holds its share of the rows, then to validation, then to test.
    The candidates of each record are shuffled too."""
    rng = random.Random(SEED)
    rng.shuffle(records)
    for rows in records:
        rng.shuffle(rows)
    train, validation, test = [], [], []
    with_match = [rows for rows in records if any(row[4] for row in rows)]
    without_match = [rows for rows in records if not any(row[4] for row in rows)]
    for group in (with_match, without_match):
        total = sum(len(rows) for rows in group)
        train_size, validation_size = int(SPLIT[0] * total), int(SPLIT[1] * total)
        inserted = 0
        for rows in group:
            inserted += len(rows)
            if inserted < train_size:
                train += rows
            elif inserted < train_size + validation_size:
                validation += rows
            else:
                test += rows
    return train, validation, test


def save(test_set: TestSetName, name: str, rows: list[Row]):
    folder = OUT_DIR / test_set.datasets[0].folder
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{name}.tsv", "w", encoding="utf8", newline="") as file:
        writer = csv.writer(file, delimiter="\t")
        writer.writerow(["source_dataset", "source_id", "target_dataset", "target_id", "label"])
        for source, source_id, target, target_id, label in rows:
            writer.writerow([source.label, source_id, target.label, target_id, int(label)])


def main():
    for test_set in TestSetName:
        splits = split(rows_per_query_record(test_set))
        for name, rows in zip(("train", "validation", "test"), splits):
            save(test_set, name, rows)
            matches = sum(row[4] for row in rows)
            print(f"{test_set.name} {name}: {len(rows)} rows, {matches} positive, {len(rows) - matches} negative")


if __name__ == "__main__":
    main()
