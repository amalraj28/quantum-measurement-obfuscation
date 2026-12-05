from qiskit import transpile


def run_circuit(circuit, simulator, seed, shots=4096):
    compiled = transpile(
        circuit,
        simulator,
        seed_transpiler=seed,
    )

    return simulator.run(
        compiled,
        shots=shots,
        seed_simulator=seed,
    ).result().get_counts()


def gate_count(circuit):
    return sum(
        instruction.operation.name not in {"measure", "barrier"}
        for instruction in circuit.data
    )
