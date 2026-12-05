"""entity_matching/run.py: methods chosen per computer, the LLMs once, and stopping and starting again at any time."""
import csv

import pytest

from data_loader import DatasetName, Record, TestSetName
from entity_matching import run
from entity_matching.data_preparation import Pair
from entity_matching.methods.llm.llm import LLMError


@pytest.fixture
def runs(monkeypatch, tmp_path):
    """One combination and test set, two seeds; each predictor records its calls. Returns the calls."""
    calls = []
    pair = Pair(Record(DatasetName.KIMA, "k1"), [Record(DatasetName.YAQUT, "y1")], [True])

    def predictor(method):
        def predict(pairs, test_set, combination, seed):
            calls.append((method, seed))
            if method == "llm_openai":
                raise LLMError("still failing")
            return {("k1", "y1")}
        return predict

    monkeypatch.setattr(run, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(run, "COMBINATIONS", [["name_variants"], []])
    monkeypatch.setattr(run, "TEST_SETS", [TestSetName.MEHDIE])
    monkeypatch.setattr(run, "SEEDS", [13, 42])
    monkeypatch.setattr(run, "load_pairs", lambda *args, **kwargs: [pair])
    monkeypatch.setattr(run, "PREDICTORS", {method: predictor(method) for method in run.METHODS})
    monkeypatch.setattr("entity_matching.config.COMBINATIONS", [["name_variants"], []])
    return calls


def test_groups_choose_the_methods_of_each_computer():
    assert run.parse_methods(["trained"]) == ["bi_encoder", "deeper", "ditto"]
    assert run.parse_methods(["llm"]) == ["llm_llama", "llm_openai", "llm_anthropic"]
    assert run.parse_methods(["llm_llama", "ditto"]) == ["ditto", "llm_llama"]


def test_trained_methods_run_per_seed_and_llms_once(runs):
    run.main(["ditto", "llm_llama"])

    assert runs == [("ditto", 13), ("ditto", 42), ("llm_llama", "")] * 2


def test_a_second_start_runs_nothing_again(runs):
    run.main(["ditto", "llm_llama"])
    runs.clear()

    run.main(["ditto", "llm_llama"])
    assert runs == []


def test_an_llm_that_keeps_failing_is_stopped_and_the_others_go_on(runs, tmp_path):
    assert run.main(run.parse_methods(["llm"])) == 1

    assert runs.count(("llm_openai", "")) == 1  # not tried again for the second combination
    assert runs.count(("llm_anthropic", "")) == 2
    assert not (tmp_path / "llm_openai.csv").exists()


def test_every_method_has_its_own_results_file(runs, tmp_path):
    run.main(run.parse_methods(["trained"]))

    with open(tmp_path / "deeper.csv", encoding="utf-8") as file:
        assert {row["method"] for row in csv.DictReader(file)} == {"deeper"}


def test_a_row_cut_off_by_a_crash_is_run_again_on_its_own_line(runs, tmp_path):
    run.main(["deeper"])
    path = tmp_path / "deeper.csv"
    path.write_text(path.read_text(encoding="utf-8")[:-20], encoding="utf-8")  # crash while writing the last row
    runs.clear()

    run.main(["deeper"])
    assert runs == [("deeper", 42)]
    with open(path, encoding="utf-8") as file:
        assert len(run.finished_runs("deeper")) == 4 == sum(1 for row in csv.DictReader(file) if row["f5"])
