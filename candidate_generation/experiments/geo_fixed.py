"""Step 1 with fixed thresholds: the whole pipeline (pipeline.py: MinHash_LSH score on title_ipa and
on the title in Latin letters, merged lists, top k) behind each of a set of distance thresholds.

The distances between every pair of records are computed once and cached; the two scores are
computed once per chunk of source records and every threshold is applied to them. Pairs where a
record has no coordinates are never ruled out, as in the pipeline.

  python experiments/geo_fixed.py --testset pleiades-tm --out x.csv
"""
import argparse
import csv
import time
from pathlib import Path

import numpy as np

from common import CACHE, CHUNK, load  # first: sets up sys.path
from pipeline import _distances, _ipa, _Jaccard, _latin, _merged, _points

THRESHOLDS = [1, 5, 10, 25, 50, 75, 100, 150, 200, 500, None]  # km; None = no geo filter
COLUMNS = ["testset", "max_km", "k", "truth", "links_within", "found", "PC", "candidates", "possible", "RR",
           "seconds"]


def distances(testset, A, B) -> np.ndarray:
    """[source records, target records] km between the two places (nan: a record has no coordinates)."""
    path = CACHE / f"{testset}_{A.name.name}-{B.name.name}_km.npy"
    if not path.is_file():
        points_a, points_b = _points(A), _points(B)
        out = np.lib.format.open_memmap(path, mode="w+", dtype=np.float32, shape=(len(A), len(B)))
        for c in range(0, len(A), CHUNK):
            out[c:c + CHUNK] = _distances(points_a[c:c + CHUNK], points_b)
        out.flush()
    return np.load(path, mmap_mode="r")


def candidates(scores, km, k, thresholds):
    """{threshold: set of (row, col)} for the pipeline at every threshold, scores computed once."""
    n, m = scores[0].a.shape[0], scores[0].b_t.shape[1]
    k_rows, k_cols = min(k, m), min(k, n)
    pairs = {t: set() for t in thresholds}
    col_rows = {t: [np.zeros((0, m), np.int64) for _ in scores] for t in thresholds}
    col_scores = {t: [np.full((0, m), -np.inf, np.float32) for _ in scores] for t in thresholds}
    for c in range(0, n, CHUNK):
        stop = min(n, c + CHUNK)
        raw = [scorer.chunk(c, stop) for scorer in scores]
        dist = np.asarray(km[c:stop])
        for t in thresholds:
            far = dist > t if t is not None else np.zeros(dist.shape, bool)  # nan > t is False: kept
            row_parts, row_values = [], []
            for s, values in enumerate(raw):
                score = values.copy()
                score[far] = -np.inf
                top = np.argpartition(-score, k_rows - 1, axis=1)[:, :k_rows]
                row_parts.append(top)
                row_values.append(np.take_along_axis(score, top, 1))
                k_chunk = min(k_cols, stop - c)
                part = np.argpartition(-score, k_chunk - 1, axis=0)[:k_chunk]
                rows = np.vstack([col_rows[t][s], part + c])
                vals = np.vstack([col_scores[t][s], np.take_along_axis(score, part, 0)])
                best = np.argpartition(-vals, min(k_cols, len(vals)) - 1, axis=0)[:k_cols]
                col_rows[t][s], col_scores[t][s] = np.take_along_axis(rows, best, 0), np.take_along_axis(vals, best, 0)
            cols, values = _merged(np.hstack(row_parts), np.hstack(row_values), k_rows, axis=1)
            i, j = np.nonzero(values > 0)
            pairs[t].update(zip((i + c).tolist(), cols[i, j].tolist()))
    for t in thresholds:
        rows, values = _merged(np.vstack(col_rows[t]), np.vstack(col_scores[t]), k_cols, axis=0)
        i, j = np.nonzero(values > 0)
        pairs[t].update(zip(rows[i, j].tolist(), j.tolist()))
    return pairs


def run(testset, k=5) -> list[dict]:
    start = time.time()
    test_set = load(testset)
    found, kept, within = (dict.fromkeys(THRESHOLDS, 0) for _ in range(3))
    truth = possible = 0
    for source, target in test_set.pairs:
        A, B = test_set.dataset(source), test_set.dataset(target)
        possible += len(A) * len(B)
        row_a, row_b = ({rid: i for i, rid in enumerate(d.ids)} for d in (A, B))
        links = [(row_a[a], row_b[b]) for a, b in test_set.links_between(source, target)]
        truth += len(links)
        km = distances(testset, A, B)
        scores = (_Jaccard(_ipa(A), _ipa(B), 2), _Jaccard(_latin(A), _latin(B), 2))
        for t, pairs in candidates(scores, km, k, THRESHOLDS).items():
            kept[t] += len(pairs)
            found[t] += sum(link in pairs for link in links)
            within[t] += sum(t is None or not km[i, j] > t for i, j in links)
        print(f"{A.label}-{B.label} done after {time.time() - start:.0f} s", flush=True)
    seconds = round(time.time() - start, 1)
    return [{"testset": testset, "max_km": "none" if t is None else t, "k": k, "truth": truth,
             "links_within": within[t], "found": found[t], "PC": round(found[t] / truth, 4),
             "candidates": kept[t], "possible": possible, "RR": round(1 - kept[t] / possible, 6),
             "seconds": seconds} for t in THRESHOLDS]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--testset", required=True)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    rows = run(args.testset, args.k)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(f"max_km={row['max_km']!s:>5}  links within {row['links_within']}/{row['truth']}  "
              f"PC {row['PC']:.3f}  RR {row['RR']:.5f}  |C| {row['candidates']:,}")


if __name__ == "__main__":
    main()
