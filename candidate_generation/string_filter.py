import re

import unicodedata
from anyascii import anyascii

from candidate_generation.filter import Filter
from candidate_generation.methods import LMKNNSearch, Method
from data_loader import CandidateSet, Record

def normalize(text: str) -> str:
    """Lowercase, remove diacritics and punctuation. Keeps every letter, also IPA letters such
    as \u0283, \u0263, \u0127 and \u0294, and one space between words."""
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))  # remove diacritics
    text = re.sub(r"[^\w\s]", " ", text)  # punctuation -> space
    return " ".join(text.split())

def latin(text: str) -> str:
    """The text in Latin letters: "ג'דידה" -> "gdydh", "Κεσμουχις" -> "kesmoychis". Lowercase,
    only the letters a-z and one space between words."""
    text = anyascii(text).lower().replace("-", " ")
    text = re.sub(r"[^a-z ]", "", text)
    return " ".join(text.split())


class StringFilter(Filter):
    def __init__(self, method_title: Method, method_phonetic: Method, top_k: int):
        self.method_title = method_title
        self.method_phonetic = method_phonetic
        self.top_k = top_k
        if type(method_title) is not type(method_phonetic):  # the same method, its settings may differ
            raise ValueError("The two methods must be the same")

    def title(self, record: Record) -> str:
        if isinstance(self.method_title, LMKNNSearch):
            return record.title.strip()
        return latin(record.title)

    def apply(self, candidate_set: CandidateSet) -> CandidateSet:
        # every target record's title and phonetic title, converted once
        target_titles = {record.id: self.title(record) for record in candidate_set.target}
        target_phonetics = {record.id: normalize(record.phonetic[0]) for record in candidate_set.target}

        candidates = {}
        for source_p_key in candidate_set.candidates.keys():
            source_title = self.title(candidate_set.source[source_p_key])
            targets_title = [(target_key, target_titles[target_key]) for target_key in candidate_set.candidates[source_p_key]]

            source_phonetic = normalize(candidate_set.source[source_p_key].phonetic[0])
            targets_phonetic = [(target_key, target_phonetics[target_key]) for target_key in
                                candidate_set.candidates[source_p_key]]

            combined_results = self.method_title.candidates(source_title, targets_title) + self.method_phonetic.candidates(source_phonetic, targets_phonetic)
            combined_results.sort(key=lambda result: result[1], reverse=True)  # highest score first
            best = list(dict.fromkeys(target_key for target_key, score in combined_results))  # remove duplicates
            candidates[source_p_key] = best[:self.top_k]
        return CandidateSet(candidate_set.source, candidate_set.target, candidates, candidate_set.links)