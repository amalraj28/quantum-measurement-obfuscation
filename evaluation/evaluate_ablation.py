import csv
from pathlib import Path
from collections import defaultdict

from qiskit import transpile
from qiskit_aer import AerSimulator

from circuits.generate_circuits import generate_circuits
from evaluation.metrics import (
    calculate_tvd,
    min_entropy,
    normalize_counts,
    shannon_entropy,
)
from obfuscation import QCircuit

# Change these constants to configure the experiment.
NUM_TRIALS = 10
SHOTS = 4096
BENCHMARK = None  # Set to None to evaluate all benchmarks.
OUTPUT_FILE = Path(__file__).resolve().parents[1] / "results" / "reproduced" / "ablation_results.csv"
BASE_SEED = 2027
PROBABILITY_ZERO = 0.5
DERIVED_POOL_PROBABILITY = 0.7
BASIS_GATES = ["rz", "sx", "x", "cx"]
OPTIMIZATION_LEVEL = 3
AUXILIARY_COUNTS = (0, 1, 2, 3)
ENCRYPTOR_COUNTS = (0, 5, 10, 20, 30)


def configuration_name(k, L):
    if k == 0 and L == 0:
        return "original"
    if L == 0:
        return "auxiliary_only"
    if k == 0:
        return "encryptor_only"
    return "proposed"


def clean_counts(counts):
    return {str(outcome).replace(" ", ""): count for outcome, count in counts.items()}


def get_augmented_and_padded_counts(encrypted, key, counts):
    """Undo the permutation, then zero auxiliary bits in the same samples."""
    augmented = defaultdict(int)
    padded = defaultdict(int)
    for outcome, count in counts.items():
        corrected, auxiliary_positions = encrypted.decrypt_with_auxiliaries(
            key, outcome
        )
        augmented[corrected] += count
        zero_padded = "".join(
            "0" if i in auxiliary_positions else bit for i, bit in enumerate(corrected)
        )
        padded[zero_padded] += count
    return dict(augmented), dict(padded)


def entropies(counts):
    probabilities = normalize_counts(counts)
    return shannon_entropy(probabilities), min_entropy(probabilities)


def is_quantum_operation(instruction):
    return instruction.operation.name not in {"measure", "barrier"}


def resources(circuit, prefix):
    """Count non-measurement operations and depth, including two-qubit cost."""
    instructions = [inst for inst in circuit.data if is_quantum_operation(inst)]
    return {
        f"{prefix}_qubits": circuit.num_qubits,
        f"{prefix}_gates": len(instructions),
        f"{prefix}_depth": circuit.depth(filter_function=is_quantum_operation),
        f"{prefix}_two_qubit_gates": sum(
            len(inst.qubits) == 2 for inst in instructions
        ),
        f"{prefix}_cx": sum(inst.operation.name == "cx" for inst in instructions),
    }


def client_compile(circuit, seed):
    # No coupling map: this measures basis-decomposition and optimization cost,
    # not hardware routing overhead.
    return transpile(
        circuit,
        basis_gates=BASIS_GATES,
        optimization_level=OPTIMIZATION_LEVEL,
        seed_transpiler=seed,
    )


def run_counts(simulator, simulation_circuit, shots, seed):
    return clean_counts(
        simulator.run(
            simulation_circuit,
            shots=shots,
            seed_simulator=seed,
        )
        .result()
        .get_counts()
    )


def evaluate(circuits):
    simulator = AerSimulator()
    rows = []
    configurations = [(k, 0) for k in AUXILIARY_COUNTS]
    for k in AUXILIARY_COUNTS:
        for L in ENCRYPTOR_COUNTS:
            if L != 0:
                configurations.append((k, L))
    for benchmark, circuit in circuits.items():
        original_resources = resources(circuit, "original")
        for trial in range(NUM_TRIALS):
            seed = BASE_SEED + trial
            compiled_original = client_compile(circuit, seed)
            compiled_original_resources = resources(
                compiled_original, "compiled_original"
            )
            original_sim = transpile(compiled_original, simulator, seed_transpiler=seed)

            # Separate RNG streams for reference, sampling control, and treatment.
            original_counts = run_counts(simulator, original_sim, SHOTS, seed)
            baseline_counts = run_counts(simulator, original_sim, SHOTS, seed + 100_000)
            sampling_tvd = calculate_tvd(original_counts, baseline_counts)
            original_h, original_hmin = entropies(original_counts)

            for config_index, (k, L) in enumerate(configurations):
                if k == 0 and L == 0:
                    # True untreated control: no wrapper transformations.
                    obfuscated = circuit
                    compiled_obfuscated = compiled_original
                    counts = baseline_counts
                    augmented = padded = recovered = counts
                else:
                    encrypted, key = QCircuit(circuit.copy()).encrypt(
                        num_encryptor_gates=L,
                        num_additional_qubits=k,
                        probability_zero=PROBABILITY_ZERO,
                        derived_pool_probability=DERIVED_POOL_PROBABILITY,
                        seed=seed,
                    )
                    gate_key = key.split(":", 1)[1]
                    assert (len(gate_key.split("@")) if gate_key else 0) == L
                    obfuscated = encrypted.qc
                    compiled_obfuscated = client_compile(obfuscated, seed)
                    sim_circuit = transpile(
                        compiled_obfuscated, simulator, seed_transpiler=seed
                    )
                    counts = run_counts(
                        simulator,
                        sim_circuit,
                        SHOTS,
                        seed + 200_000 + config_index * 10_000,
                    )
                    augmented, padded = get_augmented_and_padded_counts(
                        encrypted, key, counts
                    )
                    recovered = encrypted.decrypt(key, counts)

                assert obfuscated.num_qubits == circuit.num_qubits + k
                assert all(
                    sum(c.values()) == SHOTS
                    for c in (counts, augmented, padded, recovered)
                )
                assert all(len(x) == circuit.num_clbits for x in recovered)
                assert all(len(x) == circuit.num_clbits + k for x in counts)

                h, hmin = entropies(counts)
                recovered_h, recovered_hmin = entropies(recovered)
                augmented_h, augmented_hmin = entropies(augmented)
                # A bijective permutation preserves empirical entropy exactly.
                assert abs(h - augmented_h) < 1e-9
                assert abs(hmin - augmented_hmin) < 1e-9
                row = {
                    "benchmark": benchmark,
                    "seed": seed,
                    "k": k,
                    "L": L,
                    "configuration": configuration_name(k, L),
                    "shots": SHOTS,
                    "probability_zero": PROBABILITY_ZERO,
                    "derived_pool_probability": DERIVED_POOL_PROBABILITY,
                    "tvd_augmentation": calculate_tvd(padded, augmented),
                    "tvd_augmentation_theoretical": 1 - PROBABILITY_ZERO**k,
                    "tvd_obfuscation": calculate_tvd(padded, counts),
                    "tvd_redistribution": calculate_tvd(augmented, counts),
                    "tvd_recovery": calculate_tvd(original_counts, recovered),
                    "tvd_sampling_baseline": sampling_tvd,
                    "original_shannon": original_h,
                    "original_min_entropy": original_hmin,
                    "obfuscated_shannon": h,
                    "obfuscated_min_entropy": hmin,
                    "shannon_gain": h - recovered_h,
                    "min_entropy_gain": hmin - recovered_hmin,
                    "shannon_gain_vs_reference": h - original_h,
                    "min_entropy_gain_vs_reference": hmin - original_hmin,
                    **original_resources,
                    **resources(obfuscated, "obfuscated"),
                    **compiled_original_resources,
                    **resources(compiled_obfuscated, "compiled_obfuscated"),
                }
                if L == 0:
                    assert row["tvd_redistribution"] == 0.0
                if k == 0:
                    assert row["tvd_augmentation"] == 0.0
                rows.append(row)
                print(
                    f"{benchmark} | seed={seed} | k={k} | L={L} | "
                    f"obfuscation={row['tvd_obfuscation']:.4f} | "
                    f"recovery={row['tvd_recovery']:.4f}",
                    flush=True,
                )
    return rows


def main():
    circuits = generate_circuits(output_dir=None)
    if BENCHMARK is not None:
        circuits = {BENCHMARK: circuits[BENCHMARK]}

    rows = evaluate(circuits)

    # Exclusive creation avoids overwriting previous experimental results.
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print(f"Saved {len(rows)} rows to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
