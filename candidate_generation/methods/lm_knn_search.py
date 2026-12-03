import numpy as np

from candidate_generation.methods.method import Method
from candidate_generation.methods.nearest import k_nearest


class LMKNNSearch(Method):
    """Embeds every name with a multilingual language model (LaBSE) and keeps the source's k most
    similar targets. Compares meaning rather than letters, so it works across scripts.
    Score: the cosine similarity of the two embeddings."""

    # Shared by every LMKNNSearch in the process: the model is loaded once (it takes ~2 GB on the
    # GPU) and every name is embedded once.
    encoders = {}    # model -> the loaded model
    embeddings = {}  # (model, name) -> its embedding

    def __init__(self, k=3, model="sentence-transformers/LaBSE"):
        self.k = k
        self.model = model

    def candidates(self, source: str, targets: list[tuple[str, str]]) -> list[tuple[str, float]]:
        if not targets:
            return []
        self.embed([source] + [name for _, name in targets])
        target_ids = [target_id for target_id, _ in targets]
        target_vectors = np.array([self.embeddings[self.model, name] for _, name in targets])
        return k_nearest(self.embeddings[self.model, source], target_vectors, target_ids, self.k)

    def embed(self, names: list[str]):
        """Embeds the names that have no embedding yet, all at once."""
        new = list(dict.fromkeys(name for name in names if (self.model, name) not in self.embeddings))
        if not new:
            return
        if self.model not in self.encoders:
            from sentence_transformers import SentenceTransformer  # slow to import: only when used
            self.encoders[self.model] = SentenceTransformer(self.model)
        for name, vector in zip(new, self.encoders[self.model].encode(new, normalize_embeddings=True)):
            self.embeddings[self.model, name] = vector
