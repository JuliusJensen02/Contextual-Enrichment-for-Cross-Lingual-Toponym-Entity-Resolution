"""The blocking methods. Each gets one source string and its candidate targets as
(target id, target string), and returns the ids of the targets it keeps:

    QGrams(q=3, t=0.6).candidates("baghdad", [("y7", "baghdaad"), ("y9", "halab")])   # ["y7"]
"""
from candidate_generation.methods.lm_knn_search import LMKNNSearch
from candidate_generation.methods.method import Method
from candidate_generation.methods.minhash_lsh import MinHashLSH
from candidate_generation.methods.pass_join import PassJoin
from candidate_generation.methods.q_grams import QGrams
from candidate_generation.methods.tfidf_knn import TfidfKNN

__all__ = ["Method", "QGrams", "PassJoin", "MinHashLSH", "TfidfKNN", "LMKNNSearch"]
