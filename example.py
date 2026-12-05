from qiskit import QuantumCircuit
from qiskit_aer import AerSimulator

from evaluation.evaluation_utils import run_circuit
from evaluation.metrics import calculate_tvd
from obfuscation import QCircuit


def main():
    seed = 2027
    simulator = AerSimulator()
    circuit = QuantumCircuit(2, 2)
    circuit.h(0)
    circuit.cx(0, 1)
    circuit.measure([0, 1], [0, 1])

    original_counts = run_circuit(circuit, simulator, seed)
    encrypted, key = QCircuit(circuit).encrypt(
        num_encryptor_gates=10,
        num_additional_qubits=2,
        seed=seed,
    )

    print("Encryption key:", key)
    encrypted_counts = run_circuit(encrypted.qc, simulator, seed)
    recovered_counts = encrypted.decrypt(key, encrypted_counts)

    print("Original counts:", original_counts)
    print("Obfuscated counts:", encrypted_counts)
    print("Recovered counts:", recovered_counts)
    print("Recovery TVD:", calculate_tvd(original_counts, recovered_counts))


if __name__ == "__main__":
    main()
