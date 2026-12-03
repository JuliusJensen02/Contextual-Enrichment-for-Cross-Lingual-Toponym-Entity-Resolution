"""candidate_generation/pipeline.py and geo_filter.py: geo filter, scores side by side, merged top k."""
import numpy as np

from candidate_generation import geo_filter, pipeline
from data_loader import DatasetName

KIMA, YAQUT = DatasetName.KIMA, DatasetName.YAQUT
COPENHAGEN, PARIS = ("55.6761", "12.5683"), ("48.8566", "2.3522")


def record(record_id, title, ipa, point=("", "")):
    return {"id": record_id, "title": title, "title_ipa": ipa, "lat": point[0], "lon": point[1]}


def test_each_record_is_paired_with_its_best_match(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "alpha", "alfa"), record("b", "beta", "beta"),
                                    record("c", "gamma", "gama")])
    target = dataset_factory(YAQUT, [record("a2", "alpha", "alfa"), record("b2", "beta", "beta"),
                                     record("c2", "gamma", "gama")])

    assert pipeline.CandidatePipeline([source, target], k=1).generate() == {("a", "a2"), ("b", "b2"), ("c", "c2")}


def test_pairs_with_a_score_of_zero_are_never_candidates(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "qqq", "qqq")])
    target = dataset_factory(YAQUT, [record("match", "qqq", "qqq"), record("other", "zzz", "zzz")])

    assert pipeline.CandidatePipeline([source, target], k=5).generate() == {("a", "match")}


def test_a_partner_can_get_in_through_either_list(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "alpha", "beta")])
    target = dataset_factory(YAQUT, [record("same_title", "alpha", "zzzz"), record("same_sound", "kkkk", "beta")])

    assert pipeline.CandidatePipeline([source, target], k=2).generate() == {("a", "same_title"), ("a", "same_sound")}


def test_the_string_score_compares_the_titles_in_latin_letters(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "Большой Балчуг", "zzzz")])
    target = dataset_factory(YAQUT, [record("latin", "Bolshoy Balchug", "qqqq")])

    assert pipeline.CandidatePipeline([source, target], k=1).generate() == {("a", "latin")}


def test_merging_keeps_duplicates():
    # one record's two lists put together: partner 1 is near the top of both
    partners = np.array([[1, 2, 1, 3]])
    values = np.array([[0.9, 0.5, 0.8, 0.1]], dtype=np.float32)

    kept, scores = pipeline._merged(partners, values, 2, axis=1)

    assert kept.tolist() == [[1, 1]]
    assert np.allclose(scores, [[0.9, 0.8]])


def test_the_geo_filter_drops_far_pairs_but_keeps_records_without_coordinates(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "alpha", "alfa", COPENHAGEN)])
    target = dataset_factory(YAQUT, [
        record("far", "alpha", "alfa", PARIS),
        record("unknown", "alpha", "alfa"),
    ])

    assert pipeline.CandidatePipeline([source, target], k=5).generate() == {("a", "unknown")}
    assert pipeline.CandidatePipeline([source, target], k=5, max_km=2000).generate() == {("a", "far"), ("a", "unknown")}


def test_a_pair_is_kept_if_either_side_keeps_it(dataset_factory):
    source = dataset_factory(KIMA, [record("a1", "alpha", "alfa"), record("a2", "alpha", "alfa")])
    target = dataset_factory(YAQUT, [record("b", "alpha", "alfa")])

    # "b" keeps only one of the two, but each source record keeps "b"
    assert pipeline.CandidatePipeline([source, target], k=1).generate() == {("a1", "b"), ("a2", "b")}


def test_scoring_in_chunks_gives_the_same_candidates(dataset_factory, monkeypatch):
    rng = np.random.default_rng(1)
    words = ["alfa", "beta", "gama", "delta", "alba", "meta"]

    def random_dataset(name, n):
        return dataset_factory(name, [
            record(f"{name.label}{i}", words[rng.integers(len(words))], words[rng.integers(len(words))],
                   (str(55 + rng.uniform(0, 2)), str(12 + rng.uniform(0, 2))))
            for i in range(n)])

    source, target = random_dataset(KIMA, 23), random_dataset(YAQUT, 11)
    whole = pipeline.CandidatePipeline([source, target], k=2).generate()

    monkeypatch.setattr(pipeline, "CHUNK", 5)
    chunked = pipeline.CandidatePipeline([source, target], k=2).generate()

    assert len(chunked) == len(whole)  # ties may be broken differently, the amount of work may not
    assert {a for a, _ in chunked} == {a for a, _ in whole} == set(source.ids)


def test_all_pairs_is_keyed_by_dataset_pair(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "alpha", "alfa"), record("b", "beta", "beta")])
    target = dataset_factory(YAQUT, [record("a2", "alpha", "alfa"), record("b2", "beta", "beta")])

    results = pipeline.CandidatePipeline([source, target], k=1).all_pairs()

    assert list(results) == [(KIMA, YAQUT)]
    assert results[(KIMA, YAQUT)] == {("a", "a2"), ("b", "b2")}


def test_geofilter_distance_copenhagen_paris(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "alpha", "alfa", COPENHAGEN), record("b", "beta", "beta")])
    target = dataset_factory(YAQUT, [record("c", "gamma", "gama", PARIS)])
    points_a, points_b = geo_filter.points(source), geofilter.points(target)

    km = geo_filter.distances(points_a, points_b)

    assert abs(km[0, 0] - 1028) < 5                      # about 1,028 km
    assert np.isnan(km[1, 0])                            # no coordinates: no distance
    assert not geo_filter.too_far(points_a, points_b, 100)[1, 0]  # and never ruled out


def test_every_letter_method_finds_the_obvious_match(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "alpha", "alfa"), record("b", "beta", "beta")])
    target = dataset_factory(YAQUT, [record("a2", "alpha", "alfa"), record("b2", "beta", "beta")])

    for method in ("jaccard", "tfidf", "qgram", "edit"):
        assert pipeline.CandidatePipeline([source, target], k=1, method=method).generate() == {("a", "a2"), ("b", "b2")}


def test_inputs_choose_what_is_scored(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "alpha", "beta")])
    target = dataset_factory(YAQUT, [record("same_title", "alpha", "zzzz"), record("same_sound", "kkkk", "beta")])

    assert pipeline.CandidatePipeline([source, target], k=2, inputs=("ipa",)).generate() == {("a", "same_sound")}
    assert pipeline.CandidatePipeline([source, target], k=2, inputs=("latin",)).generate() == {("a", "same_title")}


def test_one_ranking_gives_the_candidates_of_every_smaller_k(dataset_factory):
    rng = np.random.default_rng(2)
    words = ["alfa", "beta", "gama", "delta", "alba", "meta", "betar", "gamal"]

    def random_dataset(name, n):
        return dataset_factory(name, [record(f"{name.label}{i}", words[rng.integers(len(words))],
                                             words[rng.integers(len(words))]) for i in range(n)])

    source, target = random_dataset(KIMA, 17), random_dataset(YAQUT, 13)
    ranking = pipeline.CandidatePipeline([source, target], method="tfidf").ranking(source, target, 6)
    for k in (1, 2, 4, 6):
        direct = pipeline.CandidatePipeline([source, target], k=k, method="tfidf").generate()
        assert len(ranking.pairs(k)[0]) == len(direct)  # ties may be broken differently


def test_no_geo_filter_keeps_far_pairs(dataset_factory):
    source = dataset_factory(KIMA, [record("a", "alpha", "alfa", COPENHAGEN)])
    target = dataset_factory(YAQUT, [record("far", "alpha", "alfa", PARIS)])

    assert pipeline.CandidatePipeline([source, target], max_km=None).generate() == {("a", "far")}
