from functools import partial
from collections.abc import Mapping
from itertools import permutations
from math import acos, sqrt
import random

from qiskit import QuantumCircuit, transpile
from qiskit.circuit import Gate
from qiskit_aer import AerSimulator

from measurement_helper import MeasurementHelper


class QCircuit:
    def __init__(self, circuit: QuantumCircuit):
        self.qc = circuit
        self.original_num_qubits = self.qc.num_qubits
        self.additional_qubit_indices: set[int] = set()
        self._measurement_map = MeasurementHelper.terminal_measurement_map(self.qc)
        self._bind_gate_mappings()

        self.gate_index = {
            0: "X",
            1: "CX",
            2: "SWAP",
            3: "CCX",
            4: "CSWAP",
            5: "S",
            6: "RZ",
        }

        self.qubit_count = {
            "X": 1,
            "CX": 2,
            "SWAP": 2,
            "CCX": 3,
            "CSWAP": 3,
            "S": 1,
            "RZ": 1,
        }

    def _bind_gate_mappings(self):
        self.gate_mappings = {
            "X": self.qc.x,
            "Y": self.qc.y,
            "H": self.qc.h,
            "Z": self.qc.z,
            "S": self.qc.s,
            "RZ": partial(self.qc.rz, 0.364),
            "T": self.qc.t,
            "I": self.qc.id,
            "CX": self.qc.cx,
            "CY": self.qc.cy,
            "CZ": self.qc.cz,
            "SWAP": self.qc.swap,
            "CSWAP": self.qc.cswap,
            "CCX": self.qc.ccx,
        }


    def _prepare_auxiliary_qubits(
        self,
        num_additional_qubits: int = 1,
        probability_zero: float = 0.5,
        rng=random,
    ) -> dict[int, int]:

        num_original_qubits = self.qc.num_qubits

        mapping = self._generate_qubit_mapping(
            num_original_qubits,
            num_additional_qubits,
            rng,
        )

        expanded_circuit = QuantumCircuit(
            num_original_qubits + num_additional_qubits,
            self.qc.num_clbits,
            global_phase=self.qc.global_phase,
        )

        # Generate random insertion positions for auxiliary gates.
        num_instructions = len(self.qc.data)

        auxiliary_positions = {}

        for index in range(num_additional_qubits):
            qubit = mapping[num_original_qubits + index]

            position = rng.randint(0, num_instructions)

            auxiliary_positions.setdefault(position, []).append(qubit)

            self.additional_qubit_indices.add(qubit)

        # Copy original instructions and insert auxiliary gates.
        for position in range(num_instructions + 1):

            # Insert auxiliary preparation gates at this position.
            for qubit in auxiliary_positions.get(position, []):

                if probability_zero == 0.5:
                    expanded_circuit.h(qubit)
                else:
                    expanded_circuit.ry(
                        2 * acos(sqrt(probability_zero)),
                        qubit,
                    )

            # Copy the original instruction.
            if position < num_instructions:

                instruction = self.qc.data[position]

                qubits = [
                    mapping[self.qc.find_bit(q).index]
                    for q in instruction.qubits
                ]

                clbits = [
                    self.qc.find_bit(c).index
                    for c in instruction.clbits
                ]

                expanded_circuit.append(
                    instruction.operation.copy(),
                    qubits,
                    clbits,
                )

        self.qc = expanded_circuit
        self._bind_gate_mappings()

        return mapping

    @staticmethod
    def _generate_qubit_mapping(
        num_original_qubits: int,
        num_additional_qubits: int,
        rng=random,
    ) -> dict[int, int]:

        total_qubits = num_original_qubits + num_additional_qubits

        auxiliary_positions = sorted(
            rng.sample(
                range(total_qubits),
                num_additional_qubits,
            )
        )

        original_positions = [
            position
            for position in range(total_qubits)
            if position not in auxiliary_positions
        ]

        mapping = {}

        for old_index, new_index in enumerate(original_positions):
            mapping[old_index] = new_index

        for index, new_index in enumerate(auxiliary_positions):
            mapping[num_original_qubits + index] = new_index

        return mapping


    def _select_encryptor_gates(
        self, original_qubits, auxiliary, count, probability, rng
    ):
        if not original_qubits or not 0 <= probability <= 1 or count < 0:
            raise ValueError(
                "Need measured original qubits, a valid pool probability and a non-negative encryptor gate count"
            )

        # Auxiliary-only configuration for ablation.
        if count == 0:
            return []

        eligible = tuple(original_qubits) + tuple(auxiliary)
        sequence = []
        # Reproduce the six-gate pool used for the paper's saved results.
        expanded = ("X", "CX", "SWAP", "CCX", "CSWAP", "S")
        # Only use standard implementations. An arbitrary custom gate named x
        # need not implement X.
        reference = QuantumCircuit(3)
        reference_wrapper = QCircuit(reference)
        for gate in expanded:
            reference_wrapper.gate_mappings[gate](*range(self.qubit_count[gate]))
        standard_types = {
            inst.operation.name: inst.operation.base_class for inst in reference.data
        }
        derived = {
            inst.operation.name.upper()
            for inst in self.qc.data
            if isinstance(inst.operation, Gate)
            and not inst.operation.params
            and standard_types.get(inst.operation.name) is inst.operation.base_class
        }
        pending = set(auxiliary)
        measured_set = set(original_qubits)
        for _ in range(count):
            integration = bool(pending)
            if integration:
                candidates = {}
                for gate in expanded:
                    arity = self.qubit_count[gate]
                    if arity < 2:
                        continue
                    options = [
                        operands
                        for operands in permutations(eligible, arity)
                        if pending.intersection(operands)
                        and measured_set.intersection(operands)
                    ]
                    if options:
                        candidates[gate] = options
                valid = tuple(candidates)
            else:
                valid = tuple(
                    gate for gate in expanded if self.qubit_count[gate] <= len(eligible)
                )
            derived_valid = tuple(gate for gate in valid if gate in derived)
            use_derived = bool(derived_valid) and rng.random() < probability
            gate = rng.choice(derived_valid if use_derived else valid)
            operands = (
                rng.choice(candidates[gate])
                if integration
                else tuple(rng.sample(eligible, self.qubit_count[gate]))
            )
            pending.difference_update(operands)
            sequence.append((gate, operands))
        if pending:
            raise ValueError("Encryptor budget exhausted before auxiliary integration")
        return sequence

    def encrypt(
        self,
        num_encryptor_gates: int,
        effective_qubits: int = -1,
        num_additional_qubits: int = 1,
        probability_zero: float = 0.5,
        derived_pool_probability: float = 0.7,
        seed: int | None = None,
    ) -> tuple[QCircuit, str]:
        """Encrypt a copy. A derived pool probability makes the gate budget include integration."""

        if num_encryptor_gates < 0:
            raise ValueError("num_encryptor_gates cannot be negative")

        if num_additional_qubits < 0:
            raise ValueError("num_additional_qubits cannot be negative")

        if effective_qubits == -1:
            effective_qubits = self.original_num_qubits

        if not 0 <= effective_qubits <= self.original_num_qubits:
            raise ValueError("effective_qubits is outside the original circuit")

        if self.additional_qubit_indices:
            raise ValueError("Circuit already contains obfuscation auxiliaries")

        working_circuit, measurement_snapshot = MeasurementHelper.detach_terminal(
            self.qc
        )

        if not 0 <= probability_zero <= 1:
            raise ValueError("probability_zero must be in [0, 1]")

        if (
            not measurement_snapshot.had_measurements
            or any(
                inst.clbits or inst.operation.name == "reset"
                for inst in working_circuit.data
            )
        ):
            raise ValueError(
                "Gate pool selection requires static circuits with terminal measurements"
            )

        rng = random if seed is None else random.Random(seed)

        encrypted = QCircuit(working_circuit)
        encrypted.original_num_qubits = self.original_num_qubits

        # Identify eligible original qubits
        original_qubits = list(range(effective_qubits))

        if self._measurement_map:
            original_qubits = [
                qubit for qubit in original_qubits if qubit in self._measurement_map
            ]

        mapping = encrypted._prepare_auxiliary_qubits(
            num_additional_qubits,
            probability_zero,
            rng,
        )

        original_qubits = [mapping[qubit] for qubit in original_qubits]

        auxiliary = sorted(encrypted.additional_qubit_indices)

        measurement_snapshot = MeasurementHelper.remap_snapshot(
            measurement_snapshot,
            mapping,
        )

        assert not set(original_qubits).intersection(auxiliary)

        assert len(auxiliary) == num_additional_qubits

        assert all(
            0 <= q < encrypted.qc.num_qubits for q in original_qubits + auxiliary
        )

        gate_ids = {gate: index for index, gate in self.gate_index.items()}
        key_entries = []
        for gate, operands in self._select_encryptor_gates(
            original_qubits,
            auxiliary,
            num_encryptor_gates,
            derived_pool_probability,
            rng,
        ):
            encrypted.gate_mappings[gate](*operands)
            key_entries.append(f"{gate_ids[gate]}#{'|'.join(map(str, operands))}")

        auxiliary_key = "|".join(map(str, auxiliary))

        encryptor_key = "@".join(reversed(key_entries))

        key = f"{auxiliary_key}:{encryptor_key}"

        # Restore terminal measurements
        encrypted.qc, encrypted._measurement_map = MeasurementHelper.restore_terminal(
            encrypted.qc,
            measurement_snapshot,
            encrypted.additional_qubit_indices,
            rng,
        )

        encrypted._bind_gate_mappings()

        return encrypted, key

    def decrypt(
        self,
        key: str,
        incorrect_measure: str | Mapping[str, int],
    ) -> str | dict[str, int]:

        if isinstance(incorrect_measure, Mapping):
            recovered = {}
            for outcome, count in incorrect_measure.items():
                full, positions = self.decrypt_with_auxiliaries(key, outcome)
                decoded = self._without_auxiliaries(full, positions)
                recovered[decoded] = recovered.get(decoded, 0) + count
            return recovered

        full, positions = self.decrypt_with_auxiliaries(key, incorrect_measure)
        return self._without_auxiliaries(full, positions)

    @staticmethod
    def _without_auxiliaries(bitstring: str, positions: set[int]) -> str:
        return "".join(
            bit for index, bit in enumerate(bitstring) if index not in positions
        )

    def decrypt_with_auxiliaries(
        self,
        key: str,
        incorrect_measure: str,
    ) -> tuple[str, set[int]]:

        # Stage 1: Validate measurement
        normalized_measure = incorrect_measure.replace(" ", "")

        if not normalized_measure or any(bit not in "01" for bit in normalized_measure):
            raise ValueError("Not a valid measurement result!")

        measurement = [int(bit) for bit in normalized_measure]

        if len(measurement) != self.qc.num_clbits:
            raise ValueError(
                "Measurement width does not match the circuit's classical bits"
            )

        # Stage 2: Parse the encryption key
        auxiliary_key, encryptor_key = key.split(":", 1)

        auxiliary_indices = (
            set(map(int, auxiliary_key.split("|"))) if auxiliary_key else set()
        )

        encryptor_entries = encryptor_key.split("@") if encryptor_key else []

        # Stage 3: Map qubit indices to measurement positions
        self._measurement_map = MeasurementHelper.terminal_measurement_map(self.qc)

        bit_positions = {
            qubit: tuple(len(measurement) - clbit - 1 for clbit in clbits)
            for qubit, clbits in self._measurement_map.items()
        }

        if not auxiliary_indices.issubset(bit_positions):
            raise ValueError("Not all auxiliary qubits have terminal measurements")

        auxiliary_positions = {
            position for qubit in auxiliary_indices for position in bit_positions[qubit]
        }

        logical_measurement = {
            qubit: measurement[positions[0]]
            for qubit, positions in bit_positions.items()
        }

        # Stage 4: Apply classical correction operations
        for entry in encryptor_entries:

            index, operands = entry.split("#")
            gate_idx = int(index)
            qubits = tuple(map(int, operands.split("|")))

            if gate_idx not in self.gate_index:
                raise ValueError(f"Invalid gate index: {gate_idx}")

            gate = self.gate_index[gate_idx]

            if len(qubits) != self.qubit_count[gate]:
                raise ValueError(f"Invalid number of operands for {gate}")

            if len(set(qubits)) != len(qubits):
                raise ValueError(f"Duplicate qubit operands for {gate}")

            if any(q not in logical_measurement for q in qubits):
                raise ValueError(
                    f"Obfuscated qubits {qubits} do not all "
                    "have terminal measurements"
                )

            if gate == "X":
                logical_measurement[qubits[0]] ^= 1

            elif gate == "CX":
                ctrl, target = qubits
                logical_measurement[target] ^= logical_measurement[ctrl]

            elif gate == "CCX":
                c1, c2, target = qubits
                logical_measurement[target] ^= (
                    logical_measurement[c1] & logical_measurement[c2]
                )

            elif gate == "SWAP":
                bit1, bit2 = qubits
                logical_measurement[bit1], logical_measurement[bit2] = (
                    logical_measurement[bit2],
                    logical_measurement[bit1],
                )

            elif gate == "CSWAP":
                ctrl, bit1, bit2 = qubits

                if logical_measurement[ctrl] == 1:
                    logical_measurement[bit1], logical_measurement[bit2] = (
                        logical_measurement[bit2],
                        logical_measurement[bit1],
                    )

            elif gate in {"S", "RZ"}:
                continue

            else:
                raise ValueError(f"Unsupported encryptor gate: {gate}")

        # Stage 5: Reconstruct the corrected measurement
        for qubit, value in logical_measurement.items():
            for position in bit_positions[qubit]:
                measurement[position] = value

        return "".join(map(str, measurement)), auxiliary_positions

    def compile_and_run(self, shots=1024):
        simulator = AerSimulator()
        transpiled = transpile(self.qc, simulator)
        result = simulator.run(transpiled, shots=shots).result()
        return transpiled, result.get_counts()

