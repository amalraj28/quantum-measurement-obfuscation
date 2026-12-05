"""White-box attacks for static circuits with terminal measurements.

The high-level attack assumes the public six-gate experimental pool and H/RY
preparation. The semantic attack uses contiguous monomial suffixes instead.
Neither attack receives the legitimate key or original distribution.
"""

from itertools import combinations, product

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator

GATE_IDS = {"x": 0, "cx": 1, "swap": 2, "ccx": 3, "cswap": 4, "s": 5}
ENCRYPTOR_GATES = set(GATE_IDS)
AUXILIARY_PREPARATION_GATES = {"h", "ry"}


def identify_candidate_encryptor_sequences(
    circuit: QuantumCircuit,
) -> list:
    """Enumerate suffixes of the known experimental encryptor gate set, shortest first."""
    trailing_gates = []

    for instruction in reversed(circuit.data):
        gate_name = instruction.operation.name

        if gate_name in {"measure", "barrier"}:
            continue

        if gate_name not in ENCRYPTOR_GATES:
            break

        trailing_gates.append(instruction)

    candidate_sequences = [[]]

    for length in range(1, len(trailing_gates) + 1):
        sequence = list(reversed(trailing_gates[:length]))

        candidate_sequences.append(sequence)

    return candidate_sequences


def identify_candidate_auxiliary_qubits(
    circuit: QuantumCircuit,
    encryptor_count: int,
) -> list[int]:
    """Find wires with exactly one H or RY operation before the proposed suffix."""
    instructions = [
        instruction
        for instruction in circuit.data
        if instruction.operation.name not in {"measure", "barrier"}
    ]

    # Remove the assumed encryptor suffix.
    if encryptor_count > 0:
        instructions = instructions[:-encryptor_count]

    # Collect operations associated with each qubit.
    qubit_operations = {index: [] for index in range(circuit.num_qubits)}

    for instruction in instructions:
        for qubit in instruction.qubits:
            index = circuit.find_bit(qubit).index

            qubit_operations[index].append(instruction.operation.name)

    # Identify qubits containing only a preparation gate.
    candidates = []

    for qubit, operations in qubit_operations.items():

        if len(operations) == 1 and operations[0] in AUXILIARY_PREPARATION_GATES:
            candidates.append(qubit)

    return candidates


def generate_candidate_keys(
    circuit: QuantumCircuit,
    num_auxiliary_qubits: int,
) -> list[str]:
    candidate_keys = []

    sequences = identify_candidate_encryptor_sequences(circuit)

    for sequence in sequences:
        auxiliary_candidates = identify_candidate_auxiliary_qubits(
            circuit,
            encryptor_count=len(sequence),
        )

        encryptor_entries = []

        for instruction in reversed(sequence):
            gate_id = GATE_IDS[instruction.operation.name]
            operands = [circuit.find_bit(q).index for q in instruction.qubits]
            operand_key = "|".join(map(str, operands))
            encryptor_entries.append(f"{gate_id}#{operand_key}")

        encryptor_key = "@".join(encryptor_entries)

        for auxiliary in combinations(
            auxiliary_candidates,
            num_auxiliary_qubits,
        ):
            auxiliary_key = "|".join(map(str, auxiliary))
            candidate_keys.append(f"{auxiliary_key}:{encryptor_key}")

    return candidate_keys


def is_monomial_unitary(
    matrix: np.ndarray,
    tolerance: float = 1e-8,
) -> bool:
    """Check monomial sparsity of an input assumed to be unitary."""
    nonzero_entries = np.abs(matrix) > tolerance

    return bool(
        np.all(nonzero_entries.sum(axis=0) == 1)
        and np.all(nonzero_entries.sum(axis=1) == 1)
    )


def extract_permutation(
    matrix: np.ndarray,
) -> np.ndarray:
    """Return the forward basis permutation (column index to row index)."""
    if not is_monomial_unitary(matrix):
        raise ValueError("Matrix is not monomial")

    return np.argmax(
        np.abs(matrix),
        axis=0,
    )


def identify_monomial_suffix_permutations(
    circuit: QuantumCircuit,
) -> dict[int, np.ndarray]:
    """Enumerate contiguous monomial suffixes, including the empty suffix."""
    instructions = [
        instruction
        for instruction in circuit.data
        if instruction.operation.name not in {"measure", "barrier"}
    ]

    candidate_permutations = {len(instructions): np.arange(2**circuit.num_qubits)}

    suffix_operator = Operator(QuantumCircuit(circuit.num_qubits))

    for boundary in range(len(instructions) - 1, -1, -1):

        instruction = instructions[boundary]

        qubits = [circuit.find_bit(q).index for q in instruction.qubits]

        gate_operator = Operator(instruction.operation)

        suffix_operator = suffix_operator.compose(
            gate_operator,
            qargs=qubits,
            front=True,
        )

        if is_monomial_unitary(suffix_operator.data):
            candidate_permutations[boundary] = extract_permutation(suffix_operator.data)

    return candidate_permutations


def get_measurement_map(
    circuit: QuantumCircuit,
) -> dict[int, int]:
    """Return the visible qubit-to-classical-bit measurement mapping."""
    measurement_map = {}

    for instruction in circuit.data:

        if instruction.operation.name == "measure":

            qubit_index = circuit.find_bit(instruction.qubits[0]).index

            clbit_index = circuit.find_bit(instruction.clbits[0]).index

            measurement_map[qubit_index] = clbit_index

    if len(set(measurement_map.values())) != len(measurement_map):
        raise ValueError("Measurement mapping is not one-to-one")

    return measurement_map


def counts_to_qubit_order(
    circuit: QuantumCircuit,
    counts: dict[str, int],
) -> dict[str, int]:
    """Convert counts to descending measured-qubit order, omitting unmeasured wires."""
    measurement_map = get_measurement_map(circuit)

    measured_qubits = sorted(
        measurement_map,
        reverse=True,
    )

    converted_counts = {}

    for outcome, count in counts.items():

        outcome = outcome.replace(" ", "")

        converted_outcome = "".join(
            outcome[circuit.num_clbits - measurement_map[qubit] - 1]
            for qubit in measured_qubits
        )

        converted_counts[converted_outcome] = (
            converted_counts.get(converted_outcome, 0) + count
        )

    return converted_counts


def restrict_permutation_to_measured_qubits(
    permutation: np.ndarray,
    measured_qubits: list[int],
) -> np.ndarray | None:
    """Project a permutation onto measured wires if the projection is well-defined and bijective."""
    measured_qubits = sorted(measured_qubits)

    num_measured = len(measured_qubits)

    restricted_permutation = np.full(
        2**num_measured,
        -1,
        dtype=int,
    )

    def project_state(state: int) -> int:

        projected = 0

        for position, qubit in enumerate(measured_qubits):

            bit = (state >> qubit) & 1

            projected |= bit << position

        return projected

    for input_state, output_state in enumerate(permutation):

        measured_input = project_state(input_state)

        measured_output = project_state(int(output_state))

        existing_output = restricted_permutation[measured_input]

        if existing_output == -1:

            restricted_permutation[measured_input] = measured_output

        elif existing_output != measured_output:

            return None

    # Ensure the restricted mapping is bijective.
    if len(set(restricted_permutation)) != len(restricted_permutation):
        return None

    return restricted_permutation


def reverse_permutation(
    counts: dict[str, int],
    permutation: np.ndarray,
) -> dict[str, int]:
    inverse_permutation = np.argsort(permutation)
    num_qubits = len(permutation).bit_length() - 1
    recovered_counts = {}

    for outcome, count in counts.items():
        encrypted_state = int(outcome, 2)
        original_state = inverse_permutation[encrypted_state]
        recovered_outcome = format(original_state, f"0{num_qubits}b")

        recovered_counts[recovered_outcome] = count

    return recovered_counts

def marginalize_auxiliary_qubits(
    counts: dict[str, int],
    auxiliary_qubits: tuple[int, ...],
) -> dict[str, int]:
    if not counts:
        return {}

    num_qubits = len(next(iter(counts)))
    auxiliary_positions = {
        num_qubits - qubit - 1 for qubit in auxiliary_qubits
    }

    recovered_counts = {}

    for outcome, count in counts.items():
        recovered_outcome = "".join(
            bit
            for position, bit in enumerate(outcome)
            if position not in auxiliary_positions
        )

        recovered_counts[recovered_outcome] = (
            recovered_counts.get(recovered_outcome, 0) + count
        )

    return recovered_counts


def score_auxiliary_subset(
    counts: dict[str, int],
    auxiliary_qubits: tuple[int, ...],
) -> float:
    """Measure TVD from the product of computational marginal and uniform auxiliaries."""
    total_counts = sum(counts.values())
    num_qubits = len(next(iter(counts)))
    k = len(auxiliary_qubits)

    auxiliary_positions = {num_qubits - qubit - 1 for qubit in auxiliary_qubits}

    joint_distribution = {}
    computational_distribution = {}

    for outcome, count in counts.items():

        auxiliary_bits = "".join(
            bit
            for position, bit in enumerate(outcome)
            if position in auxiliary_positions
        )

        computational_bits = "".join(
            bit
            for position, bit in enumerate(outcome)
            if position not in auxiliary_positions
        )

        probability = count / total_counts

        joint_key = (
            computational_bits,
            auxiliary_bits,
        )

        joint_distribution[joint_key] = (
            joint_distribution.get(joint_key, 0) + probability
        )

        computational_distribution[computational_bits] = (
            computational_distribution.get(computational_bits, 0) + probability
        )

    auxiliary_states = ["".join(bits) for bits in product("01", repeat=k)]

    distance = 0.0

    for computational_bits, probability in computational_distribution.items():

        expected_probability = probability / (2**k)

        for auxiliary_bits in auxiliary_states:

            observed_probability = joint_distribution.get(
                (computational_bits, auxiliary_bits),
                0.0,
            )

            distance += abs(observed_probability - expected_probability)

    return distance / 2


def rank_attack_candidates(
    circuit: QuantumCircuit,
    counts: dict[str, int],
    num_auxiliary_qubits: int,
) -> list[dict]:
    """Rank distinct measured permutations and auxiliary subsets by ascending score."""
    measurement_map = get_measurement_map(circuit)

    measured_qubits = sorted(measurement_map)

    qubit_order_counts = counts_to_qubit_order(
        circuit,
        counts,
    )

    candidate_permutations = identify_monomial_suffix_permutations(circuit)

    auxiliary_subsets = list(
        combinations(
            range(len(measured_qubits)),
            num_auxiliary_qubits,
        )
    )

    ranked_candidates = []
    seen_permutations = set()

    for boundary, permutation in candidate_permutations.items():

        restricted_permutation = restrict_permutation_to_measured_qubits(
            permutation,
            measured_qubits,
        )

        if restricted_permutation is None:
            continue

        permutation_key = tuple(restricted_permutation)

        if permutation_key in seen_permutations:
            continue

        seen_permutations.add(permutation_key)

        reversed_counts = reverse_permutation(
            qubit_order_counts,
            restricted_permutation,
        )

        for auxiliary_subset in auxiliary_subsets:

            score = score_auxiliary_subset(
                reversed_counts,
                auxiliary_subset,
            )

            # Convert compressed indices to actual qubit indices.
            auxiliary_qubits = tuple(
                measured_qubits[index] for index in auxiliary_subset
            )

            ranked_candidates.append(
                {
                    "boundary": boundary,
                    "permutation": restricted_permutation,
                    "auxiliary_qubits": auxiliary_qubits,
                    "score": score,
                }
            )

    ranked_candidates.sort(key=lambda candidate: candidate["score"])

    return ranked_candidates


def recover_candidate_counts(
    circuit: QuantumCircuit,
    counts: dict[str, int],
    permutation: np.ndarray,
    auxiliary_qubits: tuple[int, ...],
) -> dict[str, int]:
    """Recover counts in descending original classical-bit order for a candidate."""
    measurement_map = get_measurement_map(circuit)

    measured_qubits = sorted(measurement_map)

    compressed_indices = {qubit: index for index, qubit in enumerate(measured_qubits)}

    num_measured = len(measured_qubits)

    qubit_order_counts = counts_to_qubit_order(
        circuit,
        counts,
    )

    reversed_counts = reverse_permutation(
        qubit_order_counts,
        permutation,
    )

    computational_qubits = [
        qubit for qubit in measured_qubits if qubit not in auxiliary_qubits
    ]

    computational_qubits.sort(
        key=lambda qubit: measurement_map[qubit],
        reverse=True,
    )

    recovered_counts = {}

    for outcome, count in reversed_counts.items():

        recovered_outcome = "".join(
            outcome[num_measured - compressed_indices[qubit] - 1]
            for qubit in computational_qubits
        )

        recovered_counts[recovered_outcome] = (
            recovered_counts.get(recovered_outcome, 0) + count
        )

    return recovered_counts
