import os

from mqt.bench import BenchmarkLevel, get_benchmark
from qiskit import QuantumCircuit, qasm3
from qiskit.circuit import ControlFlowOp
from typing import Optional

DEFAULT_BENCHMARKS = (
    {
        "id": "BV",
        "name": "Bernstein-Vazirani",
        "mqt_id": "bv",
        "num_qubits": 6,
        "benchmark_seed": 10,
    },
    {
        "id": "DJ",
        "name": "Deutsch-Jozsa",
        "mqt_id": "dj",
        "num_qubits": 6,
        "benchmark_seed": 10,
    },
    {
        "id": "GHZ",
        "name": "GHZ state",
        "mqt_id": "ghz",
        "num_qubits": 8,
        "benchmark_seed": 10,
    },
    {
        "id": "W",
        "name": "W-state",
        "mqt_id": "wstate",
        "num_qubits": 8,
        "benchmark_seed": 10,
    },
    {
        "id": "GS",
        "name": "Graph state",
        "mqt_id": "graphstate",
        "num_qubits": 6,
        "benchmark_seed": 10,
    },
    {
        "id": "Grover",
        "name": "Grover's algorithm",
        "mqt_id": "grover",
        "num_qubits": 6,
        "benchmark_seed": 10,
    },
    {
        "id": "QFT",
        "name": "Quantum Fourier Transform",
        "mqt_id": "qft",
        "num_qubits": 8,
        "benchmark_seed": 10,
    },
    {
        "id": "QPE-E",
        "name": "Exact Quantum Phase Estimation",
        "mqt_id": "qpeexact",
        "num_qubits": 4,
        "benchmark_seed": 10,
    },
    {
        "id": "QPE-I",
        "name": "Inexact Quantum Phase Estimation",
        "mqt_id": "qpeinexact",
        "num_qubits": 6,
        "benchmark_seed": 10,
    },
    {
        "id": "QAOA",
        "name": "Quantum Approximate Optimization Algorithm",
        "mqt_id": "qaoa",
        "num_qubits": 8,
        "benchmark_seed": 10,
    },
    {
        "id": "SU2",
        "name": "Efficient SU2 ansatz",
        "mqt_id": "vqe_su2",
        "num_qubits": 4,
        "benchmark_seed": 10,
    },
    {
        "id": "RQC",
        "name": "Random quantum circuit",
        "mqt_id": "randomcircuit",
        "num_qubits": 8,
        "benchmark_seed": 10,
    },
)


def generate_circuits(
    benchmarks=DEFAULT_BENCHMARKS,
    output_dir: Optional[str] = os.path.dirname(os.path.realpath(__file__)),
) -> dict[str, QuantumCircuit]:
    circuits = {}
    for benchmark in benchmarks:
        identifier = benchmark["id"]
        if (
            not identifier
            or identifier in {".", ".."}
            or os.path.basename(identifier) != identifier
            or identifier in circuits
        ):
            raise ValueError(f"Invalid or duplicate benchmark ID: {identifier!r}")

        num_qubits = benchmark["num_qubits"]

        circuit = get_benchmark(
            benchmark["mqt_id"],
            level=BenchmarkLevel.ALG,
            circuit_size=num_qubits,
            seed=benchmark["benchmark_seed"],
        )

        if circuit.num_qubits != num_qubits:
            raise ValueError(
                f"{identifier}: expected {num_qubits} qubits, got {circuit.num_qubits}"
            )

        if circuit.num_parameters:
            raise ValueError(f"{identifier} has unbound parameters")

        measured_qubits = set()
        measured_bits = set()
        for instruction in circuit.data:
            operation = instruction.operation

            if operation.name == "measure":
                (qubit,) = instruction.qubits
                (bit,) = instruction.clbits

                if qubit in measured_qubits or bit in measured_bits:
                    raise ValueError(f"{identifier} has a repeated measurement")

                measured_qubits.add(qubit)
                measured_bits.add(bit)

            elif operation.name != "barrier" and (
                measured_qubits
                or instruction.clbits
                or operation.name == "reset"
                or isinstance(operation, ControlFlowOp)
            ):
                raise ValueError(
                    f"{identifier} has incompatible measurement or control flow"
                )

        if not measured_qubits:
            raise ValueError(f"{identifier} has no terminal measurements")

        circuits[identifier] = circuit

    if output_dir is not None:
        os.makedirs(output_dir, exist_ok=True)

        for identifier, circuit in circuits.items():
            with open(os.path.join(output_dir, f"{identifier}.qasm"), "w", encoding="utf-8") as file:
                file.write(qasm3.dumps(circuit))

    return circuits


if __name__ == "__main__":
    generate_circuits()
