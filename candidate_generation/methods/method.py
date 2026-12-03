from abc import ABC, abstractmethod


class Method(ABC):
    """A blocking method: decides which targets are worth comparing with one source.

    source is the source string; targets are (target id, target string). Returns the targets it
    keeps as (target id, score): the higher the score, the more alike the two strings. Scores are
    only comparable between results of the same method. What the strings are (IPA, titles, ...)
    is decided by the filter that uses the method. Its settings (q, tau, k, ...) are given to the
    constructor."""

    @abstractmethod
    def candidates(self, source: str, targets: list[tuple[str, str]]) -> list[tuple[str, float]]:
        pass
