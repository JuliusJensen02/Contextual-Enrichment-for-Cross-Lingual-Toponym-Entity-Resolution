from data_loader import DatasetName, Record
from entity_matching.methods.ditto.ditto import serialize


def test_serialize_keeps_only_non_empty_attributes_on_one_line():
    record = Record(DatasetName.KIMA, "k1", title="Cairo", lat="30.04", description="a city\ton the\nNile")

    assert serialize(record) == "COL title VAL Cairo COL lat VAL 30.04 COL description VAL a city on the Nile"
