"""Single-command reproducibility runner for Project A and Project B.

Usage:
    python run_all.py
"""

import subprocess
import sys

from project_a.benchmark_a import run as run_benchmark_a
from project_a.benchmark_a import run_fy25_26_migration_check
from project_b.benchmark_b import run as run_benchmark_b


def main() -> int:
    """Run all tests and benchmarks for Project A and Project B."""
    print("=== 1/4 Running pytest (Project A 240 cases + Project B tests) ===")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/", "-v"],
        check=False,
    )
    if proc.returncode != 0:
        return proc.returncode

    print("\n=== 2/4 Running Project A FY 2024-25 Benchmark ===")
    run_benchmark_a(write_results=False)

    print("\n=== 3/4 Running Project A FY 2025-26 Migration & Silent Failure Check ===")
    run_fy25_26_migration_check()

    print("\n=== 4/4 Running Project B Benchmark (12x3 Detectors + Hybrid Pipeline) ===")
    run_benchmark_b(write_results=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
