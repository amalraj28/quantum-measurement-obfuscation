from dataclasses import dataclass

from qiskit import QuantumCircuit
from qiskit.circuit import CircuitInstruction

import random


@dataclass(frozen=True)
class DetachedBarrier:
    instruction: CircuitInstruction
    qubit_indices: tuple[int, ...]


@dataclass(frozen=True)
class TerminalMeasurementSnapshot:
    measurements: tuple[tuple[int, int], ...]
    barriers: tuple[DetachedBarrier, ...]

    @property
    def had_measurements(self) -> bool:
        return bool(self.measurements)

    @property
    def measured_qubits(self) -> tuple[int, ...]:
        return tuple(
            qubit for qubit, _ in self.measurements
        )


class MeasurementHelper:
    """Manage terminal measurements without disturbing mid-circuit behavior."""

    @staticmethod
    def _terminal_instruction_indices(circuit: QuantumCircuit) -> list[int]:
        blocked_qubits = set()
        blocked_clbits = set()
        terminal_indices = []

        for index in range(len(circuit.data) - 1, -1, -1):
            instruction = circuit.data[index]
            name = instruction.operation.name
            qubits = set(instruction.qubits)
            clbits = set(instruction.clbits)

            if name == "measure":
                if not qubits.intersection(blocked_qubits) and not clbits.intersection(
                    blocked_clbits
                ):
                    terminal_indices.append(index)
                    continue
            elif name == "barrier" and not qubits.intersection(blocked_qubits):
                terminal_indices.append(index)
                continue

            blocked_qubits.update(qubits)
            blocked_clbits.update(clbits)

        return sorted(terminal_indices)


    @classmethod
    def detach_terminal(
        cls,
        circuit: QuantumCircuit,
    ) -> tuple[QuantumCircuit, TerminalMeasurementSnapshot]:

        working = circuit.copy()

        terminal_indices = cls._terminal_instruction_indices(working)

        measurements = []
        barriers = []

        for index in terminal_indices:

            instruction = working.data[index]

            if instruction.operation.name == "measure":

                qubit_index = working.find_bit(
                    instruction.qubits[0]
                ).index

                clbit_index = working.find_bit(
                    instruction.clbits[0]
                ).index

                measurements.append(
                    (qubit_index, clbit_index)
                )

            else:
                barriers.append(
                    DetachedBarrier(
                        instruction=instruction,
                        qubit_indices=tuple(
                            working.find_bit(qubit).index
                            for qubit in instruction.qubits
                        ),
                    )
                )

        for index in reversed(terminal_indices):
            del working.data[index]

        return working, TerminalMeasurementSnapshot(
            measurements=tuple(measurements),
            barriers=tuple(barriers),
        )

    @classmethod
    def restore_terminal(
        cls,
        circuit: QuantumCircuit,
        snapshot: TerminalMeasurementSnapshot,
        auxiliary_indices: set[int] | None = None,
        rng=random,
    ) -> tuple[QuantumCircuit, dict]:

        auxiliary_qubits = (
            sorted(auxiliary_indices or [])
            if snapshot.had_measurements
            else []
        )

        num_original_clbits = circuit.num_clbits
        total_clbits = num_original_clbits + len(auxiliary_qubits)

        # Select auxiliary classical bit positions.
        auxiliary_positions = sorted(
            rng.sample(
                range(total_clbits),
                len(auxiliary_qubits),
            )
        )

        # Preserve the relative ordering of original classical bits.
        original_positions = [
            position
            for position in range(total_clbits)
            if position not in auxiliary_positions
        ]

        # Create a circuit with a single classical register.
        restored = QuantumCircuit(
            circuit.num_qubits,
            total_clbits,
            global_phase=circuit.global_phase,
        )

        # Copy existing instructions.
        for instruction in circuit.data:
            qubits = [
                circuit.find_bit(q).index
                for q in instruction.qubits
            ]

            clbits = [
                original_positions[circuit.find_bit(c).index]
                for c in instruction.clbits
            ]

            restored.append(
                instruction.operation.copy(),
                qubits,
                clbits,
            )

        # Restore detached barriers.
        for barrier in snapshot.barriers:
            restored.append(
                barrier.instruction.operation.copy(),
                list(barrier.qubit_indices),
                [],
            )

        # Collect original measurement mappings.
        measurements = [
            (qubit_index, original_positions[clbit_index])
            for qubit_index, clbit_index in snapshot.measurements
        ]

        # Collect auxiliary measurement mappings.
        measurements.extend(
            zip(auxiliary_qubits, auxiliary_positions)
        )

        # Normalize measurement instruction order.
        measurements.sort(key=lambda pair: pair[1])

        # Restore all measurements.
        for qubit_index, clbit_index in measurements:
            restored.measure(qubit_index, clbit_index)

        return restored, cls.terminal_measurement_map(restored)
    
    @classmethod
    def terminal_measurement_map(
        cls, circuit: QuantumCircuit
    ) -> dict[int, tuple[int, ...]]:
        mapping: dict[int, list[int]] = {}
        terminal_indices = set(cls._terminal_instruction_indices(circuit))

        for index, instruction in enumerate(circuit.data):
            if index not in terminal_indices or instruction.operation.name != "measure":
                continue
            qubit_index = circuit.find_bit(instruction.qubits[0]).index
            clbit_index = circuit.find_bit(instruction.clbits[0]).index
            mapping.setdefault(qubit_index, []).append(clbit_index)

        return {qubit: tuple(clbits) for qubit, clbits in mapping.items()}


    @staticmethod
    def remap_snapshot(
        snapshot: TerminalMeasurementSnapshot,
        mapping: dict[int, int],
    ) -> TerminalMeasurementSnapshot:

        measurements = tuple(
            (mapping[qubit], clbit)
            for qubit, clbit in snapshot.measurements
        )

        barriers = tuple(
            DetachedBarrier(
                instruction=barrier.instruction,
                qubit_indices=tuple(
                    mapping[q] for q in barrier.qubit_indices
                ),
            )
            for barrier in snapshot.barriers
        )

        return TerminalMeasurementSnapshot(
            measurements=measurements,
            barriers=barriers,
        )
