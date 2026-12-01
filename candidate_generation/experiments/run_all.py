"""Runs every candidate generation experiment, several jobs at a time.

  Step 1  geo_threshold             the distance threshold, per test set
  Step 2  run_candidate_generation  every parameter of the four letter-based methods on title_ipa
  Step 3  combination               each method as the title score
  Step 4  combination               the weight, k and each phonetic method in the combined score

  python -m candidate_generation.experiments.run_all             # run everything (skips jobs that already finished)
  python -m candidate_generation.experiments.run_all --testset pleiades-tm --steps 2 3
  python -m candidate_generation.experiments.run_all --fresh     # forget earlier results and run everything again

Every job is one command with its own log in results/rerun/logs/. A job that runs longer than its time limit is
stopped and reported as "timeout" (no result for that setting). Summarize the results with report.py.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field

from candidate_generation.experiments.common import CANDIDATE_GENERATION, EXCLUDED, LABELS, RERUN, TESTSETS

LOGS = RERUN / "logs"
STEP2_TIME_LIMIT = 25 * 60  # seconds, for one setting of one method

# Step 2: the settings of experiment 12 (flags of run_candidate_generation.py -> the params text it reports).
STEP2 = (
    [("Q_grams", ["--qgram-q", str(q), "--qgram-t", str(t)], f"q={q},t={t:g}") for q in (2, 3, 4) for t in (0.4, 0.6, 0.8)]
    + [("Q_grams", ["--qgram-q", "3", "--qgram-t", str(t), "--qgram-max-keys", str(keys)], f"q=3,t={t:g},keys={keys}")
       for t in (0.4, 0.6) for keys in (100, 2000)]
    + [("MinHash_LSH", ["--minhash-n", str(n), "--minhash-threshold", str(thr)], f"n={n},thr={thr:g}")
       for n in (2, 3, 4) for thr in (0.2, 0.3, 0.5, 0.7)]
    + [("MinHash_LSH", ["--minhash-n", "3", "--minhash-threshold", str(thr), "--minhash-num-perm", str(perm)],
        f"n=3,thr={thr:g},perm={perm}") for thr in (0.2, 0.3) for perm in (64, 256)]
    + [("PassJoin", ["--tau", str(tau)], f"tau={tau}") for tau in (0, 1, 2)]
    + [("TFIDF_kNN", ["--tfidf-ngrams", grams, "--k", "1", "3", "5", "10"], f"n={grams}")
       for grams in ("1-2", "1-3", "2-3", "2-4", "3-3")]
)

# Steps 3 and 4: (title score, phonetic score) combinations.
STEP3 = [("edit", "tfidf:2-3"), ("tfidf:2-3", "tfidf:2-3"), ("jaccard:3", "tfidf:2-3"), ("qgram:3", "tfidf:2-3"),
         ("none", "tfidf:2-3")]
STEP4 = [("labse", phonetic) for phonetic in ("tfidf:2-3", "tfidf:1-3", "tfidf:2-4", "jaccard:2", "jaccard:3",
                                              "qgram:2", "qgram:3", "edit", "jaro", "none")]


@dataclass
class Job:
    id: str
    command: list
    limit: float = 3 * 3600   # seconds
    needs: list = field(default_factory=list)
    threads: int = 1
    state: str = "waiting"    # waiting, running, done, failed, timeout
    started: float = 0.0
    process: object = None
    log: object = None


def module(name: str, *args) -> list:
    return [sys.executable, "-m", f"candidate_generation.{name}", *args]


def build_jobs(testsets, steps) -> list[Job]:
    jobs = []
    for testset in testsets:
        slug = testset.replace("-", "")
        exclude = ["--exclude", *(d.label for d in EXCLUDED[testset])] if EXCLUDED.get(testset) else []
        if steps & {"3", "4"}:
            jobs.append(Job(f"prepare_{slug}", module("experiments.prepare", "--testset", testset), threads=4))
        if "1" in steps:
            jobs.append(Job(f"step1_{slug}", module("experiments.geo_threshold", "--testset", testset,
                                                    "--out", str(RERUN / "step1" / f"{testset}.json")), threads=2))
        if "2" in steps:
            for method, flags, params in STEP2:
                name = f"step2_{slug}_{method}_{params}".replace("=", "").replace(",", "_").replace(".", "")
                jobs.append(Job(name, module("run_candidate_generation", "--testset", testset, "--full",
                                             "--phonetic", "on", "--methods", method, *flags, *exclude,
                                             "--out", str(RERUN / "step2" / f"{name}.csv")),
                                limit=STEP2_TIME_LIMIT))
        for step, combinations in (("3", STEP3), ("4", STEP4)):
            if step in steps:
                for title, phonetic in combinations:
                    name = f"step{step}_{slug}_{title}_{phonetic}".replace(":", "")
                    jobs.append(Job(name, module("experiments.combination", "--testset", testset, "--title", title,
                                                 "--phonetic", phonetic,
                                                 "--out", str(RERUN / f"step{step}" / f"{name}.csv")),
                                    needs=[f"prepare_{slug}"]))
    return jobs


def start(job: Job):
    environment = dict(os.environ, PYTHONIOENCODING="utf8", PYTHONUNBUFFERED="1", TOKENIZERS_PARALLELISM="false",
                       HF_HUB_OFFLINE="1", **{name: str(job.threads) for name in
                                              ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")})
    job.log = open(LOGS / f"{job.id}.log", "w", encoding="utf8")
    job.process = subprocess.Popen(job.command, cwd=CANDIDATE_GENERATION.parent, env=environment, stdout=job.log,
                                   stderr=subprocess.STDOUT)
    job.state, job.started = "running", time.time()


def finish(job: Job, state: str):
    job.state = state
    job.log.close()
    if state == "done":
        (LOGS / f"{job.id}.done").touch()
    print(f"[{time.strftime('%H:%M:%S')}] {state:7s} {time.time() - job.started:7.0f} s  {job.id}", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--testset", nargs="+", choices=list(TESTSETS), default=list(TESTSETS))
    ap.add_argument("--steps", nargs="+", choices=["1", "2", "3", "4"], default=["1", "2", "3", "4"])
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 4) - 8), help="threads at a time")
    ap.add_argument("--fresh", action="store_true", help="delete earlier results and run everything again")
    args = ap.parse_args()

    if args.fresh and RERUN.exists():
        shutil.rmtree(RERUN)
    LOGS.mkdir(parents=True, exist_ok=True)
    for folder in ("step1", "step2", "step3", "step4"):
        (RERUN / folder).mkdir(exist_ok=True)

    jobs = build_jobs(args.testset, set(args.steps))
    for job in jobs:
        if (LOGS / f"{job.id}.done").is_file():  # finished in an earlier run: keep its result
            job.state = "done"
    by_id = {job.id: job for job in jobs}
    print(f"{len(jobs)} jobs ({sum(j.state == 'done' for j in jobs)} already done), {args.workers} threads at a time. "
          f"Test sets: {', '.join(LABELS[t] for t in args.testset)}", flush=True)

    while any(job.state in ("waiting", "running") for job in jobs):
        for job in jobs:
            if job.state == "running":
                code = job.process.poll()
                if code is not None:
                    finish(job, "done" if code == 0 else "failed")
                elif time.time() - job.started > job.limit:
                    job.process.kill()
                    job.process.wait()
                    finish(job, "timeout")
        for job in jobs:  # a job whose preparation failed cannot run
            if job.state == "waiting" and any(by_id[need].state in ("failed", "timeout") for need in job.needs):
                job.state = "failed"
        busy = sum(job.threads for job in jobs if job.state == "running")
        ready = [job for job in jobs if job.state == "waiting" and all(by_id[n].state == "done" for n in job.needs)]
        for job in sorted(ready, key=lambda j: not j.id.startswith("prepare")):  # preparation first, others wait for it
            if busy + job.threads <= args.workers:
                start(job)
                busy += job.threads
        time.sleep(1)

    problems = [job for job in jobs if job.state != "done"]
    print(f"{len(jobs) - len(problems)} of {len(jobs)} jobs done")
    for job in problems:
        print(f"  {job.state.upper():7s} {job.id}")


if __name__ == "__main__":
    main()
