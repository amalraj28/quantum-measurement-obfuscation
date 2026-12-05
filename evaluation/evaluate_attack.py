import argparse
import csv
from pathlib import Path
from time import perf_counter

import numpy as np
from qiskit import transpile
from qiskit_aer import AerSimulator

from circuits.generate_circuits import generate_circuits
from evaluation.metrics import calculate_tvd
from obfuscation import QCircuit
from attacks.white_box_attack import (
    generate_candidate_keys,
    identify_candidate_encryptor_sequences,
    rank_attack_candidates,
    recover_candidate_counts,
)

OUTPUT_FILE = Path(__file__).resolve().parents[1] / "results" / "reproduced" / "statistical_attack_results.csv"

BASE_SEED = 2027
NUM_TRIALS = 10
SHOTS = 4096

BASIS_GATES = ["rz", "sx", "x", "cx"]
OPTIMIZATION_LEVEL = 3


def evaluate_structural_attack(circuits):
    for benchmark_id, circuit in circuits.items():
        for k in (1, 2, 3):
            for L in (5, 10, 20, 30):
                for trial in range(NUM_TRIALS):

                    seed = BASE_SEED + trial

                    encrypted, actual_key = QCircuit(circuit.copy()).encrypt(
                        num_encryptor_gates=L,
                        num_additional_qubits=k,
                        probability_zero=0.5,
                        derived_pool_probability=0.7,
                        seed=seed,
                    )

                    sequences = identify_candidate_encryptor_sequences(encrypted.qc)

                    start = perf_counter()

                    candidate_keys = generate_candidate_keys(
                        encrypted.qc,
                        num_auxiliary_qubits=k,
                    )

                    elapsed_ms = (perf_counter() - start) * 1000

                    print(
                        f"{benchmark_id:10} | "
                        f"k: {k} | "
                        f"L: {L:2} | "
                        f"Seed: {seed} | "
                        f"Boundaries: {len(sequences):4} | "
                        f"Candidates: {len(candidate_keys):4} | "
                        f"Actual key found: "
                        f"{actual_key in candidate_keys} | "
                        f"Time: {elapsed_ms:.3f} ms",
                        flush=True,
                    )


def evaluate_adversarial_recovery(
    circuits,
    compile_circuit: bool = True,
    seed: int = BASE_SEED,
):
    rows = []
    simulator = AerSimulator()
    shots = SHOTS
    k = 2
    L = 10

    for benchmark_id, circuit in circuits.items():
        encrypted, actual_key = QCircuit(circuit.copy()).encrypt(
            num_encryptor_gates=L,
            num_additional_qubits=k,
            probability_zero=0.5,
            derived_pool_probability=0.7,
            seed=seed,
        )

        # Compile the original circuit for simulation.
        original_compiled = transpile(
            circuit,
            simulator,
            seed_transpiler=seed,
        )

        # Client-side compilation of the obfuscated circuit.
        if compile_circuit:
            compiled_circuit = transpile(
                encrypted.qc,
                basis_gates=BASIS_GATES,
                optimization_level=OPTIMIZATION_LEVEL,
                seed_transpiler=seed,
            )
        else:
            compiled_circuit = encrypted.qc

        # Original measurement distribution.
        # Accessible only to the evaluator.
        original_counts = (
            simulator.run(
                original_compiled,
                shots=shots,
                seed_simulator=seed,
            )
            .result()
            .get_counts()
        )

        simulation_circuit = transpile(
            compiled_circuit,
            simulator,
            seed_transpiler=seed,
        )

        encrypted_counts = (
            simulator.run(
                simulation_circuit,
                shots=shots,
                seed_simulator=seed,
            )
            .result()
            .get_counts()
        )

        legitimate_recovered_counts = encrypted.decrypt(
            actual_key,
            encrypted_counts,
        )

        legitimate_tvd = calculate_tvd(
            original_counts,
            legitimate_recovered_counts,
        )

        # Execute the white-box attack.
        start = perf_counter()

        ranked_candidates = rank_attack_candidates(
            compiled_circuit,
            encrypted_counts,
            num_auxiliary_qubits=k,
        )

        top_candidate = ranked_candidates[0]

        top_recovered_counts = recover_candidate_counts(
            compiled_circuit,
            encrypted_counts,
            top_candidate["permutation"],
            top_candidate["auxiliary_qubits"],
        )

        elapsed = perf_counter() - start

        # Evaluator-only comparison.
        top_tvd = calculate_tvd(
            original_counts,
            top_recovered_counts,
        )

        minimum_score = top_candidate["score"]

        candidate_tvds = []
        tied_tvds = []

        for candidate in ranked_candidates:

            recovered_counts = recover_candidate_counts(
                compiled_circuit,
                encrypted_counts,
                candidate["permutation"],
                candidate["auxiliary_qubits"],
            )

            tvd = calculate_tvd(
                original_counts,
                recovered_counts,
            )

            candidate_tvds.append(tvd)

            if abs(candidate["score"] - minimum_score) < 1e-10:
                tied_tvds.append(tvd)

        mode = "Compiled" if compile_circuit else "Uncompiled"

        row = {
            "benchmark": benchmark_id,
            "mode": mode,
            "seed": seed,
            "auxiliary_qubits": k,
            "encryptor_gates": L,
            "shots": shots,
            "candidates": len(ranked_candidates),
            "minimum_score": minimum_score,
            "ties": len(tied_tvds),
            "top_tvd": top_tvd,
            "tied_mean_tvd": float(np.mean(tied_tvds)),
            "best_tvd": min(candidate_tvds),
            "legitimate_tvd": legitimate_tvd,
            "attack_seconds": elapsed,
        }
        rows.append(row)
        print(
            f"{benchmark_id:10} | Mode: {mode:10} | Seed: {seed} | "
            f"Candidates: {row['candidates']:4} | Min score: {minimum_score:.4f} | "
            f"Ties: {row['ties']:3} | Top TVD: {top_tvd:.4f} | "
            f"Tied mean TVD: {row['tied_mean_tvd']:.4f} | "
            f"Best TVD: {row['best_tvd']:.4f} | "
            f"Legitimate TVD: {legitimate_tvd:.4f} | Time: {elapsed:.4f} s",
            flush=True,
        )
    return rows


def main():
    parser = argparse.ArgumentParser(description="Evaluate structural or statistical recovery.")
    parser.add_argument(
        "experiment", nargs="?", choices=("structural", "statistical"), default="statistical"
    )
    experiment = parser.parse_args().experiment
    circuits = generate_circuits(output_dir=None)

    if experiment == "structural":
        evaluate_structural_attack(circuits)
        return

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("x", newline="", encoding="utf-8") as handle:
        writer = None

        for trial in range(NUM_TRIALS):
            seed = BASE_SEED + trial

            for compile_circuit in (False, True):
                rows = evaluate_adversarial_recovery(
                    circuits,
                    compile_circuit,
                    seed,
                )

                if writer is None:
                    writer = csv.DictWriter(
                        handle,
                        fieldnames=list(rows[0]),
                    )
                    writer.writeheader()

                writer.writerows(rows)
                handle.flush()


if __name__ == "__main__":
    main()
