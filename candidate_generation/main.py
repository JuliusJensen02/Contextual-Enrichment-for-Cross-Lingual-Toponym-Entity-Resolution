"""Candidate generation. Run from the repo root:

  python -m candidate_generation.main --experiments-geo                            # every test set
  python -m candidate_generation.main --experiments-string --testset pleiades-tm   # one test set
  python -m candidate_generation.main --experiments-string --workers 4             # 4 processes
  python -m candidate_generation.main --experiments-string --mode title            # only the titles

--experiments-geo: the geo filter alone with every threshold in GEO_THRESHOLDS. Prints PC / PQ / RR
of every threshold and writes them to candidate_generation/results/geo_experiments.csv. Run this
first: it decides GEO_THRESHOLD, the threshold the string experiments start from.

--experiments-string: the geo filter with GEO_THRESHOLD, then the string filter with every method
in METHODS, every combination of a setting for the title and a setting for the phonetic title,
and every top k in TOP_K (results/string_experiments.csv). The combinations run in --workers
processes at the same time (default 8). With --mode title or --mode phonetic the string filter
compares only the titles or only the phonetic titles, with every setting of every method
(results/string_experiments_title.csv, results/string_experiments_phonetic.csv).

--export: the geo filter with GEO_THRESHOLD, then the string filter with the method, settings and
top k in EXPORT. Writes the candidates as JSON to datasets/03_candidate_generation/, where
TestSetLoader().load_candidates() reads them.
"""
import argparse
import csv
import json
from itertools import product
from multiprocessing import Pool
from pathlib import Path

from candidate_generation.geo_filter import GeoFilter
from candidate_generation.methods import LMKNNSearch, MinHashLSH, PassJoin, QGrams, TfidfKNN
from candidate_generation.string_filter import MODES, StringFilter
from data_loader import CandidateSet, TestSetLoader, TestSetName
from data_loader.candidates import candidates_path
from data_loader.loader import DATASETS_DIR

GEO_THRESHOLDS = [1, 5, 10, 25, 50, 75, 100, 150, 200, 500]  # km, tried by --experiments-geo
GEO_THRESHOLD = 100  # km, the threshold the string experiments and --export start from (see results/geo_experiments.csv)

# The settings tried for every method. The string filter gets one for the title and one for the
# phonetic title: every combination of two of them is tried.
METHODS = {
    QGrams: [{"q": 3, "t": t} for t in (0.4, 0.6)],
    PassJoin: [{"tau": tau} for tau in (1, 2)],
    MinHashLSH: [{"n": 2, "threshold": threshold} for threshold in (0.2, 0.3)],
    TfidfKNN: [{"k": k} for k in (3, 5)],
    LMKNNSearch: [{"k": k} for k in (3, 5)],
}
TOP_K = [1, 3, 5, 10]  # candidates every source keeps from the merged list

# What --export uses for every test set: (method, title settings, phonetic settings, top k).
# Chosen from results/string_experiments.csv: TfidfKNN where the languages look alike once written
# in Latin letters, LaBSE where they do not.
EXPORT = {
    "mehdie": (TfidfKNN, {"k": 5}, {"k": 5}, 10),
    "pleiades-tm": (TfidfKNN, {"k": 5}, {"k": 5}, 10),
    "zh-ru": (LMKNNSearch, {"k": 5}, {"k": 5}, 10),
}

TESTSETS = {
    "mehdie": TestSetName.MEHDIE,
    "pleiades-tm": TestSetName.PLEIADES_TRISMEGISTOS,
    "zh-ru": TestSetName.WIKIDATA_ZH_RU,
}

GEO_RESULTS = Path(__file__).resolve().parent / "results" / "geo_experiments.csv"
GEO_COLUMNS = ["testset", "max_km", "candidates", "links_found", "links", "PC", "PQ", "RR"]
RESULTS_DIR = Path(__file__).resolve().parent / "results"
STRING_RESULTS = {"both": RESULTS_DIR / "string_experiments.csv",
                  "title": RESULTS_DIR / "string_experiments_title.csv",
                  "phonetic": RESULTS_DIR / "string_experiments_phonetic.csv"}
STRING_COLUMNS = ["testset", "max_km", "mode", "method", "title_settings", "phonetic_settings", "top_k", "candidates",
                  "links_found", "links", "PC", "PQ", "RR"]


def load_candidates(name: str) -> CandidateSet:
    test_set = TestSetLoader().load(TESTSETS[name])
    source_dataset, target_dataset = test_set.dataset(test_set.pairs[0][0]), test_set.dataset(test_set.pairs[0][1])
    all_targets = list(target_dataset.ids)  # one list every source points to (filters never change it)
    everything = {source_id: all_targets for source_id in source_dataset.ids}
    return CandidateSet(source_dataset, target_dataset, everything, test_set.links_between(source_dataset.name, target_dataset.name))


def result(candidate_set: CandidateSet) -> dict:
    """How good the candidates are: PC = share of the links that are candidates, PQ = share of the
    candidates that are links, RR = share of all possible pairs that are not candidates."""
    found = sum(target_id in candidate_set.candidates.get(source_id, ())
                for source_id, target_id in candidate_set.links)
    possible = len(candidate_set.source) * len(candidate_set.target)
    return {"candidates": candidate_set.amount_of_candidates, "links_found": found,
            "links": len(candidate_set.links), "PC": round(found / len(candidate_set.links), 4),
            "PQ": round(found / candidate_set.amount_of_candidates, 6) if candidate_set.amount_of_candidates else 0.0,
            "RR": round(1 - candidate_set.amount_of_candidates / possible, 6)}


def top(candidate_set: CandidateSet, k: int) -> CandidateSet:
    """Only the k best candidates of every source (the lists are sorted, best first)."""
    candidates = {source_id: target_ids[:k] for source_id, target_ids in candidate_set.candidates.items()}
    return CandidateSet(candidate_set.source, candidate_set.target, candidates, candidate_set.links)


def settings_text(settings: dict) -> str:
    return ", ".join(f"{key}={value}" for key, value in settings.items())


def run_geo_experiments(testsets: list[str]):
    """The geo filter with every threshold in GEO_THRESHOLDS, on every test set."""
    GEO_RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with GEO_RESULTS.open("w", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=GEO_COLUMNS)
        writer.writeheader()
        for name in testsets:
            candidate_set = load_candidates(name)
            print(f"{name}: {candidate_set.amount_of_candidates:,} pairs loaded", flush=True)
            # From the largest threshold to the smallest: every geo filter only has to look at what
            # the one before it kept (the result is the same as filtering all pairs).
            for max_km in sorted(GEO_THRESHOLDS, reverse=True):
                candidate_set = GeoFilter(max_km).apply(candidate_set)
                row = {"testset": name, "max_km": max_km, **result(candidate_set)}
                writer.writerow(row)
                file.flush()
                print(f"{name:12s} {max_km:>4} km  PC {row['PC']:.3f}  PQ {row['PQ']:.6f}  RR {row['RR']:.5f}  "
                      f"|C| {row['candidates']:>11,d}", flush=True)
    print(f"\nsaved {GEO_RESULTS}")


_geo_candidates = {}  # per process: test set name -> its candidates within GEO_THRESHOLD


def run_string_job(job: tuple) -> list[dict]:
    """One method with one title setting and one phonetic setting (None when the mode does not use
    it) on one test set: a row for every top k. Runs in a worker process."""
    name, mode, method_class, title_settings, phonetic_settings = job
    if name not in _geo_candidates:  # every process filters the test set once
        _geo_candidates.clear()
        _geo_candidates[name] = GeoFilter(GEO_THRESHOLD).apply(load_candidates(name))
    string_filter = StringFilter(method_class(**title_settings) if title_settings is not None else None,
                                 method_class(**phonetic_settings) if phonetic_settings is not None else None,
                                 top_k=max(TOP_K), mode=mode)
    filtered = string_filter.apply(_geo_candidates[name])
    rows = []
    for k in TOP_K:  # the smaller top k are the first k of every list
        rows.append({"testset": name, "max_km": GEO_THRESHOLD, "mode": mode, "method": method_class.__name__,
                     "title_settings": settings_text(title_settings or {}),
                     "phonetic_settings": settings_text(phonetic_settings or {}), "top_k": k,
                     **result(top(filtered, k))})
    return rows


def string_jobs(name: str, mode: str) -> list[tuple]:
    """Mode "both": every combination of a title setting and a phonetic setting of every method.
    Mode "title" / "phonetic": every setting of every method, for that string only."""
    jobs = []
    for method_class, all_settings in METHODS.items():
        if mode == "both":
            jobs += [(name, mode, method_class, title, phonetic) for title, phonetic in product(all_settings, repeat=2)]
        elif mode == "title":
            jobs += [(name, mode, method_class, settings, None) for settings in all_settings]
        else:
            jobs += [(name, mode, method_class, None, settings) for settings in all_settings]
    return jobs


def run_string_experiments(testsets: list[str], workers: int, mode: str):
    """The geo filter with GEO_THRESHOLD, then the string filter in the given mode with every
    method, every setting and every top k, on every test set. The combinations run in `workers`
    processes at the same time, one test set after the other."""
    path = STRING_RESULTS[mode]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=STRING_COLUMNS)
        writer.writeheader()
        for name in testsets:
            jobs = string_jobs(name, mode)
            print(f"{name}: {len(jobs)} combinations in {min(workers, len(jobs))} processes", flush=True)
            with Pool(min(workers, len(jobs))) as pool:
                for rows in pool.imap_unordered(run_string_job, jobs):  # in the order they finish
                    for row in rows:
                        writer.writerow(row)
                        print(f"{name:12s} {row['method']:12s} title {row['title_settings']:16s} phonetic "
                              f"{row['phonetic_settings']:16s} top {row['top_k']:<3d} PC {row['PC']:.3f}  "
                              f"PQ {row['PQ']:.6f}  RR {row['RR']:.5f}  |C| {row['candidates']:>9,d}", flush=True)
                    file.flush()
    print(f"\nsaved {path}")


def run_export(testsets: list[str]):
    """The geo filter with GEO_THRESHOLD, then the string filter set in EXPORT, on every test set.
    Writes the candidates to datasets/03_candidate_generation/ (overwriting what is there)."""
    for name in testsets:
        method_class, title_settings, phonetic_settings, top_k = EXPORT[name]
        candidate_set = GeoFilter(GEO_THRESHOLD).apply(load_candidates(name))
        string_filter = StringFilter(method_class(**title_settings), method_class(**phonetic_settings), top_k)
        candidate_set = string_filter.apply(candidate_set)
        path = candidates_path(DATASETS_DIR, candidate_set.source.name, candidate_set.target.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        stored = {"source": candidate_set.source.name.label, "target": candidate_set.target.name.label,
                  "candidates": candidate_set.candidates}
        path.write_text(json.dumps(stored, ensure_ascii=False, indent=1), encoding="utf8")
        row = result(candidate_set)
        print(f"{name:12s} {method_class.__name__} top {top_k}  PC {row['PC']:.3f}  PQ {row['PQ']:.6f}  "
              f"|C| {row['candidates']:,}  -> {path}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--experiments-geo", action="store_true", help="run the geo filter with every threshold")
    ap.add_argument("--experiments-string", action="store_true",
                    help="run the string filter with every method, setting and top k")
    ap.add_argument("--export", action="store_true",
                    help="write the candidates of the settings in EXPORT to datasets/03_candidate_generation/")
    ap.add_argument("--testset", nargs="+", choices=list(TESTSETS), default=list(TESTSETS))
    ap.add_argument("--mode", choices=MODES, default="both",
                    help="--experiments-string: compare the titles, the phonetic titles or both (default)")
    ap.add_argument("--workers", type=int, default=8,
                    help="processes for --experiments-string (each holds a copy of the test set: ~2 GB for MEHDIE)")
    args = ap.parse_args()
    if args.experiments_geo:
        run_geo_experiments(args.testset)
    elif args.experiments_string:
        run_string_experiments(args.testset, args.workers, args.mode)
    elif args.export:
        run_export(args.testset)
    else:
        ap.print_help()
