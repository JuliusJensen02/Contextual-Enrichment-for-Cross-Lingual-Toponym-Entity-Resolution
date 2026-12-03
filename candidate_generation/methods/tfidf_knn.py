from sklearn.feature_extraction.text import TfidfVectorizer

from candidate_generation.methods.method import Method
from candidate_generation.methods.nearest import k_nearest


class TfidfKNN(Method):
    """Each name is a TF-IDF vector of its letter n-grams (rare pieces weigh more than common ones
    like "al"). Keeps the source's k most similar targets. Targets that share no n-gram with the
    source are never kept."""

    def __init__(self, k=3, ngram_range=(2, 3)):
        self.k = k
        self.ngram_range = ngram_range

    def candidates(self, source: str, targets: list[tuple[str, str]]) -> list[tuple[str, float]]:
        if not targets:
            return []
        target_ids = [target_id for target_id, _ in targets]
        target_names = [name for _, name in targets]
        vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=self.ngram_range)
        vectorizer.fit([source] + target_names)
        source_vector = vectorizer.transform([source]).T
        target_vectors = vectorizer.transform(target_names)
        # similarity 0 = no shared n-gram: such "neighbours" are arbitrary, so drop them
        return k_nearest(source_vector, target_vectors, target_ids, self.k, min_similarity=0.001)
