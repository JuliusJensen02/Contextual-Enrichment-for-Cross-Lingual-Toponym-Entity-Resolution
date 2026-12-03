import numpy as np

from entity_matching.metrics import calculate_metrics, tune_threshold


def test_calculate_metrics_counts_missed_and_extra_matches():
    metrics = calculate_metrics({("k1", "y1"), ("k2", "y3")}, {("k1", "y1"), ("k2", "y2")})

    assert (metrics["true_positives"], metrics["false_positives"], metrics["false_negatives"]) == (1, 1, 1)
    assert metrics["precision"] == metrics["recall"] == metrics["f1"] == 0.5


def test_calculate_metrics_handles_empty_predictions():
    metrics = calculate_metrics(set(), {("k1", "y1")})

    assert metrics["precision"] == metrics["recall"] == metrics["f1"] == 0.0


def test_tune_threshold_picks_the_threshold_with_the_best_f_beta():
    labels = np.array([1, 0, 1, 0])
    probabilities = np.array([0.9, 0.7, 0.6, 0.1])

    # 0.6 catches both matches with one false positive: F1 = 0.8, the best of the four thresholds
    assert tune_threshold(labels, probabilities, beta=1.0) == (0.6, 0.8)

    # a high beta weighs recall more, but 0.1 only adds a false positive
    assert tune_threshold(labels, probabilities, beta=5.0)[0] == 0.6
