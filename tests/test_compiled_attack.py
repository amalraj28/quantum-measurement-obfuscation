import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Operator

from attacks.white_box_attack import (
    counts_to_qubit_order,
    extract_permutation,
    generate_candidate_keys,
    identify_monomial_suffix_permutations,
    is_monomial_unitary,
    marginalize_auxiliary_qubits,
    rank_attack_candidates,
    recover_candidate_counts,
    restrict_permutation_to_measured_qubits,
    reverse_permutation,
    score_auxiliary_subset,
)


def test_structural_key():
    qc = QuantumCircuit(3, 3)
    qc.h(0)
    qc.cx(0, 1)
    qc.h(2)
    qc.cx(2, 1)
    qc.measure(range(3), range(3))
    assert generate_candidate_keys(qc, 1) == ['2:1#2|1']


def test_monomial_suffix():
    qc = QuantumCircuit(3)
    qc.h(0)
    qc.cx(0, 1)
    enc = QuantumCircuit(3)
    enc.ccx(0, 1, 2)
    enc.swap(1, 2)
    enc.x(0)
    qc.compose(enc, inplace=True)
    assert not is_monomial_unitary(Operator(qc).data)
    actual = extract_permutation(Operator(enc).data)
    np.testing.assert_array_equal(actual, [1, 0, 5, 6, 3, 2, 7, 4])
    assert np.array_equal(identify_monomial_suffix_permutations(qc)[2], actual)
    # Check the semantic enumerator against direct suffix construction rather
    # than relying on a compiler-version-specific instruction order.
    compiled = transpile(qc, basis_gates=['rz', 'sx', 'x', 'cx'], optimization_level=0)
    candidates = identify_monomial_suffix_permutations(compiled)
    for boundary in range(len(compiled.data) + 1):
        suffix = QuantumCircuit(3)
        for inst in compiled.data[boundary:]:
            suffix.append(inst.operation, [compiled.find_bit(q).index for q in inst.qubits])
        matrix = Operator(suffix).data
        assert (boundary in candidates) == is_monomial_unitary(matrix)
        if boundary in candidates:
            np.testing.assert_array_equal(candidates[boundary], extract_permutation(matrix))


def test_inverse_and_marginalization():
    assert reverse_permutation({'01': 600, '11': 400}, np.array([1, 0, 3, 2])) == {'00': 600, '10': 400}
    assert marginalize_auxiliary_qubits({'000': 200, '001': 300, '110': 100, '111': 400}, (0,)) == {'00': 500, '11': 500}


def test_statistical_score():
    counts = {'000': 250, '001': 250, '110': 250, '111': 250}
    assert [score_auxiliary_subset(counts, (q,)) for q in range(3)] == [0.0, 0.5, 0.5]


def test_permutation_restriction():
    for gate, expected in [('measured', [1, 0, 3, 2]), ('unmeasured', [0, 1, 2, 3]), ('dependent', None)]:
        qc = QuantumCircuit(3)
        if gate == 'measured':
            qc.x(0)
        elif gate == 'unmeasured':
            qc.x(2)
        else:
            qc.cx(2, 0)
        result = restrict_permutation_to_measured_qubits(extract_permutation(Operator(qc).data), [0, 1])
        if expected is None:
            assert result is None
        else:
            np.testing.assert_array_equal(result, expected)


def test_partial_measurement_and_recovery():
    qc = QuantumCircuit(4, 3)
    qc.measure(1, 2)
    qc.measure(2, 0)
    qc.measure(3, 1)
    assert counts_to_qubit_order(qc, {'110': 600, '001': 400}) == {'101': 600, '010': 400}
    counts = {'100': 250, '110': 250, '001': 250, '011': 250}
    assert recover_candidate_counts(qc, counts, np.arange(8), (3,)) == {'10': 500, '01': 500}


def test_ranking_and_recovery():
    qc = QuantumCircuit(3, 3)
    qc.h(0)
    qc.cx(0, 1)
    qc.h(2)
    qc.cx(0, 2)
    qc.x(1)
    qc.measure(range(3), range(3))
    counts = {'010': 250, '001': 250, '110': 250, '101': 250}
    candidates = rank_attack_candidates(qc, counts, 1)
    assert candidates[0]['score'] == 0.0
    actual = QuantumCircuit(3)
    actual.cx(0, 2)
    actual.x(1)
    perm = extract_permutation(Operator(actual).data)
    matches = [c for c in candidates if np.array_equal(c['permutation'], perm) and c['auxiliary_qubits'] == (2,)]
    assert matches and matches[0]['score'] == 0.0
    assert recover_candidate_counts(qc, counts, perm, (2,)) == {'00': 500, '11': 500}
