# Candidate generation

Comparing every record of one dataset with every record of another is too expensive (MEHDIE
Kima × Yaqut alone is 228 million pairs), so candidate generation (blocking) first picks the
pairs worth comparing. The entity matching experiment only ever sees these candidates.

The candidate generator may only use the **title**, the **phonetic title** (`title_ipa`) and
the **coordinates** of a record. The other attributes are left for entity matching.

This folder holds the experiment that chose the candidate generation method, and the chosen
pipeline that writes the candidates to `datasets/03_candidate_generation/`.

## The chosen pipeline (`pipeline.py`)

1. **Geo filter**: pairs more than 100 km apart are dropped. Pairs where a record has no
   coordinates are always kept.
2. **Score** = 0.5 × title similarity + 0.5 × phonetic similarity
   - title similarity: cosine of the LaBSE embeddings of the two titles
   - phonetic similarity: TF-IDF cosine on the letter 2- and 3-grams of `title_ipa`
3. **Top k**: every record keeps its 5 best-scoring records on the other side; a pair is a
   candidate if either side keeps it.

Result on the full test sets (MEHDIE as Kima–Yaqut, see `results/rerun/report.md`):

| Test set | Golden links | PC (recall) | Candidate pairs |
|---|---|---|---|
| MEHDIE | 95 | 0.842 | 130,957 |
| Pleiades-TM | 65 | 0.862 | 20,283 |
| zh-ru | 3,263 | 0.804 | 98,218 |

    python -m candidate_generation.export_candidates   # writes datasets/03_candidate_generation/
    python -m candidate_generation.pipeline            # PC / PQ / RR / |C| per test set

## The experiment

The blocking methods in `methods/` each decide which names are worth comparing. The
`CandidateGenerator` (`candidate_generator.py`) runs one of them on the records of two datasets,
turns name pairs into record pairs and applies the geo filter.

| Method | File | Pairs two names when |
|---|---|---|
| `Q_grams` | `q_grams.py` | they share enough letter q-grams |
| `PassJoin` | `pass_join.py` | they are at most `tau` letter edits apart |
| `MinHash_LSH` | `minhash_lsh.py` | their sets of letter n-grams overlap enough (Jaccard) |
| `TFIDF_kNN` | `tfidf_knn.py` | one is among the other's `k` most similar names (TF-IDF on letter n-grams) |
| `LM_kNN_search` | `lm_knn_search.py` | one is among the other's `k` most similar names (LaBSE), across scripts |

The first four are letter-based and compare `title_ipa`, so names in different scripts become
comparable; `LM_kNN_search` compares the titles as written. The shared interfaces are in
`methods/base.py`.

The experiment has four steps, run by `experiments/run_all.py`:

| Step | Script | What it decides |
|---|---|---|
| 1 | `experiments/geo_threshold.py` | the geo filter distance (100 km keeps every golden link in all test sets) |
| 2 | `run_candidate_generation.py` | every parameter of the four letter-based methods on `title_ipa` |
| 3 | `experiments/combination.py` | which method gives the title score |
| 4 | `experiments/combination.py` | the title weight, k and the phonetic method of the combined score |

    python -m candidate_generation.experiments.run_all    # all steps, several jobs at a time; logs in results/rerun/logs/
    python -m candidate_generation.experiments.report > candidate_generation/results/rerun/report.md

`experiments/prepare.py` caches the LaBSE embeddings and geo masks that steps 3 and 4 share.
`run_candidate_generation.py` also runs any method and parameters on its own (see its `--help`).

## Results

- `results/rerun/report.md`: every table of the four steps.
- `results/sweep_parameters.csv` (step 2) and `results/sweep_combination.csv` (steps 3 and 4):
  one row per run.
- `results/rerun/step1`–`step4/`: the raw output of each job.
