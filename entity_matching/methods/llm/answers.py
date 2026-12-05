"""Asking an LLM about every query record of a run, with every answer saved the moment it arrives.

The answers of one run (provider, test set, combination) are one JSON line per query record in its answers file
(entity_matching.config.llm_answers_file):

    {"query": ["Kima", "138113"], "candidates": ["4521", ...], "model": "llama3.3-70B",
     "answer": "{\"match\": 2}", "match": "4521"}

"match" is the id of the chosen candidate, or null when the LLM chose none. A run that stopped for any reason
(Ctrl+C, crash, lost connection, power cut, another computer) continues where it stopped: a query record is asked
again only when it has no saved answer for the same candidates, in the same order, from the same model. Every line
is written whole and flushed to disk at once; a half-written last line is ignored and that query asked again.
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .llm import SETTINGS, call_llm, create_prompt, selected_candidate

PROGRESS_EVERY = 100  # answers


def answer_all(pairs, provider: str, path: Path, workers: int) -> dict[tuple[str, str], str | None]:
    """(query dataset label, query id) -> the id of the chosen candidate, or None, for every Pair. Missing answers
    are asked with `workers` calls at the same time and appended to `path` one by one. An LLMError (a call that keeps
    failing) stops the run; the answers saved until then are kept."""
    model = os.getenv(SETTINGS[provider][0])
    saved = read_answers(path)
    answers, todo = {}, []
    for pair in pairs:
        line = saved.get(_key(pair.query))
        if line and line["candidates"] == _ids(pair) and line["model"] == model:
            answers[_key(pair.query)] = line["match"]
        else:
            todo.append(pair)
    if not todo:
        return answers
    print(f"  {provider}: {len(answers)} answers saved, {len(todo)} to ask -> {path}")

    path.parent.mkdir(parents=True, exist_ok=True)
    _end_with_newline(path)
    pool = ThreadPoolExecutor(workers)
    try:
        futures = {pool.submit(call_llm, create_prompt(pair.query, pair.candidates), provider): pair for pair in todo}
        with open(path, "a", encoding="utf-8") as file:
            for done, future in enumerate(as_completed(futures), start=1):
                pair, answer = futures[future], future.result()
                number = selected_candidate(answer)
                match = pair.candidates[number - 1].id if 0 < number <= len(pair.candidates) else None
                line = {"query": list(_key(pair.query)), "candidates": _ids(pair), "model": model,
                        "answer": answer, "match": match}
                file.write(json.dumps(line, ensure_ascii=False) + "\n")
                file.flush()
                os.fsync(file.fileno())
                answers[_key(pair.query)] = match
                if done % PROGRESS_EVERY == 0 or done == len(todo):
                    print(f"  {provider}: {done}/{len(todo)} asked", flush=True)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)  # on Ctrl+C or an error: ask nothing more
    return answers


def read_answers(path: Path) -> dict[tuple[str, str], dict]:
    """The saved answer lines by query; a later line for the same query wins, unreadable lines are skipped."""
    if not path.exists():
        return {}
    saved = {}
    for text in path.read_text(encoding="utf-8").splitlines():
        try:
            line = json.loads(text)
            saved[tuple(line["query"])] = line
        except (ValueError, KeyError, TypeError):
            continue
    return saved


def _key(record) -> tuple[str, str]:
    return record.dataset.label, record.id


def _ids(pair) -> list[str]:
    return [candidate.id for candidate in pair.candidates]


def _end_with_newline(path: Path):
    """After a power cut the last line may be half-written: start the next one on a new line."""
    if path.exists() and path.stat().st_size:
        with open(path, "rb") as file:
            file.seek(-1, os.SEEK_END)
            last = file.read(1)
        if last != b"\n":
            with open(path, "ab") as file:
                file.write(b"\n")
