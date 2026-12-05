from collections.abc import Mapping
from math import fsum, log2


def normalize_counts(counts: Mapping[str, int]) -> dict[str, float]:
    """Return the probabilities of outcomes with positive measured counts."""
    if any(count < 0 for count in counts.values()):
        raise ValueError("Measurement counts must be nonnegative")
    total = sum(counts.values())
    if total <= 0:
        raise ValueError("A measurement distribution must contain observations")
    return {outcome: count / total for outcome, count in counts.items() if count}


def total_variation_distance(
    first: Mapping[str, float],
    second: Mapping[str, float],
) -> float:
    """Return TVD between two normalized distributions on a common outcome space."""
    outcomes = first.keys() | second.keys()
    return 0.5 * fsum(abs(first.get(x, 0.0) - second.get(x, 0.0)) for x in outcomes)


def shannon_entropy(distribution: Mapping[str, float]) -> float:
    """Return Shannon entropy in bits for a normalized distribution."""
    return fsum(-p * log2(p) for p in distribution.values() if p)


def min_entropy(distribution: Mapping[str, float]) -> float:
    """Return min-entropy in bits for a normalized distribution."""
    return -log2(max(distribution.values()))


def calculate_tvd(counts_a, counts_b):
    return total_variation_distance(
        normalize_counts(counts_a),
        normalize_counts(counts_b),
    )


def shannon_entropy_from_counts(counts):
    return shannon_entropy(normalize_counts(counts))


def min_entropy_from_counts(counts):
    return min_entropy(normalize_counts(counts))
