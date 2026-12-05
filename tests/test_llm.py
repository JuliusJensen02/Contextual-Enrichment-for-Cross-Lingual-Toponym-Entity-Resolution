"""entity_matching/methods/llm/llm.py and predict_llm, without a server."""
import json

import pytest

from data_loader import DatasetName, Record
from entity_matching.data_preparation import Pair
from entity_matching import matching
from entity_matching.matching import predict_llm
from entity_matching.methods.llm import answers, llm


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
    monkeypatch.setenv("LLAMA_API_TOKEN", "test-token")
    monkeypatch.setattr(llm.requests, "post", lambda url, **kwargs: posted.update(url=url, **kwargs) or Response())

    assert llm.call_llm("Hello!", "llama") == '{"match": 1}'
    assert posted["url"] == "https://llm.example/v1/chat/completions"
    assert posted["json"]["model"] == "test-model"
    assert [m["role"] for m in posted["json"]["messages"]] == ["system", "user"]


class HTTPError(Exception):
    def __init__(self, status_code):
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


@pytest.fixture
def failing_calls(monkeypatch):
    """call_llm_once raises the given errors one by one, then answers; returns the list of attempts."""
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)
    attempts = []

    def install(*errors):
        def call_once(prompt, provider):
            attempts.append(provider)
            if len(attempts) <= len(errors):
                raise errors[len(attempts) - 1]
            return '{"match": 1}'
        monkeypatch.setattr(llm, "call_llm_once", call_once)
        return attempts
    return install


def test_timeouts_rate_limits_and_server_errors_are_retried(failing_calls):
    attempts = failing_calls(TimeoutError(), HTTPError(429), HTTPError(503))

    assert llm.call_llm("Hello!", "llama") == '{"match": 1}'
    assert len(attempts) == 4


def test_a_call_that_keeps_failing_raises_an_llm_error(failing_calls):
    attempts = failing_calls(*[TimeoutError()] * llm.ATTEMPTS)

    with pytest.raises(llm.LLMError, match=f"after {llm.ATTEMPTS} attempts"):
        llm.call_llm("Hello!", "llama")
    assert len(attempts) == llm.ATTEMPTS


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_a_wrong_token_model_or_url_is_not_retried(failing_calls, status):
    attempts = failing_calls(HTTPError(status))

    with pytest.raises(llm.LLMError, match="Not retried"):
        llm.call_llm("Hello!", "llama")
    assert len(attempts) == 1


def test_a_missing_setting_raises_an_llm_error_without_calling(monkeypatch):
    monkeypatch.delenv("CLAUDE_API_TOKEN", raising=False)
    monkeypatch.setattr(llm.requests, "post", lambda *args, **kwargs: pytest.fail("called"))

    with pytest.raises(llm.LLMError, match="CLAUDE_API_TOKEN"):
        llm.call_llm("Hello!", "anthropic")


def test_an_unknown_provider_is_rejected():
    with pytest.raises(ValueError, match="Unknown provider"):
        llm.call_llm("Hello!", "unknown")


@pytest.fixture
def answers_file(monkeypatch, tmp_path):
    """predict_llm saves its answers in tmp_path; returns the file and the list of prompts asked."""
    path = tmp_path / "answers.jsonl"
    monkeypatch.setattr(matching, "llm_answers_file", lambda provider, test_set, combination: path)
    monkeypatch.setenv("LLAMA_MODEL", "test-model")
    asked = []
    return path, asked


def ask_with(monkeypatch, asked, answer):
    def call(prompt, provider):
        asked.append(prompt)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(answers, "call_llm", call)


@pytest.mark.parametrize(("answer", "expected"), [('{"match": 2}', {("k1", "y2")}), ('{"match": 3}', set()),
                                                  ('{"match": 0}', set())])
def test_predict_llm_keeps_only_a_valid_selected_candidate(monkeypatch, answers_file, pair, answer, expected):
    ask_with(monkeypatch, answers_file[1], answer)

    assert predict_llm("llama", [pair], None, None, None) == expected


def test_every_answer_is_saved_and_a_new_start_asks_nothing_again(monkeypatch, answers_file, pair):
    path, asked = answers_file
    ask_with(monkeypatch, asked, '{"match": 1}')
    predict_llm("llama", [pair], None, None, None)
    ask_with(monkeypatch, asked, '{"match": 2}')

    assert predict_llm("llama", [pair], None, None, None) == {("k1", "y1")}
    assert len(asked) == 1
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["query"] == ["Kima", "k1"] and saved["match"] == "y1" and saved["model"] == "test-model"


def test_a_half_written_last_line_is_asked_again(monkeypatch, answers_file, pair):
    path, asked = answers_file
    path.write_text('{"query": ["Kima", "k1"], "candi', encoding="utf-8")  # power cut mid-line
    ask_with(monkeypatch, asked, '{"match": 1}')

    assert predict_llm("llama", [pair], None, None, None) == {("k1", "y1")}
    assert len(asked) == 1
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[-1])["match"] == "y1"


@pytest.mark.parametrize("change", ["candidate order", "model"])
def test_an_answer_for_other_candidates_or_another_model_is_asked_again(monkeypatch, answers_file, pair, change):
    path, asked = answers_file
    ask_with(monkeypatch, asked, '{"match": 1}')
    predict_llm("llama", [pair], None, None, None)
    if change == "model":
        monkeypatch.setenv("LLAMA_MODEL", "other-model")
    else:
        pair = Pair(pair.query, pair.candidates[::-1], pair.labels)

    assert predict_llm("llama", [pair], None, None, None) == {("k1", pair.candidates[0].id)}
    assert len(asked) == 2


def test_a_failing_call_keeps_the_answers_saved_before_it(monkeypatch, answers_file):
    path, asked = answers_file
    pairs = [Pair(record(f"k{i}", "Cairo"), [record("y1", "Al-Qahira")]) for i in range(3)]
    ask_with(monkeypatch, asked, '{"match": 1}')
    predict_llm("llama", pairs[:2], None, None, None)
    ask_with(monkeypatch, asked, llm.LLMError("server gone"))

    with pytest.raises(llm.LLMError):
        predict_llm("llama", pairs, None, None, None)
    assert [json.loads(line)["query"][1] for line in path.read_text(encoding="utf-8").splitlines()] == ["k0", "k1"]
