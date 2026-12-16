"""CLI entry point for DocMind offline RAGAS evaluation."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from app.evaluation.runner import run_evaluation


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate DocMind with RAGAS.")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("benchmarks/golden_dataset.jsonl"),
        help="Path to a manually curated JSONL benchmark dataset.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("evaluation_results"),
        help="Directory for timestamped CSV and JSON reports.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )
    report_path = run_evaluation(args.dataset, args.output_dir)
    print(f"Evaluation completed. Report: {report_path}")


if __name__ == "__main__":
    main()
