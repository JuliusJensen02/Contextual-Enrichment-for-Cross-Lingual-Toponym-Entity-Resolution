from rapidfuzz.distance import Levenshtein

from candidate_generation.methods.method import Method


class PassJoin(Method):
    """Keeps targets that may be within `tau` edits of the source (insert, delete or substitute a
    letter). The target is cut into tau + 1 pieces; tau edits can break at most tau of them, so
    a close enough source contains at least one piece unchanged, near the same position. Never
    misses a pair within tau edits, but may keep some that are not.
    Score: the edit distance scaled to 0-1 (1 = identical)."""

    def __init__(self, tau=1):
        self.tau = tau

    def candidates(self, source: str, targets: list[tuple[str, str]]) -> list[tuple[str, float]]:
        return [(target_id, Levenshtein.normalized_similarity(source, target)) for target_id, target in targets
                if self.may_be_close(source, target)]

    def may_be_close(self, source: str, target: str) -> bool:
        parts = self.tau + 1
        if abs(len(source) - len(target)) > self.tau:
            return False
        if len(source) < parts or len(target) < parts:  # too short to cut into pieces: keep
            return True
        for start, length in self.pieces(len(target), parts):
            piece = target[start:start + length]
            for pos in range(max(0, start - self.tau), min(len(source) - length, start + self.tau) + 1):
                if source[pos:pos + length] == piece:
                    return True
        return False

    @staticmethod
    def pieces(length: int, parts: int) -> list[tuple[int, int]]:
        """Cut a string of `length` into `parts` near-equal pieces: [(start, piece length), ...]."""
        base, extra = divmod(length, parts)
        lengths = [base + (i >= parts - extra) for i in range(parts)]  # the last `extra` get one more
        return [(sum(lengths[:i]), lengths[i]) for i in range(parts)]
