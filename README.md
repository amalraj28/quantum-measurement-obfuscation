# Quantum measurement obfuscation with classical recovery

## Overview

Auxiliary qubits are initialized in superposition to split the probabilities of the original measurement outcomes. Classically reversible quantum gates then redistribute the outcomes. The legitimate user uses the secret key to reverse the gates' effects on the bitstrings and marginalize the auxiliary outcomes. Under ideal execution conditions, recovery uses only classical processing.

## Installation

Use Python 3.14 and uv. The evaluation environment uses Qiskit 2.6.2, Qiskit Aer 0.18.4, MQT Bench 2.4.0, and NumPy 2.5.5.

```bash
uv python install 3.14
uv sync --locked
```

## Quick Start

```bash
uv run python example.py
```

The example builds a Bell circuit and prints the original, obfuscated, and recovered counts, along with the recovery total variation distance (TVD). Given a Qiskit circuit with terminal measurements:

```python
from qiskit_aer import AerSimulator

from evaluation.evaluation_utils import run_circuit
from obfuscation import QCircuit

encrypted, key = QCircuit(circuit).encrypt(
    num_encryptor_gates=10, num_additional_qubits=2, seed=2027
)
counts = run_circuit(encrypted.qc, AerSimulator(), seed=2027)
recovered = encrypted.decrypt(key, counts)
```

## Repository Structure

| Path | Purpose |
|---|---|
| `obfuscation.py` | Circuit obfuscation, key generation and classical recovery |
| `measurement_helper.py` | Terminal measurement and classical bit mappings |
| `example.py` | Example usage of the proposed technique |
| `attacks/` | Black-box and white-box adversarial recovery |
| `baselines/` | OpaQue-inspired and Q-MaskCut-inspired implementations |
| `evaluation/` | Experimental evaluation scripts and metrics |
| `circuits/` | MQT Bench generators and OpenQASM benchmark circuits |
| `tests/` | Correctness and adversarial recovery tests |
| `results/` | Historical experimental results |
| `results/logs/` | Original experimental logs |

## Experimental Reproduction

Run the commands from the repository root. Create the output directory before capturing the structural attack's standard output.

```bash
mkdir -p results/reproduced
```

| Command | Experiment | Records |
|---|---|---:|
| `uv run python -m evaluation.evaluate_ablation` | Parameter sweep, correctness, entropy, and overhead | 2,400 |
| `(set -o noclobber; uv run python -m evaluation.evaluate_attack.py structural > results/reproduced/structural_attack.log)` | Structural white-box evaluation | 1,440 |
| `uv run python -m evaluation.evaluate_attack statistical` | Statistical white-box evaluation, compiled and uncompiled | 240 |
| `uv run python -m evaluation.evaluate_adversarial_ablation.py` | Adversarial comparison of individual components | 360 |
| `uv run python -m evaluation.evaluate_black_box_attack.py` | Black-box probability spectrum estimation | 1,440 |
| `uv run python -m evaluation.evaluate_opaque.py` | OpaQue-inspired baseline | 120 |
| `uv run python -m evaluation.evaluate_qmaskcut.py` | Q-MaskCut-inspired baseline | 120 |
| `uv run python -m evaluation.evaluate_scalability.py` | Scalability at 8, 12, 16, and 20 original qubits | 120 |

Statistical mode is the default for `evaluate_attack.py`. New CSVs are written to `results/reproduced/`, which the CSV-producing scripts create as needed. Move an earlier reproduction file before rerunning its experiment. Historical CSV files are in `results/`.

The evaluations use noiseless Aer and 4,096 shots, with ten trials based on seeds 2027 through 2036. Sampling controls use separate seeded streams. The main evaluation uses equal auxiliary splitting and a 0.7 probability of drawing from the circuit-derived gate pool when eligible gates are available. Client-side compilation uses the basis `rz, sx, x, cx`, optimization level 3, and no coupling map. Aer transpilation is a separate step. Gate counts exclude measurements and barriers.

In the BV ablation, repeated runs with identical seeds can produce different sampled TVD and entropy values. Transpilation for Aer produced different instruction sequences across processes even when the client-compiled circuit was identical. The historical CSV records are preserved.

The statistical white-box evaluation constructs dense operators on the obfuscated circuit. A single complex double-precision operator uses `16 × 4ⁿ` bytes for `n` qubits, and several arrays can coexist during the search. The scalability evaluation uses circuits with up to 22 qubits after auxiliary placement. Simulating the larger circuits and compiling both circuit variants can take substantially longer than the small benchmarks.

## Encryption Key Format

The colon separates the expanded circuit's auxiliary qubit indices from the encryptor operations. The pipe separates auxiliary indices or operands within an operation. Each operation uses a hash between its gate identifier and its operands. The at sign separates operations, which appear in reverse order of application. Either side of the colon can be empty.

| Identifier | Gate | Operand order |
|---:|---|---|
| 0 | X | target |
| 1 | CX | control, target |
| 2 | SWAP | first, second |
| 3 | CCX | first control, second control, target |
| 4 | CSWAP | control, first, second |
| 5 | S | target |

The decoder also accepts identifier 6 for RZ, a diagonal phase gate with one operand. The experimental encryptor uses identifiers 0 through 5. Phase gates leave computational-basis bit values unchanged.

For example, `2:0#1@1#2|0` marks qubit 2 as auxiliary. Recovery first flips the bit for qubit 1, then flips the bit for qubit 0 if the bit for qubit 2 is one, and finally marginalizes the bit for qubit 2. Qubit indices are translated through the obfuscated circuit's terminal measurement map. Keep the key within the trusted environment.

## Correctness Tests

```bash
uv run pytest -v
```

Tests cover exact probabilities and sampled recovery, auxiliary splitting and placement, encryptor gate budgets, partial and reordered measurements, invalid keys, compiled recovery, and structural and statistical white-box helpers.
