import csv
from pathlib import Path
from statistics import mean
from time import perf_counter

from qiskit import transpile
from qiskit_aer import AerSimulator

from circuits.generate_circuits import generate_circuits
from evaluation.metrics import calculate_tvd
from obfuscation import QCircuit
from attacks.white_box_attack import (
    rank_attack_candidates,
    recover_candidate_counts,
)
from evaluation.evaluation_utils import run_circuit

NUM_TRIALS = 10
BENCHMARK = None  # None for all benchmarks
OUTPUT_FILE = Path(__file__).resolve().parents[1] / "results" / "reproduced" / "adversarial_ablation_results.csv"
SHOTS = 4096
BASE_SEED = 2027
PROBABILITY_ZERO = 0.5
DERIVED_POOL_PROBABILITY = 0.7
BASIS_GATES = ["rz", "sx", "x", "cx"]
OPTIMIZATION_LEVEL = 3

CONFIGURATIONS = {
    "auxiliary_only": (2, 0),
    "encryptor_only": (0, 10),
    "proposed": (2, 10),
}


def run_counts(simulator, circuit, seed):
    counts = run_circuit(
        circuit,
        simulator,
        seed,
        shots=SHOTS,
    )

    return {outcome.replace(" ", ""): count for outcome, count in counts.items()}


def evaluate(circuits):
    simulator = AerSimulator()
    rows = []

    for benchmark, circuit in circuits.items():
        for trial in range(NUM_TRIALS):
            seed = BASE_SEED + trial

            # Reference counts are available only to the evaluator.
            original_counts = run_counts(simulator, circuit, seed)
            baseline_counts = run_counts(simulator, circuit, seed + 100_000)
            sampling_tvd = calculate_tvd(original_counts, baseline_counts)

            for configuration, (k, L) in CONFIGURATIONS.items():
                encrypted, key = QCircuit(circuit.copy()).encrypt(
                    num_encryptor_gates=L,
                    num_additional_qubits=k,
                    probability_zero=PROBABILITY_ZERO,
                    derived_pool_probability=DERIVED_POOL_PROBABILITY,
                    seed=seed,
                )

                compiled = transpile(
                    encrypted.qc,
                    basis_gates=BASIS_GATES,
                    optimization_level=OPTIMIZATION_LEVEL,
                    seed_transpiler=seed,
                )

                # Independent sampling stream, shared seed across treatments.
                encrypted_counts = run_counts(simulator, compiled, seed + 200_000)
                legitimate_counts = encrypted.decrypt(key, encrypted_counts)
                legitimate_tvd = calculate_tvd(original_counts, legitimate_counts)

                # Attacker sees the compiled circuit, counts and k, but not L,
                # the original circuit, reference counts or the actual key.
                start = perf_counter()
                candidates = rank_attack_candidates(
                    compiled, encrypted_counts, num_auxiliary_qubits=k
                )
                assert candidates, "No attack candidates found"
                elapsed = perf_counter() - start

                best_score = candidates[0]["score"]
                candidate_tvds = []
                tied_tvds = []

                # Evaluator only: measure the error of every attack hypothesis.
                for candidate in candidates:
                    recovered_counts = recover_candidate_counts(
                        compiled,
                        encrypted_counts,
                        candidate["permutation"],
                        candidate["auxiliary_qubits"],
                    )
                    assert sum(recovered_counts.values()) == SHOTS
                    assert all(
                        len(x) == len(next(iter(original_counts)))
                        for x in recovered_counts
                    )

                    tvd = calculate_tvd(original_counts, recovered_counts)
                    candidate_tvds.append(tvd)

                    if abs(candidate["score"] - best_score) < 1e-10:
                        tied_tvds.append(tvd)

                # Without auxiliaries, independence scoring cannot rank keys.
                if k == 0:
                    assert len(tied_tvds) == len(candidates)

                row = {
                    "benchmark": benchmark,
                    "seed": seed,
                    "configuration": configuration,
                    "k": k,
                    "L": L,
                    "shots": SHOTS,
                    "candidate_count": len(candidates),
                    "minimum_score": best_score,
                    "tie_count": len(tied_tvds),
                    "mean_candidate_tvd": mean(candidate_tvds),
                    "tied_mean_tvd": mean(tied_tvds),
                    "minimum_candidate_tvd": min(candidate_tvds),
                    "legitimate_tvd": legitimate_tvd,
                    "sampling_baseline_tvd": sampling_tvd,
                    "ranking_time_seconds": elapsed,
                }
                rows.append(row)

                print(
                    f"{benchmark} | {configuration} | seed={seed} | "
                    f"candidates={len(candidates)} | ties={len(tied_tvds)} | "
                    f"mean={row['mean_candidate_tvd']:.4f} | "
                    f"tied={row['tied_mean_tvd']:.4f} | "
                    f"minimum={row['minimum_candidate_tvd']:.4f} | "
                    f"legitimate={legitimate_tvd:.4f}",
                    flush=True,
                )

    return rows


def main():
    circuits = generate_circuits(output_dir=None)
    if BENCHMARK is not None:
        circuits = {BENCHMARK: circuits[BENCHMARK]}

    rows = evaluate(circuits)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print(f"Saved {len(rows)} rows to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
