"""One predict function per matching method: the predicted (query id, candidate id) matches for the Pairs of a
split, using the model trained by entity_matching/train.py for the same test set, combination and seed."""
import json
from functools import partial

from entity_matching.config import DITTO_LM, DITTO_MAX_LEN, LLM_METHODS, LLM_WORKERS, llm_answers_file, model_dir


def predict_bi_encoder(pairs, test_set, combination, seed) -> set[tuple[str, str]]:
    from entity_matching.methods.bi_encoder.bi_encoder import load_classifier, pair_features

    folder = model_dir("bi_encoder", test_set, combination, seed)
    X, _ = pair_features(pairs)
    return _matches(pairs, load_classifier(folder / "model.json").predict_proba(X)[:, 1], _threshold(folder))


def predict_deeper(pairs, test_set, combination, seed) -> set[tuple[str, str]]:
    from entity_matching.methods.deeper.deeper import load_classifier, pair_features

    folder = model_dir("deeper", test_set, combination, seed)
    X, _ = pair_features(pairs)
    return _matches(pairs, load_classifier(folder / "model.pt").predict_proba(X), _threshold(folder))


def predict_ditto(pairs, test_set, combination, seed) -> set[tuple[str, str]]:
    from entity_matching.methods.ditto.ditto import load_model, match_probabilities

    folder = model_dir("ditto", test_set, combination, seed)
    model = load_model(folder / "model.pt", lm=DITTO_LM)
    return _matches(pairs, match_probabilities(model, pairs, lm=DITTO_LM, max_len=DITTO_MAX_LEN), _threshold(folder))


def predict_llm(provider, pairs, test_set, combination, seed) -> set[tuple[str, str]]:
    """The LLM picks at most one candidate per query record. It needs no training, so the seed is not used. Every
    answer is saved as it arrives (methods/llm/answers.py), so a stopped run continues where it stopped. A call
    that keeps failing raises an LLMError."""
    from entity_matching.methods.llm.answers import answer_all

    answers = answer_all(pairs, provider, llm_answers_file(provider, test_set, combination), LLM_WORKERS[provider])
    return {(pair.query.id, match) for pair in pairs
            if (match := answers[(pair.query.dataset.label, pair.query.id)]) is not None}


PREDICTORS = {
    "bi_encoder": predict_bi_encoder,
    "deeper": predict_deeper,
    "ditto": predict_ditto,
    **{method: partial(predict_llm, provider) for method, provider in LLM_METHODS.items()},
}


def _threshold(folder) -> float:
    return json.loads((folder / "threshold.json").read_text())["threshold"]


def _matches(pairs, probabilities, threshold: float) -> set[tuple[str, str]]:
    """The query-candidates whose match probability (in Pair order) is at least the threshold."""
    probabilities = iter(probabilities)
    return {(pair.query.id, candidate.id)
            for pair in pairs for candidate in pair.candidates if next(probabilities) >= threshold}
