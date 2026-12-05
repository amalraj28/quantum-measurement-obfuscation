import random

from qiskit import QuantumCircuit


def qmaskcut_encrypt(
    circuit: QuantumCircuit,
    num_decoys: int = 2,
    seed: int = 2027,
):

    rng = random.Random(seed)

    n = circuit.num_qubits
    m = circuit.num_clbits

    total_qubits = n + num_decoys

    # Randomly interleave computational and decoy qubits.
    decoys = sorted(
        rng.sample(range(total_qubits), num_decoys)
    )

    data_qubits = [
        q for q in range(total_qubits)
        if q not in decoys
    ]

    encrypted = QuantumCircuit(
        total_qubits,
        m + num_decoys,
        global_phase=circuit.global_phase,
    )

    # Prepare decoys in |1>.
    for decoy in decoys:
        encrypted.x(decoy)

    measurements = []

    # Copy original computation.
    for instruction in circuit.data:

        qubits = [
            data_qubits[circuit.find_bit(q).index]
            for q in instruction.qubits
        ]

        clbits = [
            circuit.find_bit(c).index
            for c in instruction.clbits
        ]

        if instruction.operation.name == "measure":

            measurements.append(
                (qubits[0], clbits[0])
            )

        else:

            encrypted.append(
                instruction.operation.copy(),
                qubits,
                clbits,
            )

    measured_qubits = sorted({
        qubit for qubit, _ in measurements
    })

    # Connect decoys using CZ padlocks.
    for decoy in decoys:

        data_qubit = rng.choice(measured_qubits)

        encrypted.cz(decoy, data_qubit)

    # Random X mask, selecting at least one qubit.
    selected = []

    while not selected:

        selected = [
            qubit for qubit in measured_qubits
            if rng.random() < 0.5
        ]

    for qubit in selected:
        encrypted.x(qubit)

    # Store the affected classical bit positions.
    key = {
        clbit
        for qubit, clbit in measurements
        if qubit in selected
    }

    # Initialize decoys in superposition before measurement.
    for decoy in decoys:
        encrypted.h(decoy)

    # Restore computational measurements.
    for qubit, clbit in measurements:
        encrypted.measure(qubit, clbit)

    # Measure decoys into additional classical bits.
    for index, decoy in enumerate(decoys):

        encrypted.measure(
            decoy,
            m + index,
        )

    return encrypted, key


def qmaskcut_unmask(counts, key):

    unmasked = {}

    for outcome, count in counts.items():

        bits = list(outcome.replace(" ", ""))

        for clbit in key:

            position = len(bits) - clbit - 1

            bits[position] = (
                "1" if bits[position] == "0" else "0"
            )

        decoded = "".join(bits)

        unmasked[decoded] = (
            unmasked.get(decoded, 0) + count
        )

    return unmasked


def qmaskcut_decrypt(
    counts,
    key,
    num_decoys=2,
):

    unmasked = qmaskcut_unmask(counts, key)

    recovered = {}

    for outcome, count in unmasked.items():

        # Decoy classical bits occupy the leftmost positions.
        decoded = outcome[num_decoys:]

        recovered[decoded] = (
            recovered.get(decoded, 0) + count
        )

    return recovered
