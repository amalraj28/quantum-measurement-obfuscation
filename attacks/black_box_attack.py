def recover_probability_spectrum(
    counts: dict[str, int],
    num_auxiliary_qubits: int,
) -> list[float]:

    total_shots = sum(counts.values())
    num_bits = len(next(iter(counts)))

    probabilities = [
        count / total_shots
        for count in counts.values()
    ]

    # Include outcomes that were never observed.
    probabilities += [0.0] * (
        2 ** num_bits - len(probabilities)
    )

    probabilities.sort(reverse=True)

    group_size = 2 ** num_auxiliary_qubits

    recovered = []

    for i in range(0, len(probabilities), group_size):
        group = probabilities[i:i + group_size]
        recovered.append(sum(group))

    return recovered
