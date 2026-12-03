"""The interface every step of candidate generation implements.

A filter takes a candidate set and returns a candidate set: the candidates it keeps. The
settings of a method (max_km, k, ...) are given to its constructor, so every filter is used
the same way and filters can be put after each other:

    filters = [GeoFilter(max_km=50), ScoreFilter(method="jaccard", k=5)]
    for step in filters:
        candidates = step.apply(candidates)
"""
from abc import ABC, abstractmethod

from data_loader import CandidateSet


class Filter(ABC):
    @abstractmethod
    def apply(self, candidates: CandidateSet) -> CandidateSet:
        pass
