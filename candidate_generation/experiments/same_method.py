"""One method for both scores: the phonetic score (on title_ipa) and the string score (on the title).

For every record the two score lists are put into one list, sorted, and the k best entries are
kept. Duplicates are kept: if a partner is in the top of both lists it fills two of the k places,
so every record gets exactly k entries (fewer only where scores are 0 or ruled out by the geo
filter). Both sides pick and a pair is a candidate if either side keeps it, as in the pipeline.

  method          phonetic score on title_ipa         string score on the title
  TFIDF_kNN       TF-IDF cosine, pieces 2-3            the same on the title in Latin letters
  MinHash_LSH     Jaccard overlap, piece length 2      the same on the title in Latin letters
  Q_grams         shared q-grams, q = 2                the same on the title in Latin letters
  PassJoin        edit similarity (0-1)                the same on the title in Latin letters
  LM_kNN_search   LaBSE cosine of the IPA              LaBSE cosine of the title as written

The title in Latin letters is the project's transliteration: phonetic_forms(title)[3] from
candidate_generation/data/phonetics.py (AnyAscii, lowercased, only the letters a-z kept). The piece lengths are the ones that were best on title_ipa in step 2.

  python experiments/same_method.py --testset pleiades-tm --method tfidf --out x.csv

Needs prepare.py to have run for the test set (geo filter and LaBSE embeddings of the titles).
"""
import argparse
import csv
import time
from pathlib import Path

import numpy as np

from common import CACHE, MAX_KM, embedding_path, far_mask, load  # first: sets up sys.path
from combination import ipa_strings, top_pairs
from candidate_generation.data.phonetics import phonetic_forms
from scores import Embedding, letter_scorer

KS = [1, 3, 5, 10]
METHODS = {"tfidf": ("TFIDF_kNN", "tfidf:2-3"), "jaccard": ("MinHash_LSH", "jaccard:2"),
           "qgram": ("Q_grams", "qgram:2"), "edit": ("PassJoin", "edit"), "labse": ("LM_kNN_search", None)}
COLUMNS = ["testset", "method", "k", "truth", "found", "PC", "candidates", "possible", "RR", "seconds"]


def latin_titles(dataset) -> list[str]:
    """The title of every record in Latin letters (the transliteration of phonetic_forms)."""
    return [phonetic_forms(record.title.strip())[3] for record in dataset]


def ipa_embedding(testset, dataset) -> np.ndarray:
    """LaBSE embeddings of the phonetic titles (cached next to the title embeddings)."""
    path = CACHE / f"{testset}_{dataset.name.name}_labse_ipa.npy"
    if not path.is_file():
        from methods import LMKNNSearch

        np.save(path, LMKNNSearch()._embed(ipa_strings(dataset)))
    return np.load(path)


def scorers(testset, A, B, method):
    """(phonetic score, string score) for the method."""
    if method == "labse":
        return (Embedding(ipa_embedding(testset, A), ipa_embedding(testset, B)),
                Embedding(np.load(embedding_path(testset, A)), np.load(embedding_path(testset, B))))
    spec = METHODS[method][1]
    return letter_scorer(spec, ipa_strings(A), ipa_strings(B)), letter_scorer(spec, latin_titles(A), latin_titles(B))


def merged(top_a, top_b, k, axis):
    """The k best entries of the two sorted top lists put together, duplicates kept.
    top_*: (partners, scores) with the partners along `axis`."""
    partners = np.concatenate([top_a[0].take(range(k), axis), top_b[0].take(range(k), axis)], axis)
    scores = np.concatenate([top_a[1].take(range(k), axis), top_b[1].take(range(k), axis)], axis)
    order = np.argsort(-scores, axis=axis, kind="stable").take(range(k), axis)
    return np.take_along_axis(partners, order, axis), np.take_along_axis(scores, order, axis)


def run(testset, method, max_km=MAX_KM) -> list[dict]:
    start = time.time()
    test_set = load(testset)
    kmax = max(KS)
    found, candidates, truth, possible = dict.fromkeys(KS, 0), dict.fromkeys(KS, 0), 0, 0
    for source, target in test_set.pairs:
        A, B = test_set.dataset(source), test_set.dataset(target)
        n, m = len(A), len(B)
        possible += n * m
        row_a, row_b = ({rid: i for i, rid in enumerate(d.ids)} for d in (A, B))
        links = np.array([row_a[a] * m + row_b[b] for a, b in test_set.links_between(source, target)], np.int64)
        truth += len(links)
        phonetic, string = scorers(testset, A, B, method)
        far = far_mask(testset, source, target, max_km)
        # each score on its own: every record's kmax best partners on the other side (title weight 0 = only
        # the second scorer is used, so these are the phonetic and the string top lists)
        p = top_pairs(None, phonetic, far, [0], kmax)[0]
        s = top_pairs(None, string, far, [0], kmax)[0]
        for k in KS:
            rk = min(k, m), min(k, n)
            row_cols, row_scores = merged((p[0], p[1]), (s[0], s[1]), rk[0], 1)
            col_rows, col_scores = merged((p[2], p[3]), (s[2], s[3]), rk[1], 0)
            by_row = (np.arange(n)[:, None] * m + row_cols)[row_scores > 0]
            by_col = (col_rows * m + np.arange(m)[None, :])[col_scores > 0]
            codes = np.unique(np.concatenate([by_row, by_col]))
            candidates[k] += len(codes)
            found[k] += int(np.isin(links, codes).sum())
        print(f"{A.label}-{B.label} done after {time.time() - start:.0f} s", flush=True)
    seconds = round(time.time() - start, 1)
    return [{"testset": testset, "method": METHODS[method][0], "k": k, "truth": truth, "found": found[k],
             "PC": round(found[k] / truth, 4), "candidates": candidates[k], "possible": possible,
             "RR": round(1 - candidates[k] / possible, 6), "seconds": seconds} for k in KS]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--testset", required=True)
    ap.add_argument("--method", required=True, choices=list(METHODS))
    ap.add_argument("--max-km", type=float, default=MAX_KM)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    rows = run(args.testset, args.method, args.max_km)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    for row in rows:
        print(f"{row['method']:14s} k={row['k']:<3d} PC {row['PC']:.3f}  RR {row['RR']:.5f}  |C| {row['candidates']:,}")


if __name__ == "__main__":
    main()
