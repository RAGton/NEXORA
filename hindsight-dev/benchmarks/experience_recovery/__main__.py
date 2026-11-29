"""Experience-recovery benchmark: does a question about an incident come back whole?

Run it:

    cd hindsight-dev
    uv run python -m benchmarks.experience_recovery run --out benchmarks/results/experience_recovery/local.json

The report it prints compares the two arms over the same corpus:

    uv run python -m benchmarks.experience_recovery report benchmarks/results/experience_recovery/local.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .runner import BenchmarkArtifact, run_benchmark

console = Console()
DEFAULT_RESULTS_DIR = Path(__file__).resolve().parents[1] / "results" / "experience_recovery"

_METRICS = [
    ("recall@1", "Recall@1"),
    ("recall@3", "Recall@3"),
    ("recall@5", "Recall@5"),
    ("precision@3", "Precision@3"),
    ("precision@5", "Precision@5"),
    ("mrr", "MRR"),
    ("ndcg@5", "NDCG@5"),
    ("reconstruction_rate", "Reconstruction"),
    ("ordered_rate", "Order kept"),
    ("events_returned", "Events returned"),
    ("latency_ms_p50", "Latency p50 (ms)"),
    ("latency_ms_p95", "Latency p95 (ms)"),
]


def _render(artifact: BenchmarkArtifact) -> None:
    """Print the two arms side by side."""
    table = Table(title="Experience recovery")
    table.add_column("Metric")
    table.add_column("Baseline (standard recall)")
    table.add_column("Aura (episode recall)")

    for key, label in _METRICS:
        table.add_row(
            label,
            str(artifact.baseline.get(key, "-")),
            str(artifact.aura.get(key, "-")),
        )

    console.print(table)
    console.print(
        f"[dim]corpus: {artifact.corpus_size} incidents x {artifact.events_per_incident} events"
        f" | build: {artifact.build} | bank: {artifact.bank_id}[/dim]"
    )
    for note in artifact.notes:
        console.print(f"[dim]· {note}[/dim]")


def _load(path: Path) -> BenchmarkArtifact:
    return BenchmarkArtifact.model_validate(json.loads(path.read_text()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="build the corpus and measure both arms")
    run.add_argument("--build", default="local", help="label recorded in the artifact")
    run.add_argument("--out", type=Path, default=None, help="where to write the artifact")
    run.add_argument("--keep-bank", action="store_true", help="leave the benchmark bank behind")

    report = sub.add_parser("report", help="re-render a saved artifact")
    report.add_argument("artifact", type=Path)

    args = parser.parse_args()

    if args.command == "run":
        artifact = asyncio.run(run_benchmark(build=args.build, keep_bank=args.keep_bank))
        out = args.out or (DEFAULT_RESULTS_DIR / "local.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(artifact.model_dump_json(indent=2))
        _render(artifact)
        console.print(f"\n[green]artifact written to {out}[/green]")
        return

    _render(_load(args.artifact))


if __name__ == "__main__":
    main()
