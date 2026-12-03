import pytest

from data_loader import DatasetName, TestSetName
from entity_matching.data_preparation import CATEGORIES, DATASET_CATEGORIES, load_pairs


@pytest.fixture(scope="module")
def pairs():
    return load_pairs(TestSetName.PLEIADES_TRISMEGISTOS, ["absolute_geography"], split="validation")


def test_every_candidate_has_a_label(pairs):
    assert pairs
    assert all(len(pair.candidates) == len(pair.labels) for pair in pairs)
    assert any(any(pair.labels) for pair in pairs)


def test_only_the_title_and_the_requested_categories_are_kept(pairs):
    records = [pair.query for pair in pairs] + [candidate for pair in pairs for candidate in pair.candidates]
    assert all(record.title for record in records)
    assert any(record.lat for record in records)
    assert not any(record.name_variants or record.title_ipa or record.country for record in records)


def test_every_dataset_defines_only_known_categories():
    assert all(set(categories) <= set(CATEGORIES) for categories in DATASET_CATEGORIES.values())


def test_pleiades_and_trismegistos_descriptions_are_aligned_onto_description():
    pairs = load_pairs(TestSetName.PLEIADES_TRISMEGISTOS, ["description"], split="validation")
    records = [pair.query for pair in pairs] + [candidate for pair in pairs for candidate in pair.candidates]

    assert not any(record.details or record.text_snippets for record in records)
    assert {record.dataset for record in records if record.description} == {DatasetName.PLEIADES,
                                                                            DatasetName.TRISMEGISTOS}


def test_an_unknown_category_or_split_is_rejected():
    with pytest.raises(ValueError, match="Unknown attribute categories"):
        load_pairs(TestSetName.MEHDIE, ["absolute"])
    with pytest.raises(ValueError, match="Unknown split"):
        load_pairs(TestSetName.MEHDIE, [], split="dev")
