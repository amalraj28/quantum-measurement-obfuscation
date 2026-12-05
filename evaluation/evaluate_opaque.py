import csv
from pathlib import Path
from qiskit import transpile
from qiskit_aer import AerSimulator

from circuits.generate_circuits import generate_circuits
from baselines.opaque import opaque_encrypt, opaque_decrypt
from evaluation.metrics import (
    calculate_tvd,
    shannon_entropy_from_counts,
    min_entropy_from_counts,
)
from attacks.black_box_attack import recover_probability_spectrum
from evaluation.evaluation_utils import run_circuit, gate_count


NUM_TRIALS = 10
BENCHMARK = None
OUTPUT_FILE = Path(__file__).resolve().parents[1] / "results" / "reproduced" / "opaque_results.csv"

BASE_SEED = 2027
SHOTS = 4096

BASIS_GATES = ["rz", "sx", "x", "cx"]
OPTIMIZATION_LEVEL = 3


def main():
    simulator = AerSimulator()
    circuits = generate_circuits(output_dir=None)

    results = []

    for benchmark, circuit in circuits.items():

        if BENCHMARK is not None and benchmark != BENCHMARK:
            continue

        for trial in range(NUM_TRIALS):

            seed = BASE_SEED + trial

            encrypted, key = opaque_encrypt(
                circuit.copy(),
                seed=seed,
            )

            original_compiled = transpile(
                circuit,
                basis_gates=BASIS_GATES,
                optimization_level=OPTIMIZATION_LEVEL,
                seed_transpiler=seed,
            )

            encrypted_compiled = transpile(
                encrypted,
                basis_gates=BASIS_GATES,
                optimization_level=OPTIMIZATION_LEVEL,
                seed_transpiler=seed,
            )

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

            recovered_counts = opaque_decrypt(
                encrypted_counts,
                key,
            )

            obfuscation_tvd = calculate_tvd(
                recovered_counts,
                encrypted_counts,
            )

            recovery_tvd = calculate_tvd(
                original_counts,
                recovered_counts,
            )

            baseline_tvd = calculate_tvd(
                original_counts,
                baseline_counts,
            )

            original_spectrum = recover_probability_spectrum(
                original_counts, 0
            )

            recovered_spectrum = recover_probability_spectrum(
                encrypted_counts, 0
            )

            spectrum_tvd = 0.5 * sum(
                abs(a - b)
                for a, b in zip(
                    original_spectrum,
                    recovered_spectrum,
                )
            )

            results.append({
                "benchmark": benchmark,
                "seed": seed,
                "shots": SHOTS,
                "k": 0,
                "L": gate_count(encrypted) - gate_count(circuit),
                "tvd_augmentation": 0.0,
                "tvd_obfuscation": obfuscation_tvd,
                "tvd_redistribution": obfuscation_tvd,
                "tvd_recovery": recovery_tvd,
                "tvd_sampling_baseline": baseline_tvd,

                "shannon_gain": (
                    shannon_entropy_from_counts(encrypted_counts)
                    - shannon_entropy_from_counts(recovered_counts)
                ),

                "min_entropy_gain": (
                    min_entropy_from_counts(encrypted_counts)
                    - min_entropy_from_counts(recovered_counts)
                ),

                "spectrum_tvd": spectrum_tvd,

                "original_qubits": circuit.num_qubits,
                "obfuscated_qubits": encrypted.num_qubits,

                "original_gates": gate_count(circuit),
                "obfuscated_gates": gate_count(encrypted),

                "original_depth": circuit.depth(),
                "obfuscated_depth": encrypted.depth(),

                "compiled_original_gates": gate_count(
                    original_compiled
                ),

                "compiled_obfuscated_gates": gate_count(
                    encrypted_compiled
                ),

                "compiled_original_depth": original_compiled.depth(),
                "compiled_obfuscated_depth": encrypted_compiled.depth(),

                "compiled_original_cx": original_compiled.count_ops().get(
                    "cx", 0
                ),

                "compiled_obfuscated_cx": encrypted_compiled.count_ops().get(
                    "cx", 0
                ),
            })

            print(
                f"{benchmark} | "
                f"seed={seed} | "
                f"obfuscation={obfuscation_tvd:.4f} | "
                f"recovery={recovery_tvd:.4f} | "
                f"spectrum={spectrum_tvd:.4f}",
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
