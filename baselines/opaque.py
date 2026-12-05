import random
from qiskit import QuantumCircuit
from measurement_helper import MeasurementHelper


def opaque_encrypt(
    circuit: QuantumCircuit,
    seed: int = 2027,
):
    rng = random.Random(seed)

    measurement_map = (
        MeasurementHelper.terminal_measurement_map(circuit)
    )

    encrypted, snapshot = (
        MeasurementHelper.detach_terminal(circuit)
    )

    key = set()

    for qubit, clbits in sorted(measurement_map.items()):

        if rng.choice([0, 1]) == 1:

            encrypted.x(qubit)

            key.update(clbits)

    encrypted, _ = MeasurementHelper.restore_terminal(
        encrypted,
        snapshot,
        set(),
        rng,
    )

    return encrypted, key


def opaque_decrypt(
    counts: dict[str, int],
    key: set[int],
) -> dict[str, int]:

    recovered = {}

    for outcome, count in counts.items():
        bits = list(outcome.replace(" ", ""))

        for clbit in key:

            position = len(bits) - clbit - 1

            bits[position] = (
                "1" if bits[position] == "0" else "0"
            )

        decoded = "".join(bits)

        recovered[decoded] = (
            recovered.get(decoded, 0) + count
        )

    return recovered
