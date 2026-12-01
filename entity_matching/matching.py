"""One predict function per matching method: the predicted (query id, candidate id) matches for the Pairs of a
split, using the model trained by entity_matching/train.py for the same test set, combination and seed."""
import json

from entity_matching.config import DITTO_LM, DITTO_MAX_LEN, LLM_PROVIDER, model_dir


def predict_bi_encoder(pairs, test_set, combination, seed) -> set[tuple[str, str]]:
    from entity_matching.methods.bi_encoder.bi_encoder import load_classifier, pair_features

    folder = model_dir("bi_encoder", test_set, combination, seed)
    X, _ = pair_features(pairs)
    return _matches(pairs, load_classifier(folder / "model.json").predict_proba(X)[:, 1], _threshold(folder))


def predict_deeper(pairs, test_set, combination, seed) -> set[tuple[str, str]]:
    from entity_matching.methods.deeper.deeper import load_classifier, pair_features

    folder = model_dir("deeper", test_set, combination, seed)
    X, _ = pair_features(pairs)
    return _matches(pairs, load_classifier(folder / "model.joblib").predict_proba(X)[:, 1], _threshold(folder))


def predict_ditto(pairs, test_set, combination, seed) -> set[tuple[str, str]]:
    from entity_matching.methods.ditto.ditto import load_model, match_probabilities

    model = load_model(model_dir("ditto", test_set, combination, seed) / "model.pt", lm=DITTO_LM)
    # TODO: use a threshold tuned on the validation split instead of 0.5
    return _matches(pairs, match_probabilities(model, pairs, lm=DITTO_LM, max_len=DITTO_MAX_LEN), 0.5)


def predict_llm(pairs, test_set, combination, seed) -> set[tuple[str, str]]:
    """The LLM picks at most one candidate per query record. It needs no training."""
    from entity_matching.methods.llm.llm import call_llm, create_prompt, selected_candidate

    # TODO: parallel calls, retries, and saving answers as they arrive so a crash does not lose the run
    predicted = set()
    for pair in pairs:
        number = selected_candidate(call_llm(create_prompt(pair.query, pair.candidates), LLM_PROVIDER))
        if 0 < number <= len(pair.candidates):
            predicted.add((pair.query.id, pair.candidates[number - 1].id))
    return predicted


PREDICTORS = {
    "bi_encoder": predict_bi_encoder,
    "deeper": predict_deeper,
    "ditto": predict_ditto,
    "llm": predict_llm,
}


def _threshold(folder) -> float:
    return json.loads((folder / "threshold.json").read_text())["threshold"]


def _matches(pairs, probabilities, threshold: float) -> set[tuple[str, str]]:
    """The query-candidates whose match probability (in Pair order) is at least the threshold."""
    probabilities = iter(probabilities)
    return {(pair.query.id, candidate.id)
            for pair in pairs for candidate in pair.candidates if next(probabilities) >= threshold}
