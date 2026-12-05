import csv
from pathlib import Path
from time import perf_counter

from qiskit import transpile
from qiskit_aer import AerSimulator
from evaluation.evaluation_utils import run_circuit, gate_count

from obfuscation import QCircuit
from circuits.generate_large_circuits import generate_large_circuits
from evaluation.metrics import calculate_tvd

NUM_TRIALS = 10
BENCHMARK = None
OUTPUT_FILE = Path(__file__).resolve().parents[1] / "results" / "reproduced" / "scalability_results.csv"

BASE_SEED = 2027
SHOTS = 4096

K = 2
L = 10

BASIS_GATES = ["rz", "sx", "x", "cx"]
OPTIMIZATION_LEVEL = 3


def main():
    simulator = AerSimulator(method="statevector")

    circuits = generate_large_circuits()

    results = []

    for benchmark, circuit in circuits.items():

        if BENCHMARK is not None and benchmark != BENCHMARK:
            continue

        for trial in range(NUM_TRIALS):

            seed = BASE_SEED + trial

            # Measure obfuscation time.
            start = perf_counter()

            encrypted, key = QCircuit(circuit.copy()).encrypt(
                num_encryptor_gates=L,
                num_additional_qubits=K,
                probability_zero=0.5,
                derived_pool_probability=0.7,
                seed=seed,
            )

            encryption_time = perf_counter() - start

            # Compile both circuits.
            original_compiled = transpile(
                circuit,
                basis_gates=BASIS_GATES,
                optimization_level=OPTIMIZATION_LEVEL,
                seed_transpiler=seed,
            )

            encrypted_compiled = transpile(
                encrypted.qc,
                basis_gates=BASIS_GATES,
                optimization_level=OPTIMIZATION_LEVEL,
                seed_transpiler=seed,
            )

            # Obtain independent measurement samples.
            original_counts = run_circuit(
                original_compiled,
                simulator,
                seed,
                shots=SHOTS,
            )

            baseline_counts = run_circuit(
                original_compiled,
                simulator,
                seed + 10000,
                shots=SHOTS,
            )

            encrypted_counts = run_circuit(
                encrypted_compiled,
                simulator,
                seed + 20000,
                shots=SHOTS,
            )

            # Measure classical recovery time.
            start = perf_counter()

            recovered_counts = encrypted.decrypt(
                key,
                encrypted_counts,
            )

            recovery_time = perf_counter() - start

            assert sum(recovered_counts.values()) == SHOTS

            recovery_tvd = calculate_tvd(
                original_counts,
                recovered_counts,
            )

            baseline_tvd = calculate_tvd(
                original_counts,
                baseline_counts,
            )

            original_gates = gate_count(original_compiled)
            encrypted_gates = gate_count(encrypted_compiled)

            original_depth = original_compiled.depth()
            encrypted_depth = encrypted_compiled.depth()

            original_cx = original_compiled.count_ops().get("cx", 0)
            encrypted_cx = encrypted_compiled.count_ops().get("cx", 0)

            results.append(
                {
                    "benchmark": benchmark,
                    "seed": seed,
                    "shots": SHOTS,
                    "k": K,
                    "L": L,
                    "original_qubits": circuit.num_qubits,
                    "obfuscated_qubits": encrypted.qc.num_qubits,
                    "encryption_time_ms": encryption_time * 1000,
                    "recovery_time_ms": recovery_time * 1000,
                    "tvd_recovery": recovery_tvd,
                    "tvd_sampling_baseline": baseline_tvd,
                    "excess_recovery_tvd": recovery_tvd - baseline_tvd,
                    "original_unique_outcomes": len(original_counts),
                    "obfuscated_unique_outcomes": len(encrypted_counts),
                    "recovered_unique_outcomes": len(recovered_counts),
                    "compiled_original_gates": original_gates,
                    "compiled_obfuscated_gates": encrypted_gates,
                    "compiled_gate_overhead": encrypted_gates - original_gates,
                    "compiled_original_depth": original_depth,
                    "compiled_obfuscated_depth": encrypted_depth,
                    "compiled_depth_overhead": encrypted_depth - original_depth,
                    "compiled_original_cx": original_cx,
                    "compiled_obfuscated_cx": encrypted_cx,
                    "compiled_cx_overhead": encrypted_cx - original_cx,
                }
            )

            print(
                f"{benchmark:10} | "
                f"Seed: {seed} | "
                f"Encryption: {encryption_time * 1000:.3f} ms | "
                f"Recovery: {recovery_time * 1000:.3f} ms | "
                f"TVD: {recovery_tvd:.4f} | "
                f"Baseline: {baseline_tvd:.4f} | "
                f"Gate overhead: {encrypted_gates - original_gates}",
                flush=True,
            )

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("x", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=results[0].keys(),
        )

        writer.writeheader()
        writer.writerows(results)

    print(f"Saved {len(results)} rows to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
