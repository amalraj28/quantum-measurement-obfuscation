import random

import numpy as np
import pytest

from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Statevector
from qiskit_aer import AerSimulator

from evaluation.evaluation_utils import run_circuit

from obfuscation import QCircuit
from measurement_helper import MeasurementHelper
from evaluation.metrics import (
    calculate_tvd,
    min_entropy,
    normalize_counts,
    shannon_entropy,
    total_variation_distance,
)

SHOTS = 1024


def decrypt_results(
    encrypted: QCircuit,
    key: str,
    encrypted_results: dict,
) -> dict:

    decrypted_results = {}

    for bitstring, value in encrypted_results.items():
        recovered = encrypted.decrypt(key, bitstring)

        decrypted_results[recovered] = decrypted_results.get(recovered, 0) + value

    return decrypted_results


def exact_probabilities(circuit: QCircuit) -> dict:
    qc = circuit.qc

    measurement_map = MeasurementHelper.terminal_measurement_map(qc)

    unmeasured = qc.remove_final_measurements(inplace=False)

    probabilities = Statevector.from_instruction(unmeasured).probabilities_dict()

    if not measurement_map:
        return probabilities

    result = {}

    for bitstring, probability in probabilities.items():
        classical_bits = ["0"] * qc.num_clbits

        for qubit, clbits in measurement_map.items():
            value = bitstring[qc.num_qubits - qubit - 1]

            for clbit in clbits:
                classical_bits[qc.num_clbits - clbit - 1] = value

        outcome = "".join(classical_bits)

        result[outcome] = result.get(outcome, 0) + probability

    return result


def assert_probabilities_equal(
    original: dict,
    recovered: dict,
    tolerance: float = 1e-10,
) -> None:

    all_outcomes = set(original) | set(recovered)

    for outcome in all_outcomes:
        expected = original.get(outcome, 0.0)
        actual = recovered.get(outcome, 0.0)

        assert np.isclose(
            expected,
            actual,
            atol=tolerance,
            rtol=0,
        ), (
            f"Probability mismatch for {outcome}: "
            f"expected={expected}, actual={actual}"
        )


def test_deterministic_circuit():

    qc = QuantumCircuit(2, 2)

    qc.x(0)
    qc.measure([0, 1], [0, 1])

    circuit = QCircuit(qc)

    encrypted, key = circuit.encrypt(
        num_encryptor_gates=5,
        num_additional_qubits=1,
    )

    _, original_counts = circuit.compile_and_run(shots=SHOTS)
    _, encrypted_counts = encrypted.compile_and_run(shots=SHOTS)

    decrypted_counts = decrypt_results(encrypted, key, encrypted_counts)


    assert original_counts == {"01": SHOTS}
    assert original_counts == decrypted_counts


def test_encryption_configurations():

    configurations = [
        (0, 0),
        (0, 5),
        (1, 0),
        (1, 5),
        (3, 0),
        (3, 10),
    ]

    for num_aux, num_gates in configurations:

        qc = QuantumCircuit(3, 3)

        qc.x(0)
        qc.x(2)
        qc.measure(range(3), range(3))

        circuit = QCircuit(qc)

        encrypted, key = circuit.encrypt(
            num_encryptor_gates=num_gates,
            num_additional_qubits=num_aux,
        )

        _, encrypted_counts = encrypted.compile_and_run(shots=SHOTS)

        decrypted_counts = decrypt_results(encrypted, key, encrypted_counts)

        assert decrypted_counts == {"101": SHOTS}, (
            f"Failed for auxiliaries={num_aux}, " f"gates={num_gates}, key={key}"
        )

        assert encrypted.qc.num_qubits == 3 + num_aux
        assert circuit.qc.num_qubits == 3


def test_random_seeds(num_trials: int = 100):

    previous_random_state = random.getstate()

    try:
        for seed in range(num_trials):

            random.seed(seed)

            qc = QuantumCircuit(3, 3)

            qc.x(0)
            qc.x(1)
            qc.measure(range(3), range(3))

            circuit = QCircuit(qc)

            encrypted, key = circuit.encrypt(
                num_encryptor_gates=20,
                num_additional_qubits=3,
            )

            encrypted_probs = exact_probabilities(encrypted)

            decrypted_probs = decrypt_results(encrypted, key, encrypted_probs)

            try:
                assert_probabilities_equal(
                    {"011": 1.0},
                    decrypted_probs,
                )
            except AssertionError as error:
                raise AssertionError(f"Failed for seed={seed}, key={key}") from error


    finally:
        random.setstate(previous_random_state)


def test_unequal_probabilities():
    seed = 2027

    qc = QuantumCircuit(2, 2)

    qc.ry(np.pi / 3, 0)
    qc.h(1)

    qc.measure(range(2), range(2))

    circuit = QCircuit(qc)

    encrypted, key = circuit.encrypt(
        num_encryptor_gates=10,
        num_additional_qubits=2,
        probability_zero=0.7,
        seed=seed,
    )

    # Theoretical probability distribution
    expected_probs = {
        "00": 0.375,
        "01": 0.125,
        "10": 0.375,
        "11": 0.125,
    }

    # Exact probability distributions
    original_probs = exact_probabilities(circuit)
    encrypted_probs = exact_probabilities(encrypted)

    decrypted_probs = decrypt_results(
        encrypted,
        key,
        encrypted_probs,
    )

    # Verify exact probability recovery
    assert_probabilities_equal(
        expected_probs,
        original_probs,
    )

    assert_probabilities_equal(
        expected_probs,
        decrypted_probs,
    )

    auxiliary_zero_probability = 0.0
    for outcome, probability in encrypted_probs.items():
        corrected, positions = encrypted.decrypt_with_auxiliaries(key, outcome)
        if all(corrected[position] == "0" for position in positions):
            auxiliary_zero_probability += probability
    assert auxiliary_zero_probability == pytest.approx(0.7**2)

    simulator = AerSimulator()
    original_counts = run_circuit(qc, simulator, seed, shots=SHOTS)
    encrypted_counts = run_circuit(encrypted.qc, simulator, seed, shots=SHOTS)

    decrypted_counts = decrypt_results(
        encrypted,
        key,
        encrypted_counts,
    )

    recovery_tvd = total_variation_distance(
        normalize_counts(original_counts),
        normalize_counts(decrypted_counts),
    )
    assert recovery_tvd < 0.08


def test_entangled_circuit():

    qc = QuantumCircuit(3, 3)

    qc.h(0)
    qc.cx(0, 1)
    qc.cx(0, 2)

    qc.measure(range(3), range(3))

    circuit = QCircuit(qc)

    encrypted, key = circuit.encrypt(
        num_encryptor_gates=15,
        num_additional_qubits=2,
    )

    _, encrypted_counts = encrypted.compile_and_run(shots=SHOTS)

    decrypted_counts = decrypt_results(encrypted, key, encrypted_counts)


    # No unexpected measurement outcomes
    assert set(decrypted_counts) == {"000", "111"}

    # Verify approximate probabilities
    assert abs(decrypted_counts["000"] / SHOTS - 0.5) < 0.05

    assert abs(decrypted_counts["111"] / SHOTS - 0.5) < 0.05


def test_exact_probability_recovery():

    qc = QuantumCircuit(3, 3)

    qc.ry(0.7, 0)
    qc.rx(1.2, 1)
    qc.h(2)

    qc.cx(0, 1)
    qc.cz(1, 2)

    qc.rz(0.4, 0)
    qc.h(1)

    qc.measure(range(3), range(3))

    circuit = QCircuit(qc)

    encrypted, key = circuit.encrypt(
        num_encryptor_gates=30,
        num_additional_qubits=4,
    )

    original_probs = exact_probabilities(circuit)
    encrypted_probs = exact_probabilities(encrypted)

    decrypted_probs = decrypt_results(encrypted, key, encrypted_probs)


    assert_probabilities_equal(
        original_probs,
        decrypted_probs,
    )

    assert np.isclose(
        sum(decrypted_probs.values()),
        1.0,
        atol=1e-10,
    )


def test_measurement_mapping():
    qc = QuantumCircuit(4, 2)

    qc.x(2)
    qc.x(3)

    # Non-sequential measurement mapping.
    qc.measure(2, 0)
    qc.measure(0, 1)

    circuit = QCircuit(qc)

    for seed in range(2027, 2037):

        encrypted, key = circuit.encrypt(
            num_encryptor_gates=10,
            num_additional_qubits=2,
            seed=seed,
        )

        original_map = MeasurementHelper.terminal_measurement_map(
            circuit.qc
        )

        encrypted_map = MeasurementHelper.terminal_measurement_map(
            encrypted.qc
        )

        auxiliary_qubits = encrypted.additional_qubit_indices

        # Identify the remapped original qubits.
        original_qubit_positions = [
            q for q in range(encrypted.qc.num_qubits)
            if q not in auxiliary_qubits
        ]

        # Identify classical bits allocated to auxiliaries.
        auxiliary_clbits = {
            c
            for q in auxiliary_qubits
            for c in encrypted_map[q]
        }

        # Identify the remapped original classical bits.
        original_clbit_positions = [
            c for c in range(encrypted.qc.num_clbits)
            if c not in auxiliary_clbits
        ]

        assert len(original_qubit_positions) == qc.num_qubits
        assert len(original_clbit_positions) == qc.num_clbits
        assert len(encrypted_map) == len(original_map) + 2

        # Verify preservation of logical measurement mappings.
        for qubit, clbits in original_map.items():

            remapped_qubit = original_qubit_positions[qubit]

            expected_clbits = tuple(
                original_clbit_positions[c]
                for c in clbits
            )

            assert encrypted_map[remapped_qubit] == expected_clbits

        # Verify that originally unmeasured qubits remain unmeasured.
        for qubit in range(qc.num_qubits):
            if qubit not in original_map:
                assert original_qubit_positions[qubit] not in encrypted_map

        # Verify end-to-end classical recovery.
        _, encrypted_counts = encrypted.compile_and_run(shots=1024)

        recovered_counts = encrypted.decrypt(
            key,
            encrypted_counts,
        )

        assert recovered_counts == {"01": 1024}

def test_reversed_measurement_mapping():

    qc = QuantumCircuit(2, 2)

    qc.x(0)

    qc.measure(0, 1)
    qc.measure(1, 0)

    circuit = QCircuit(qc)

    encrypted, key = circuit.encrypt(
        num_encryptor_gates=10,
        num_additional_qubits=2,
    )

    _, original_counts = circuit.compile_and_run(shots=1024)
    _, encrypted_counts = encrypted.compile_and_run(shots=1024)

    decrypted_counts = decrypt_results(
        encrypted,
        key,
        encrypted_counts,
    )

    assert original_counts == {"10": 1024}
    assert decrypted_counts == original_counts


def test_invalid_keys():

    qc = QuantumCircuit(2, 2)

    qc.x(0)
    qc.measure(range(2), range(2))

    circuit = QCircuit(qc)

    encrypted, valid_key = circuit.encrypt(
        num_encryptor_gates=5,
        num_additional_qubits=1,
    )

    _, encrypted_counts = encrypted.compile_and_run(shots=SHOTS)

    measurement = next(iter(encrypted_counts))

    invalid_keys = [
        "",
        "2",
        "abc:0#0",
        "2:99#0",
        "2:1#0",
        "2:0#0|1",
        "2:1#0|0",
        "2:0#99",
        "99:0#0",
        "2:0",
        "2:0#abc",
        "2:0#0@",
    ]

    for invalid_key in invalid_keys:
        with pytest.raises(ValueError):
            encrypted.decrypt(invalid_key, measurement)

    invalid_measurements = [
        "",
        "abc",
        "012",
        "0",
        "0000000000",
    ]

    for invalid_measurement in invalid_measurements:
        with pytest.raises(ValueError):
            encrypted.decrypt(valid_key, invalid_measurement)


def test_variable_encryptor_count():

    for L in (5, 10, 20, 30):

        qc = QuantumCircuit(3, 3)

        qc.x(0)
        qc.x(2)

        qc.measure(range(3), range(3))

        encrypted, key = QCircuit(qc).encrypt(
            num_encryptor_gates=L,
            num_additional_qubits=2,
            probability_zero=0.5,
            derived_pool_probability=0.7,
            seed=2027,
        )

        _, encryptor_key = key.split(":", 1)

        encryptor_entries = encryptor_key.split("@") if encryptor_key else []

        # Verify the number of encryptor gates
        assert len(encryptor_entries) == L

        # Execute the obfuscated circuit
        _, counts = encrypted.compile_and_run(shots=4096)

        # Recover the original results
        recovered = encrypted.decrypt(key, counts)

        assert recovered == {"101": 4096}


def test_randomized_auxiliary_placement():

    qc = QuantumCircuit(4, 4)

    qc.x(0)
    qc.x(2)

    qc.measure(range(4), range(4))

    placements = set()
    for seed in (42, 100, 2027, 2028, 2029):

        encrypted, key = QCircuit(qc).encrypt(
            num_encryptor_gates=10,
            num_additional_qubits=2,
            probability_zero=0.5,
            derived_pool_probability=0.7,
            seed=seed,
        )

        _, counts = encrypted.compile_and_run(shots=4096)

        recovered = encrypted.decrypt(key, counts)


        placements.add(frozenset(encrypted.additional_qubit_indices))
        assert recovered == {"0101": 4096}

    assert len(placements) > 1


def test_compiled_circuit_recovery():
    seed = 2027
    simulator = AerSimulator()
    circuit = QuantumCircuit(3, 2)
    circuit.x(0)
    circuit.h(1)
    circuit.measure([0, 2], [1, 0])

    encrypted, key = QCircuit(circuit).encrypt(
        num_encryptor_gates=10, num_additional_qubits=2, seed=seed
    )
    compiled = transpile(
        encrypted.qc,
        basis_gates=["rz", "sx", "x", "cx"],
        optimization_level=3,
        seed_transpiler=seed,
    )
    counts = run_circuit(compiled, simulator, seed, shots=SHOTS)
    assert encrypted.decrypt(key, counts) == {"10": SHOTS}


def test_distribution_metrics_with_zero_counts():
    counts = {"00": 4, "01": 2, "10": 2, "11": 0}
    distribution = normalize_counts(counts)
    assert distribution == {"00": 0.5, "01": 0.25, "10": 0.25}
    assert shannon_entropy(distribution) == 1.5
    assert min_entropy(distribution) == 1.0
    assert calculate_tvd(counts, {"00": 1}) == 0.5
    with pytest.raises(ValueError):
        normalize_counts({"00": 0})
