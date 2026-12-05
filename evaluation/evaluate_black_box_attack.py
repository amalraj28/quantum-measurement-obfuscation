import csv
from pathlib import Path
from qiskit_aer import AerSimulator
from obfuscation import QCircuit
from circuits.generate_circuits import generate_circuits
from attacks.black_box_attack import recover_probability_spectrum
from evaluation.evaluation_utils import run_circuit

NUM_TRIALS = 10
BENCHMARK = None
OUTPUT_FILE = Path(__file__).resolve().parents[1] / "results" / "reproduced" / "black_box_results.csv"

BASE_SEED = 2027
SHOTS = 4096

AUXILIARY_COUNTS = (1, 2, 3)
ENCRYPTOR_COUNTS = (5, 10, 20, 30)

PROBABILITY_ZERO = 0.5
DERIVED_POOL_PROBABILITY = 0.7


def calculate_spectrum_tvd(spectrum_a, spectrum_b):
    assert len(spectrum_a) == len(spectrum_b)

    return 0.5 * sum(abs(a - b) for a, b in zip(spectrum_a, spectrum_b))


def main():
    simulator = AerSimulator()
    circuits = generate_circuits(output_dir=None)
    results = []

    for benchmark, circuit in circuits.items():

        if BENCHMARK is not None and benchmark != BENCHMARK:
            continue

        for trial in range(NUM_TRIALS):

            seed = BASE_SEED + trial

            original_counts = run_circuit(
                circuit,
                simulator,
                seed,
                shots=SHOTS,
            )

            baseline_counts = run_circuit(
                circuit,
                simulator,
                seed + 10000,
                shots=SHOTS,
            )

            original_spectrum = recover_probability_spectrum(original_counts, 0)

            baseline_spectrum = recover_probability_spectrum(baseline_counts, 0)

            baseline_tvd = calculate_spectrum_tvd(
                original_spectrum,
                baseline_spectrum,
            )

            for k in AUXILIARY_COUNTS:
                for L in ENCRYPTOR_COUNTS:

                    encrypted, _ = QCircuit(circuit.copy()).encrypt(
                        num_encryptor_gates=L,
                        num_additional_qubits=k,
                        probability_zero=PROBABILITY_ZERO,
                        derived_pool_probability=DERIVED_POOL_PROBABILITY,
                        seed=seed,
                    )

                    encrypted_counts = run_circuit(
                        encrypted.qc,
                        simulator,
                        seed + 20000,
                        shots=SHOTS,
                    )

                    # Adversary receives only counts and k.
                    recovered_spectrum = recover_probability_spectrum(
                        encrypted_counts, k
                    )

                    spectrum_tvd = calculate_spectrum_tvd(
                        original_spectrum,
                        recovered_spectrum,
                    )

                    results.append(
                        {
                            "benchmark": benchmark,
                            "seed": seed,
                            "k": k,
                            "L": L,
                            "shots": SHOTS,
                            "spectrum_tvd": spectrum_tvd,
                            "sampling_baseline_tvd": baseline_tvd,
                            "original_max_probability": max(original_spectrum),
                            "recovered_max_probability": max(recovered_spectrum),
                        }
                    )

                    print(
                        f"{benchmark} | "
                        f"seed={seed} | "
                        f"k={k} | L={L} | "
                        f"spectrum_tvd={spectrum_tvd:.4f} | "
                        f"baseline={baseline_tvd:.4f}",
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
