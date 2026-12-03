import math
from functools import lru_cache
from itertools import combinations

from candidate_generation.methods.method import Method


class QGrams(Method):
    """Extended Q-Grams Blocking. A name's q-grams are its q-letter pieces ("antakya" -> ant,
    nta, tak, aky, kya). Its keys are every in-order combination of at least a share `t` of
    them. A target is kept if it shares a key with the source. max_keys caps the keys per name.
    Score: the share of q-grams the two names have in common (shared / q-grams of the longer name)."""

    def __init__(self, q=3, t=0.6, max_keys=500):
        self.q = q
        self.t = t
        self.max_keys = max_keys
        self.keys = lru_cache(maxsize=None)(self.keys)  # a name's keys are computed once

    def candidates(self, source: str, targets: list[tuple[str, str]]) -> list[tuple[str, float]]:
        source_keys = self.keys(source)
        return [(target_id, self.score(source, target)) for target_id, target in targets
                if source_keys & self.keys(target)]

    def score(self, source: str, target: str) -> float:
        source_grams, target_grams = set(self.grams(source)), set(self.grams(target))
        return len(source_grams & target_grams) / max(len(source_grams), len(target_grams))

    def grams(self, name: str) -> list[str]:
        name = name.replace(" ", "_")
        return [name[i:i + self.q] for i in range(len(name) - self.q + 1)] or [name]

    def keys(self, name: str) -> frozenset[str]:
        grams = self.grams(name)
        # at least `least` q-grams per key; raised until a name gives at most max_keys keys
        total = len(grams)
        least = max(1, math.floor(total * self.t))
        while least < total and sum(math.comb(total, j) for j in range(least, total + 1)) > self.max_keys:
            least += 1
        return frozenset("".join(c) for j in range(least, total + 1) for c in combinations(grams, j))
