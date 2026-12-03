from functools import lru_cache

import numpy as np
from datasketch import MinHash, MinHashLSH as LSHIndex

from candidate_generation.methods.method import Method


class MinHashLSH(Method):
    """Keeps targets whose sets of letter n-grams overlap the source's roughly `threshold` or
    more (Jaccard similarity), estimated with MinHash signatures and locality-sensitive hashing:
    the signature is cut into bands, and a target is kept if any band is equal to the source's.
    Score: the Jaccard similarity the signatures estimate (the share of equal values)."""

    def __init__(self, n=3, num_perm=128, threshold=0.3):
        self.n = n
        self.num_perm = num_perm
        self.threshold = threshold
        index = LSHIndex(threshold=threshold, num_perm=num_perm)  # picks the bands for the threshold
        self.bands, self.rows = index.b, index.r
        self.signature = lru_cache(maxsize=None)(self.signature)  # a name's signature is computed once

    def candidates(self, source: str, targets: list[tuple[str, str]]) -> list[tuple[str, float]]:
        source_signature = self.signature(source)
        kept = []
        for target_id, target in targets:
            equal = self.signature(target) == source_signature
            bands = equal[:self.bands * self.rows].reshape(self.bands, self.rows)
            if bands.all(axis=1).any():  # any band equal
                kept.append((target_id, float(equal.mean())))
        return kept

    def signature(self, name: str) -> np.ndarray:
        """The MinHash signature of the name: num_perm values."""
        padded = f" {name} "  # so the first and last letters get their own n-grams
        signature = MinHash(num_perm=self.num_perm)
        for i in range(max(1, len(padded) - self.n + 1)):
            signature.update(padded[i:i + self.n].encode("utf8"))
        return signature.hashvalues
