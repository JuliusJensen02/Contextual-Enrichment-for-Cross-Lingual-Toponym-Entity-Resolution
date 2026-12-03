import numpy as np


def k_nearest(source_vector, target_vectors, target_ids: list[str], k: int,
              min_similarity=None) -> list[tuple[str, float]]:
    """The k targets most similar to the source as (target id, cosine similarity; the vectors have
    length 1), most similar first. Targets less similar than min_similarity are dropped. Shared by
    TfidfKNN and LMKNNSearch."""
    similarities = target_vectors @ source_vector
    similarities = np.asarray(similarities.toarray() if hasattr(similarities, "toarray") else similarities).ravel()
    best = np.argsort(-similarities, kind="stable")[:k]
    return [(target_ids[i], float(similarities[i])) for i in best
            if min_similarity is None or similarities[i] >= min_similarity]
