"""The candidate generation pipeline chosen by the experiments (experiments/same_method.py for the
method, experiments/geo_fixed.py for the distance threshold).

It uses only the title, the phonetic title (title_ipa) and the coordinates of a record:

  1. Geo filter       pairs more than `max_km` (50) apart are dropped. Pairs where a record has
                      no coordinates are always kept.
  2. Two scores, side by side, with the same method (MinHash_LSH's score: the Jaccard overlap
     of the padded letter 2-grams):
       a. phonetic score  on title_ipa
       b. string score    on the title in Latin letters (phonetic_forms(title)[3])
  3. Merge and top k  every record puts its two score lists into one, sorts it and keeps the
                      k best entries. Duplicates are kept: a record that is near the top of both
                      lists takes two of the k places. Both sides pick; a pair is a candidate if
                      either side keeps it (union).

  test_set = TestSetLoader().load(TestSetName.MEHDIE)
  CandidatePipeline(test_set.datasets).all_pairs()      # {(source, target): {(id_a, id_b), ...}}

  python export_candidates.py               # writes datasets/03_candidate_generation/

  python pipeline.py                        # all test sets, full data: PC / PQ / RR / |C|
  python pipeline.py --testset zh-ru --k 3 10

Needs the repo root on sys.path (for data_loader and candidate_generation.data.phonetics).
"""
import argparse
import sys
import time
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix

sys.path.append(str(Path(__file__).resolve().parents[1]))  # the repo root, for data_loader

from candidate_generation.data.phonetics import phonetic_forms  # noqa: E402
from data_loader import Dataset, DatasetName, TestSetLoader, TestSetName  # noqa: E402

CHUNK = 1000  # source records scored at a time (keeps memory at CHUNK x target records)


class CandidatePipeline:
    def __init__(self, datasets: list[Dataset], k=5, max_km=50, n=2):
        """k:      entries kept per record from its merged score list (default 5).
        max_km: geo filter in km (default 50, common to all test sets).
        n:      length of the letter pieces the Jaccard overlap counts (default 2)."""
        self.datasets = {dataset.name: dataset for dataset in datasets}
        self.k, self.max_km, self.n = k, max_km, n

    def all_pairs(self) -> dict:
        """{(source, target): candidate pairs} for every pair of the datasets."""
        return {(s, t): self.generate(s, t) for s, t in combinations(self.datasets, 2)}

    def generate(self, source: DatasetName = None, target: DatasetName = None) -> set:
        """Candidate pairs (source_id, target_id) between two of the datasets (both default to
        the only two there are)."""
        return set(self.scored(source, target))

    def scored(self, source: DatasetName = None, target: DatasetName = None) -> dict:
        """The candidate pairs with their best score: {(source_id, target_id): score}."""
        if source is None and target is None:
            source, target = self.datasets
        A, B = self.datasets[source], self.datasets[target]
        ids_a, ids_b = A.ids, B.ids
        k_rows, k_cols = min(self.k, len(ids_b)), min(self.k, len(ids_a))

        scores = (_Jaccard(_ipa(A), _ipa(B), self.n),          # a. phonetic score
                  _Jaccard(_latin(A), _latin(B), self.n))      # b. string score
        points_a, points_b = _points(A), _points(B)

        pairs = {}

        def keep(i, j, score):
            if score > 0:
                key = (ids_a[i], ids_b[j])
                pairs[key] = max(pairs.get(key, 0.0), float(score))

        # per target record and score: its k best source records so far
        col_rows = [np.zeros((0, len(ids_b)), np.int64) for _ in scores]
        col_scores = [np.full((0, len(ids_b)), -np.inf, np.float32) for _ in scores]
        for c in range(0, len(ids_a), CHUNK):
            stop = min(len(ids_a), c + CHUNK)
            far = _distances(points_a[c:stop], points_b) > self.max_km  # nan: kept
            row_parts, row_values = [], []
            for s, scorer in enumerate(scores):
                score = scorer.chunk(c, stop)
                score[far] = -np.inf
                # each source record's k best target records by this score
                top = np.argpartition(-score, k_rows - 1, axis=1)[:, :k_rows]
                row_parts.append(top)
                row_values.append(np.take_along_axis(score, top, 1))
                # each target record's k best source records by this score: merge this chunk in
                k_chunk = min(k_cols, stop - c)
                part = np.argpartition(-score, k_chunk - 1, axis=0)[:k_chunk]
                rows = np.vstack([col_rows[s], part + c])
                values = np.vstack([col_scores[s], np.take_along_axis(score, part, 0)])
                best = np.argpartition(-values, min(k_cols, len(values)) - 1, axis=0)[:k_cols]
                col_rows[s], col_scores[s] = np.take_along_axis(rows, best, 0), np.take_along_axis(values, best, 0)
            # merge the two lists of each source record and keep its k best entries
            cols, values = _merged(np.hstack(row_parts), np.hstack(row_values), k_rows, axis=1)
            for i in range(len(cols)):
                for j, v in zip(cols[i], values[i]):
                    keep(c + i, j, v)
        # the same for every target record
        rows, values = _merged(np.vstack(col_rows), np.vstack(col_scores), k_cols, axis=0)
        for j in range(rows.shape[1]):
            for i, v in zip(rows[:, j], values[:, j]):
                keep(i, j, v)
        return pairs


def _merged(partners, values, k, axis):
    """The k best entries of the lists put together along `axis`, duplicates kept."""
    order = np.argsort(-values, axis=axis, kind="stable").take(range(k), axis)
    return np.take_along_axis(partners, order, axis), np.take_along_axis(values, order, axis)


# ============================================================================ the two inputs
def _ipa(dataset: Dataset) -> list[str]:
    """The phonetic title of every record (its first IPA encoding), lowercased."""
    return [(record.phonetic or [""])[0].lower() for record in dataset]


def _latin(dataset: Dataset) -> list[str]:
    """The title of every record in Latin letters: AnyAscii, lowercased, only a-z kept."""
    return [phonetic_forms(record.title.strip())[3] if record.title.strip() else "" for record in dataset]


class _Jaccard:
    """Jaccard overlap of the letter n-grams of " name " (padded with a space on both sides),
    the score MinHash_LSH estimates. An empty name scores 0 against everything."""

    def __init__(self, a: list[str], b: list[str], n: int):
        vocabulary = {}

        def matrix(names):
            indptr, indices = [0], []
            for name in names:
                padded = f" {name} "
                grams = {padded[i:i + n] for i in range(max(1, len(padded) - n + 1))} if name else set()
                indices.extend(vocabulary.setdefault(gram, len(vocabulary)) for gram in grams)
                indptr.append(len(indices))
            return indptr, indices

        (ptr_a, idx_a), (ptr_b, idx_b) = matrix(a), matrix(b)
        width = max(1, len(vocabulary))
        self.a = csr_matrix((np.ones(len(idx_a), np.float32), idx_a, ptr_a), shape=(len(a), width))
        self.b_t = csr_matrix((np.ones(len(idx_b), np.float32), idx_b, ptr_b), shape=(len(b), width)).T.tocsr()
        self.size_a, self.size_b = np.diff(ptr_a).astype(np.float32), np.diff(ptr_b).astype(np.float32)

    def chunk(self, start, stop) -> np.ndarray:
        shared = (self.a[start:stop] @ self.b_t).toarray().astype(np.float32)
        union = self.size_a[start:stop, None] + self.size_b[None, :] - shared
        return np.divide(shared, union, out=np.zeros_like(shared), where=union > 0)


# ============================================================================ geo filter
def _points(dataset: Dataset) -> np.ndarray:
    """[records, max points per record, 2] in radians, nan where a record has fewer points."""
    coords = [record.coordinates for record in dataset]
    out = np.full((len(coords), max(1, max(map(len, coords))), 2), np.nan)
    for r, points in enumerate(coords):
        if points:
            out[r, :len(points)] = points
    return np.radians(out)


def _distances(points_a, points_b) -> np.ndarray:
    """Great-circle (haversine) km between every record of a and of b: the closest two points
    if a record has several, nan if either record has no coordinates."""
    best = np.full((points_a.shape[0], points_b.shape[0]), np.nan, dtype=np.float32)
    for i in range(points_a.shape[1]):
        for j in range(points_b.shape[1]):
            p, q = points_a[:, None, i], points_b[None, :, j]
            if np.isnan(p[..., 0]).all() or np.isnan(q[..., 0]).all():
                continue
            h = (np.sin((q[..., 0] - p[..., 0]) / 2) ** 2
                 + np.cos(p[..., 0]) * np.cos(q[..., 0]) * np.sin((q[..., 1] - p[..., 1]) / 2) ** 2)
            best = np.fmin(best, 2 * 6371.0 * np.arcsin(np.sqrt(np.clip(h, 0, 1))))
    return best


# ============================================================================ running it
TESTSETS = {"pleiades-tm": TestSetName.PLEIADES_TRISMEGISTOS, "mehdie": TestSetName.MEHDIE,
            "zh-ru": TestSetName.WIKIDATA_ZH_RU}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--testset", choices=[*TESTSETS, "all"], default="all")
    ap.add_argument("--k", nargs="+", type=int, default=[5], help="entries kept per record")
    ap.add_argument("--max-km", type=float, default=50, help="geo filter in km")
    args = ap.parse_args()

    print(f"{'test set':12s} {'k':>3s} {'truth':>5s} {'PC':>6s} {'PQ':>8s} {'RR':>8s} {'|C|':>10s} {'sec':>6s}")
    for name in (TESTSETS if args.testset == "all" else [args.testset]):
        test_set = TestSetLoader().load(TESTSETS[name])
        sizes = {d.name: len(d) for d in test_set.datasets}
        for k in args.k:
            t0 = time.time()
            results = CandidatePipeline(test_set.datasets, k, args.max_km).all_pairs()
            truth = sum(len(test_set.links_between(s, t)) for s, t in results)
            found = sum(len(c & test_set.links_between(s, t)) for (s, t), c in results.items())
            n = sum(map(len, results.values()))
            possible = sum(sizes[s] * sizes[t] for s, t in results)
            print(f"{name:12s} {k:3d} {truth:5d} {found / truth:6.3f} {found / n:8.5f} "
                  f"{1 - n / possible:8.5f} {n:10,d} {time.time() - t0:6.0f}", flush=True)


if __name__ == "__main__":
    main()
