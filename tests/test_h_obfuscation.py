import unittest
from unittest.mock import patch

from qiskit import QuantumCircuit

from main import QCircuit


def prefer_h_then_x(options):
    if 6 in options:
        return 6
    return 0 if 0 in options else options[0]


class HadamardObfuscationTests(unittest.TestCase):
    @patch("main.random.sample", side_effect=lambda population, size: population[-size:])
    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_h_is_prepared_before_non_h_gate(self, _choice, _sample):
        circuit = QCircuit(QuantumCircuit(1))

        key = circuit.encrypt(4)

        self.assertEqual(circuit.additional_qubit_indices, {1})
        self.assertEqual([item.operation.name for item in circuit.qc.data], ["h", "x"])
        self.assertEqual(key, "6#1@0#1")

    @patch("main.random.sample", side_effect=lambda population, size: population[-size:])
    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_multiple_h_gates_are_all_prepared_first(self, _choice, _sample):
        circuit = QCircuit(QuantumCircuit(1))

        key = circuit.encrypt(6, max_additional_qubits=2)

        self.assertEqual(circuit.additional_qubit_indices, {1, 2})
        self.assertEqual(
            [item.operation.name for item in circuit.qc.data], ["h", "h", "x"]
        )
        self.assertEqual(key, "6#1@6#2@0#2")

    @patch("main.random.sample", side_effect=lambda population, size: population[-size:])
    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_cap_zero_disables_h(self, _choice, _sample):
        circuit = QCircuit(QuantumCircuit(1))

        key = circuit.encrypt(2, max_additional_qubits=0)

        self.assertEqual(circuit.additional_qubit_indices, set())
        self.assertEqual(key, "0#0")

    def test_negative_cap_is_rejected(self):
        circuit = QCircuit(QuantumCircuit(1))

        with self.assertRaises(ValueError):
            circuit.encrypt(2, max_additional_qubits=-1)

    @patch("main.random.sample", side_effect=lambda population, size: population[-size:])
    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_later_encryptions_cannot_add_h_after_non_h_gates(self, _choice, _sample):
        circuit = QCircuit(QuantumCircuit(1))
        circuit.encrypt(4, max_additional_qubits=1)

        second_key = circuit.encrypt(2, max_additional_qubits=2)

        self.assertEqual(circuit.additional_qubit_indices, {1})
        self.assertEqual(second_key, "0#1")

    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_selective_measurement_appends_auxiliary_qubits(self, _choice):
        circuit = QCircuit(QuantumCircuit(1, 1))
        circuit.encrypt(2)

        circuit.measure([0], measure_all=False)

        self.assertEqual(circuit._last_measured_qubits, [0, 1])
        self.assertEqual(circuit.qc.num_clbits, 2)

    def test_decrypt_keeps_auxiliary_bit_and_returns_its_string_position(self):
        circuit = QCircuit(QuantumCircuit(1))
        circuit.additional_qubit_indices.add(1)

        decrypted, auxiliary_positions = circuit.decrypt("6#1@1#1|0", "1 1")

        self.assertEqual(decrypted, "10")
        self.assertEqual(auxiliary_positions, {0})

    def test_legacy_key_returns_no_auxiliary_positions(self):
        circuit = QCircuit(QuantumCircuit(2))

        decrypted, auxiliary_positions = circuit.decrypt("0#0", "10")

        self.assertEqual(decrypted, "11")
        self.assertEqual(auxiliary_positions, set())


if __name__ == "__main__":
    unittest.main()
