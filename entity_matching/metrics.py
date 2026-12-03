"""Evaluation of predicted matches, and the F-beta threshold selection used by the trained methods."""
import numpy as np


def f_beta(precision: float, recall: float, beta: float) -> float:
    b2 = beta ** 2
    return (1 + b2) * precision * recall / (b2 * precision + recall) if precision + recall else 0.0


def calculate_metrics(predicted: set, true: set) -> dict:
    """Precision, recall and F1 of predicted (query id, candidate id) matches against the true ones."""
    true_positives = len(predicted & true)
    precision = true_positives / len(predicted) if predicted else 0.0
    recall = true_positives / len(true) if true else 0.0
    return {
        "true_positives": true_positives,
        "false_positives": len(predicted - true),
        "false_negatives": len(true - predicted),
        "precision": precision,
        "recall": recall,
        "f1": f_beta(precision, recall, 1.0),
    }


def tune_threshold(labels: np.ndarray, probabilities: np.ndarray, beta: float) -> tuple[float, float]:
    """The match-probability threshold with the best F-beta on the given (validation) labels, and that F-beta.
    On ties the lowest threshold wins, favouring recall."""
    best_threshold, best_f = 0.5, -1.0
    for threshold in np.unique(probabilities):
        predicted = probabilities >= threshold
        true_positives = int((predicted & (labels == 1)).sum())
        precision = true_positives / predicted.sum()
        recall = true_positives / (labels == 1).sum() if (labels == 1).any() else 0.0
        f = f_beta(precision, recall, beta)
        if f > best_f:
            best_threshold, best_f = float(threshold), f
    return best_threshold, best_f
