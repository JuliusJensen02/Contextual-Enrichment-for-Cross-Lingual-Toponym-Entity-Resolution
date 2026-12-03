"""entity_matching/methods/llm/llm.py and predict_llm, without a server."""
import json

import pytest

from data_loader import DatasetName, Record
from entity_matching.data_preparation import Pair
from entity_matching.matching import predict_llm
from entity_matching.methods.llm import llm


def record(record_id, title, **fields):
    return Record(DatasetName.KIMA, record_id, title=title, **fields)


@pytest.fixture
def pair():
    return Pair(record("k1", "Cairo", lat="30.04"), [record("y1", "Al-Qahira"), record("y2", "Alexandria")])


def test_the_prompt_has_every_attribute_any_record_has_and_numbers_the_candidates(pair):
    prompt = llm.create_prompt(pair.query, pair.candidates)
    candidates = json.loads(prompt.split("Candidate records:\n")[1].split("\n\nWhich")[0])

    assert candidates == [{"candidate": 1, "title": "Al-Qahira", "lat": ""},
                          {"candidate": 2, "title": "Alexandria", "lat": ""}]
    assert '"country"' not in prompt


@pytest.mark.parametrize(("answer", "number"), [('{"match": 2}', 2), ('{"match":0}', 0), ("No match", 0)])
def test_selected_candidate(answer, number):
    assert llm.selected_candidate(answer) == number


def test_llama_posts_the_system_and_user_messages(monkeypatch):
    posted = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": '{"match": 1}'}}]}

    monkeypatch.setenv("LLAMA_API_URL", "https://llm.example/v1/chat/completions")
    monkeypatch.setenv("LLAMA_MODEL", "test-model")
    monkeypatch.setattr(llm.requests, "post", lambda url, **kwargs: posted.update(url=url, **kwargs) or Response())

    assert llm.call_llm("Hello!", "llama") == '{"match": 1}'
    assert posted["url"] == "https://llm.example/v1/chat/completions"
    assert posted["json"]["model"] == "test-model"
    assert [m["role"] for m in posted["json"]["messages"]] == ["system", "user"]


def test_an_unknown_provider_is_rejected():
    with pytest.raises(ValueError, match="Unknown provider"):
        llm.call_llm("Hello!", "unknown")


@pytest.mark.parametrize(("answer", "expected"), [('{"match": 2}', {("k1", "y2")}), ('{"match": 3}', set()),
                                                  ('{"match": 0}', set())])
def test_predict_llm_keeps_only_a_valid_selected_candidate(monkeypatch, pair, answer, expected):
    monkeypatch.setattr(llm, "call_llm", lambda prompt, provider: answer)

    assert predict_llm([pair], None, None, None) == expected
