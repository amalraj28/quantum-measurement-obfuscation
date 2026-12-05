from mqt.bench import BenchmarkLevel, get_benchmark


QUBIT_COUNTS = (8, 12, 16, 20)

BENCHMARKS = {
    "GHZ": "ghz",
    "QFT": "qft",
    "QAOA": "qaoa",
}


def generate_large_circuits():
    circuits = {}

    for n in QUBIT_COUNTS:
        for name, benchmark in BENCHMARKS.items():

            circuits[f"{name}-{n}"] = get_benchmark(
                benchmark=benchmark,
                level=BenchmarkLevel.ALG,
                circuit_size=n,
            )

    return circuits
