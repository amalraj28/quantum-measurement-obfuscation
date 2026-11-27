from copy import deepcopy
from dataclasses import dataclass

from qiskit import ClassicalRegister, QuantumCircuit
from qiskit.circuit import CircuitInstruction


@dataclass(frozen=True)
class DetachedBarrier:
    instruction: CircuitInstruction
    qubit_indices: tuple[int, ...]


@dataclass(frozen=True)
class TerminalMeasurementSnapshot:
    measured_qubits: tuple[int, ...]
    barriers: tuple[DetachedBarrier, ...]
    removed_register_names: tuple[str, ...]

    @property
    def had_measurements(self) -> bool:
        return bool(self.measured_qubits)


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

    @staticmethod
    def _unique_register_name(circuit: QuantumCircuit, prefix: str) -> str:
        existing_names = {
            register.name for register in [*circuit.qregs, *circuit.cregs]
        }
        if prefix not in existing_names:
            return prefix

        index = 0
        while f"{prefix}_{index}" in existing_names:
            index += 1
        return f"{prefix}_{index}"

    @staticmethod
    def _rebuild_with_retained_classical_data(
        circuit: QuantumCircuit,
        removable_registers: set[ClassicalRegister],
    ) -> QuantumCircuit:
        rebuilt = QuantumCircuit(
            name=circuit.name,
            global_phase=circuit.global_phase,
            metadata=deepcopy(circuit.metadata),
        )
        rebuilt.add_bits(circuit.qubits)
        for register in circuit.qregs:
            rebuilt.add_register(register)

        retained_registers = [
            register for register in circuit.cregs if register not in removable_registers
        ]
        registered_clbits = {
            clbit for register in circuit.cregs for clbit in register
        }
        retained_clbits = [
            clbit
            for clbit in circuit.clbits
            if clbit not in registered_clbits
            or any(clbit in register for register in retained_registers)
        ]
        rebuilt.add_bits(retained_clbits)
        for register in retained_registers:
            rebuilt.add_register(register)

        for instruction in circuit.data:
            rebuilt.append(
                instruction.operation.copy(),
                instruction.qubits,
                instruction.clbits,
            )

        return rebuilt

    @classmethod
    def detach_terminal(
        cls, circuit: QuantumCircuit, remove_idle_registers: bool = False
    ) -> tuple[QuantumCircuit, TerminalMeasurementSnapshot]:
        working = circuit.copy()
        terminal_indices = cls._terminal_instruction_indices(working)
        measured_qubits = []
        terminal_clbits = set()
        barriers = []

        for index in terminal_indices:
            instruction = working.data[index]
            if instruction.operation.name == "measure":
                measured_qubits.append(working.find_bit(instruction.qubits[0]).index)
                terminal_clbits.update(instruction.clbits)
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

        referenced_clbits = {
            clbit for instruction in working.data for clbit in instruction.clbits
        }
        removable_registers = {
            register
            for register in working.cregs
            if not set(register).intersection(referenced_clbits)
            and (remove_idle_registers or set(register).intersection(terminal_clbits))
        }
        removed_register_names = tuple(
            register.name
            for register in working.cregs
            if register in removable_registers
        )
        if removable_registers:
            working = cls._rebuild_with_retained_classical_data(
                working, removable_registers
            )

        return working, TerminalMeasurementSnapshot(
            measured_qubits=tuple(measured_qubits),
            barriers=tuple(barriers),
            removed_register_names=removed_register_names,
        )

    @classmethod
    def _restore_consolidated(
        cls,
        circuit: QuantumCircuit,
        snapshot: TerminalMeasurementSnapshot,
        measured_qubits: list[int],
    ) -> dict[int, tuple[int, ...]]:
        for barrier in snapshot.barriers:
            circuit.append(
                barrier.instruction.operation.copy(),
                [circuit.qubits[index] for index in barrier.qubit_indices],
                [],
            )

        if not measured_qubits:
            return cls.terminal_measurement_map(circuit)

        measured_qubits.sort()
        preferred_name = (
            snapshot.removed_register_names[0]
            if len(snapshot.removed_register_names) == 1
            else "measure"
        )
        register_name = cls._unique_register_name(circuit, preferred_name)
        register = ClassicalRegister(len(measured_qubits), register_name)
        circuit.add_register(register)
        for clbit_index, qubit_index in enumerate(measured_qubits):
            circuit.measure(circuit.qubits[qubit_index], register[clbit_index])

        return cls.terminal_measurement_map(circuit)

    @classmethod
    def append_measurements(
        cls, circuit: QuantumCircuit, qubit_indices: list[int] | None = None
    ) -> tuple[QuantumCircuit, dict[int, tuple[int, ...]]]:
        working, snapshot = cls.detach_terminal(
            circuit, remove_idle_registers=True
        )
        existing_qubits = list(snapshot.measured_qubits)
        if qubit_indices:
            requested = list(dict.fromkeys(qubit_indices))
        else:
            requested = list(range(working.num_qubits))

        if any(index < 0 or index >= working.num_qubits for index in requested):
            raise ValueError("A requested measurement qubit is outside the circuit")

        existing_set = set(existing_qubits)
        measured_qubits = existing_qubits + [
            index for index in requested if index not in existing_set
        ]
        mapping = cls._restore_consolidated(working, snapshot, measured_qubits)
        return working, mapping

    @classmethod
    def restore_terminal(
        cls,
        circuit: QuantumCircuit,
        snapshot: TerminalMeasurementSnapshot,
        auxiliary_indices: set[int] | None = None,
    ) -> tuple[QuantumCircuit, dict[int, tuple[int, ...]]]:
        measured_qubits = list(snapshot.measured_qubits)
        if snapshot.had_measurements and auxiliary_indices:
            measured_set = set(measured_qubits)
            measured_qubits.extend(
                index
                for index in sorted(auxiliary_indices)
                if index not in measured_set
            )

        mapping = cls._restore_consolidated(circuit, snapshot, measured_qubits)
        return circuit, mapping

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
