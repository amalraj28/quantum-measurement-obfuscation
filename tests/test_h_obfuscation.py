import unittest
from unittest.mock import patch

from qiskit import ClassicalRegister, QuantumCircuit

from main import QCircuit


def prefer_h_then_x(options):
    if 6 in options:
        return 6
    return 0 if 0 in options else options[0]


class HadamardObfuscationTests(unittest.TestCase):
    @patch("main.random.sample", side_effect=lambda population, size: population[-size:])
    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_encrypt_returns_copy_and_prepares_h_before_non_h(self, _choice, _sample):
        source = QCircuit(QuantumCircuit(1))

        encrypted, key = source.encrypt(4)

        self.assertIsNot(encrypted, source)
        self.assertEqual(source.qc.num_qubits, 1)
        self.assertEqual(source.additional_qubit_indices, set())
        self.assertEqual(encrypted.additional_qubit_indices, {1})
        self.assertEqual(
            [item.operation.name for item in encrypted.qc.data], ["h", "x"]
        )
        self.assertEqual(key, "6#1@0#1")

    @patch("main.random.sample", side_effect=lambda population, size: population[-size:])
    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_multiple_h_gates_are_all_prepared_first(self, _choice, _sample):
        source = QCircuit(QuantumCircuit(1))

        encrypted, key = source.encrypt(6, max_additional_qubits=2)

        self.assertEqual(encrypted.additional_qubit_indices, {1, 2})
        self.assertEqual(
            [item.operation.name for item in encrypted.qc.data], ["h", "h", "x"]
        )
        self.assertEqual(key, "6#1@6#2@0#2")

    @patch("main.random.sample", side_effect=lambda population, size: population[-size:])
    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_cap_zero_disables_h(self, _choice, _sample):
        source = QCircuit(QuantumCircuit(1))

        encrypted, key = source.encrypt(2, max_additional_qubits=0)

        self.assertEqual(encrypted.additional_qubit_indices, set())
        self.assertEqual(key, "0#0")

    def test_negative_cap_is_rejected_without_changing_source(self):
        source = QCircuit(QuantumCircuit(1))

        with self.assertRaises(ValueError):
            source.encrypt(2, max_additional_qubits=-1)

        self.assertEqual(len(source.qc.data), 0)

    @patch("main.random.sample", side_effect=lambda population, size: population[-size:])
    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_later_encryptions_cannot_add_h_after_non_h_gates(self, _choice, _sample):
        source = QCircuit(QuantumCircuit(1))
        encrypted, _ = source.encrypt(4, max_additional_qubits=1)

        encrypted_again, second_key = encrypted.encrypt(2, max_additional_qubits=2)

        self.assertEqual(encrypted_again.additional_qubit_indices, {1})
        self.assertEqual(second_key, "0#1")

    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_explicit_measurement_does_not_add_auxiliary(self, _choice):
        source = QCircuit(QuantumCircuit(1, 1))
        encrypted, _ = source.encrypt(2)

        encrypted.measure([0])

        self.assertEqual(set(encrypted._measurement_map), {0})
        self.assertEqual(encrypted.qc.num_clbits, 1)

    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_empty_measurement_request_measures_all_remaining(self, _choice):
        source = QCircuit(QuantumCircuit(1, 1))
        encrypted, _ = source.encrypt(2)

        encrypted.measure()

        self.assertEqual(set(encrypted._measurement_map), {0, 1})
        self.assertEqual(encrypted.qc.num_clbits, 2)

    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_existing_terminal_outputs_restore_and_measure_auxiliary(self, _choice):
        circuit = QuantumCircuit(1, 1)
        circuit.measure(0, 0)
        source = QCircuit(circuit)

        encrypted, _ = source.encrypt(2)

        self.assertEqual([item.operation.name for item in source.qc.data], ["measure"])
        self.assertEqual(set(encrypted._measurement_map), {0, 1})
        self.assertEqual(encrypted.qc.num_clbits, 2)
        self.assertEqual([(register.name, register.size) for register in encrypted.qc.cregs], [("c", 2)])

    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_multiple_terminal_registers_are_consolidated(self, _choice):
        circuit = QuantumCircuit(2)
        left = ClassicalRegister(1, "left")
        right = ClassicalRegister(1, "right")
        circuit.add_register(left, right)
        circuit.measure(0, left[0])
        circuit.measure(1, right[0])
        source = QCircuit(circuit)

        encrypted, _ = source.encrypt(2)

        self.assertEqual(
            [(register.name, register.size) for register in encrypted.qc.cregs],
            [("measure", 3)],
        )
        self.assertEqual(encrypted._measurement_map, {0: (0,), 1: (1,), 2: (2,)})

    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_terminal_barrier_is_restored_after_obfuscation(self, _choice):
        circuit = QuantumCircuit(1, 1)
        circuit.barrier()
        circuit.measure(0, 0)
        source = QCircuit(circuit)

        encrypted, _ = source.encrypt(2)

        self.assertEqual(
            [item.operation.name for item in encrypted.qc.data],
            ["h", "barrier", "measure", "measure"],
        )

    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_mid_circuit_measurement_and_control_are_preserved(self, _choice):
        circuit = QuantumCircuit(2, 2)
        circuit.measure(0, 0)
        with circuit.if_test((circuit.clbits[0], True)):
            circuit.x(1)
        circuit.measure(1, 1)
        source = QCircuit(circuit)

        encrypted, _ = source.encrypt(2)

        self.assertEqual(
            [item.operation.name for item in source.qc.data],
            ["measure", "if_else", "measure"],
        )
        encrypted_names = [item.operation.name for item in encrypted.qc.data]
        self.assertEqual(encrypted_names[:2], ["measure", "if_else"])
        self.assertEqual(encrypted_names[-2:], ["measure", "measure"])
        self.assertEqual(
            [(register.name, register.size) for register in encrypted.qc.cregs],
            [("c", 2), ("measure", 2)],
        )

    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_terminal_register_removal_preserves_separate_control_register(
        self, _choice
    ):
        circuit = QuantumCircuit(2)
        mid = ClassicalRegister(1, "mid")
        output = ClassicalRegister(1, "output")
        circuit.add_register(mid, output)
        circuit.measure(0, mid[0])
        with circuit.if_test((mid[0], True)):
            circuit.x(1)
        circuit.measure(1, output[0])
        source = QCircuit(circuit)

        encrypted, _ = source.encrypt(2)

        self.assertEqual(
            [item.operation.name for item in encrypted.qc.data[:2]],
            ["measure", "if_else"],
        )
        self.assertEqual(
            [(register.name, register.size) for register in encrypted.qc.cregs],
            [("mid", 1), ("output", 2)],
        )

    def test_repeated_measurement_rebuilds_one_terminal_register(self):
        source = QCircuit(QuantumCircuit(2, 2))

        source.measure([1])
        source.measure([0])

        self.assertEqual(len(source.qc.cregs), 1)
        self.assertEqual(source.qc.cregs[0].size, 2)
        self.assertEqual(source._measurement_map, {0: (0,), 1: (1,)})

    @patch("main.random.choice", side_effect=prefer_h_then_x)
    def test_terminal_outputs_are_reordered_by_physical_qubit(self, _choice):
        circuit = QuantumCircuit(2, 2)
        circuit.measure(1, 0)
        circuit.measure(0, 1)
        source = QCircuit(circuit)

        encrypted, _ = source.encrypt(2)

        self.assertEqual(encrypted._measurement_map, {0: (0,), 1: (1,), 2: (2,)})

    def test_decrypt_keeps_auxiliary_bit_and_returns_its_string_position(self):
        circuit = QuantumCircuit(2, 2)
        circuit.measure([0, 1], [0, 1])
        encrypted = QCircuit(circuit)
        encrypted.original_num_qubits = 1
        encrypted.additional_qubit_indices.add(1)

        key = "6#1@1#1|0"
        decrypted, auxiliary_positions = encrypted.decrypt_with_auxiliaries(key, "1 1")

        self.assertEqual(decrypted, "10")
        self.assertEqual(auxiliary_positions, {0})
        self.assertEqual(encrypted.decrypt(key, "1 1"), "0")
        self.assertEqual(encrypted.decrypt(key, "00"), "0")

    def test_legacy_key_returns_no_auxiliary_positions(self):
        circuit = QuantumCircuit(2, 2)
        circuit.measure([0, 1], [0, 1])
        source = QCircuit(circuit)

        decrypted, auxiliary_positions = source.decrypt_with_auxiliaries("0#0", "10")

        self.assertEqual(decrypted, "11")
        self.assertEqual(auxiliary_positions, set())
        self.assertEqual(source.decrypt("0#0", "10"), decrypted)

    def test_decrypt_updates_duplicate_terminal_measurements(self):
        circuit = QuantumCircuit(1, 2)
        circuit.measure(0, 0)
        circuit.measure(0, 1)
        source = QCircuit(circuit)

        decrypted = source.decrypt("0#0", "00")

        self.assertEqual(decrypted, "11")


if __name__ == "__main__":
    unittest.main()
