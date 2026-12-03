"""Shared setup for the tests.

Run from the repo root:  python -m pytest   (or the Testing panel in VS Code)

The repo root is put on the import path by pyproject.toml ([tool.pytest.ini_options] pythonpath).
"""
"""Shared setup for the tests. Run from the repo root:  python -m pytest"""
import pytest

from data_loader import Dataset, DatasetName, Record

COLUMNS = ["id", "title", "title_ipa", "name_variants", "lat", "lon"]


def make_dataset(name: DatasetName, rows: list[dict]) -> Dataset:
    """A Dataset from a few rows; columns that are left out are empty strings."""
    return Dataset(name, [Record.from_row(name, {column: "" for column in COLUMNS} | row) for row in rows])


@pytest.fixture
def dataset_factory():
    return make_dataset
