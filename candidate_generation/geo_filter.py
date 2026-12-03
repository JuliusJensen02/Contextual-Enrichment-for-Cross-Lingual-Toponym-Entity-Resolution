import numpy as np

from data_loader import Record, CandidateSet
from candidate_generation.filter import Filter

def distance(a: Record, b: Record) -> float:
    """The closest two points of the two records, in km. inf if either has no coordinates."""
    if not a.coordinates or not b.coordinates:
        return float("inf")
    a_points = np.radians(a.coordinates)
    b_points = np.radians(b.coordinates)
    lat1, lon1 = a_points[:, 0], a_points[:, 1]
    lat2, lon2 = b_points[:, 0], b_points[:, 1]
    h = np.sin((lat2[None, :] - lat1[:, None]) / 2) ** 2 + np.cos(lat1[:, None]) * np.cos(lat2[None, :]) * np.sin((lon2[None, :] - lon1[:, None]) / 2) ** 2
    return 2 * 6371.0 * np.arcsin(np.sqrt(np.clip(h, 0, 1))).min()  # closest two points


class GeoFilter(Filter):
    def __init__(self, max_km: float):
        self.max_km = max_km

    def is_below_threshold(self, source_record: Record, target_record: Record) -> bool:
        """Check if the distance between two records is below the threshold."""
        if not source_record.coordinates or not target_record.coordinates:
            return True
        return distance(source_record, target_record) <= self.max_km

    def apply(self, candidate_set: CandidateSet) -> CandidateSet:
        candidates = {}
        for source_p_key in candidate_set.candidates.keys():
            candidates[source_p_key] = []
            for target_p_key in candidate_set.candidates[source_p_key]:
                source_record = candidate_set.source[source_p_key]
                target_record = candidate_set.target[target_p_key]
                if self.is_below_threshold(source_record, target_record):
                    candidates[source_p_key].append(target_p_key)
        return CandidateSet(candidate_set.source, candidate_set.target, candidates, candidate_set.links)