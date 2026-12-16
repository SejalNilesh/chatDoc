"""Offline RAGAS evaluation for DocMind using the current collections API."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any

from openai import AsyncOpenAI
from ragas.embeddings import HuggingFaceEmbeddings
from ragas.llms import llm_factory
from ragas.metrics.collections import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

from app.core.config import Settings
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.retrieval_service import RetrievalService

logger = logging.getLogger(__name__)
REQUIRED_FIELDS = {"file_hash", "question", "reference"}


def load_dataset(path: Path) -> list[dict[str, str]]:
    """Load JSONL rows with human-verified reference answers."""
    if not path.is_file():
        raise FileNotFoundError(f"Dataset not found: {path}")

    rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_number}: {exc.msg}") from exc
            missing = REQUIRED_FIELDS - item.keys()
            if missing:
                raise ValueError(f"Line {line_number} missing required fields: {sorted(missing)}")
            row = {key: str(item[key]).strip() for key in REQUIRED_FIELDS}
            if any(not value for value in row.values()):
                raise ValueError(f"Line {line_number} has an empty required field.")
            rows.append(row)

    if not rows:
        raise ValueError("The evaluation dataset contains no questions.")
    return rows


def collect_samples(
    rows: list[dict[str, str]], retrieval_service: RetrievalService
) -> list[dict[str, Any]]:
    """Run each question with fresh memory and retain full retrieved contexts."""
    samples: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=1):
        logger.info("Running RAG benchmark sample %d/%d", index, len(rows))
        output = retrieval_service.ask_for_evaluation(
            file_hash=row["file_hash"], query=row["question"]
        )
        samples.append(
            {
                "user_input": row["question"],
                "response": output["answer"],
                "retrieved_contexts": output["contexts"],
                "reference": row["reference"],
                "file_hash": row["file_hash"],
                "sources": [source.model_dump() for source in output["sources"]],
            }
        )
    return samples


def _build_judge(settings: Settings):
    """Use the configured Groq model through its OpenAI-compatible API."""
    if not settings.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is required to run RAGAS evaluation.")
    client = AsyncOpenAI(
        api_key=settings.GROQ_API_KEY,
        base_url="https://api.groq.com/openai/v1",
        timeout=90.0,
        max_retries=2,
    )
    return llm_factory(
        model=settings.GROQ_MODEL,
        provider="openai",
        client=client,
    )


def _score_sample(sample: dict[str, Any], metrics: dict[str, Any]) -> dict[str, Any]:
    """Score one sample and retain metric-specific failures for diagnosis."""
    scores: dict[str, Any] = {}
    metric_inputs = {
        "user_input": sample["user_input"],
        "response": sample["response"],
        "retrieved_contexts": sample["retrieved_contexts"],
        "reference": sample["reference"],
    }
    for name, metric in metrics.items():
        try:
            result = metric.score(**metric_inputs)
            scores[name] = float(result.value)
        except Exception as exc:  # keep other metric results for this sample
            logger.exception("Metric %s failed for question: %s", name, sample["user_input"])
            scores[name] = None
            scores[f"{name}_error"] = f"{type(exc).__name__}: {exc}"
    return scores


def run_evaluation(
    dataset_path: Path, output_dir: Path, settings: Settings | None = None
) -> Path:
    """Run four core RAGAS metrics and write timestamped JSON and CSV reports."""
    settings = settings or Settings()
    output_dir.mkdir(parents=True, exist_ok=True)

    embedding_service = EmbeddingService(settings)
    llm_service = LLMService(settings)
    retrieval_service = RetrievalService(settings, embedding_service, llm_service)
    rows = load_dataset(dataset_path)
    samples = collect_samples(rows, retrieval_service)

    judge = _build_judge(settings)
    # Use the same embedding model as retrieval, but RAGAS native provider API.
    judge_embeddings = HuggingFaceEmbeddings(model=settings.EMBEDDING_MODEL)
    metrics = {
        "faithfulness": Faithfulness(llm=judge),
        "answer_relevancy": AnswerRelevancy(llm=judge, embeddings=judge_embeddings),
        "context_precision": ContextPrecision(llm=judge),
        "context_recall": ContextRecall(llm=judge),
    }

    results: list[dict[str, Any]] = []
    for index, sample in enumerate(samples, start=1):
        logger.info("Scoring RAGAS metrics for sample %d/%d", index, len(samples))
        results.append({**sample, "scores": _score_sample(sample, metrics)})

    aggregates: dict[str, float | None] = {}
    for name in metrics:
        values = [
            row["scores"].get(name)
            for row in results
            if row["scores"].get(name) is not None
        ]
        aggregates[name] = mean(values) if values else None

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report = {
        "run_id": run_id,
        "ragas_version": "0.4.4",
        "judge_model": settings.GROQ_MODEL,
        "embedding_model": settings.EMBEDDING_MODEL,
        "sample_count": len(results),
        "aggregate_scores": aggregates,
        "results": results,
    }
    json_path = output_dir / f"ragas-{run_id}.json"
    csv_path = output_dir / f"ragas-{run_id}.csv"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    import csv
    metric_names = list(metrics)
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["user_input", "response", *metric_names]
        )
        writer.writeheader()
        for row in results:
            writer.writerow({
                "user_input": row["user_input"],
                "response": row["response"],
                **{name: row["scores"].get(name) for name in metric_names},
            })

    logger.info("RAGAS reports written to %s and %s", json_path, csv_path)
    return json_path
