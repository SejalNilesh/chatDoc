"""Offline RAGAS evaluation for DocMind using the pinned 0.3.9 API."""
from __future__ import annotations
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any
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
        raise ValueError("The evaluation dataset is empty.")
    return rows

def collect_samples(rows: list[dict[str, str]], retrieval_service: RetrievalService) -> list[dict[str, Any]]:
    """Run each question with fresh memory and retain full retrieved contexts."""
    samples: list[dict[str, Any]] = []
    for index, row in enumerate(rows, start=1):
        logger.info("Running benchmark sample %d/%d", index, len(rows))
        output = retrieval_service.ask_for_evaluation(file_hash=row["file_hash"], query=row["question"])
        samples.append({
            "user_input": row["question"],
            "response": output["answer"],
            "retrieved_contexts": output["contexts"],
            "reference": row["reference"],
        })
    return samples

def run_evaluation(dataset_path: Path, output_dir: Path, settings: Settings | None = None) -> Path:
    """Run RAGAS metrics and write timestamped JSON and CSV reports."""
    try:
        from datasets import Dataset
        from ragas import evaluate
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from ragas.llms import LangchainLLMWrapper
        from ragas.metrics import answer_relevancy, context_precision, context_recall, faithfulness
    except ImportError as exc:
        raise RuntimeError("Install requirements-evaluation.txt to run RAGAS.") from exc

    settings = settings or Settings()
    output_dir.mkdir(parents=True, exist_ok=True)
    embedding_service = EmbeddingService(settings)
    llm_service = LLMService(settings)
    retrieval_service = RetrievalService(settings, embedding_service, llm_service)
    rows = load_dataset(dataset_path)
    samples = collect_samples(rows, retrieval_service)
    evaluation_dataset = Dataset.from_list(samples)
    judge_llm = LangchainLLMWrapper(llm_service.get_evaluation_model())
    judge_embeddings = LangchainEmbeddingsWrapper(embedding_service.get_embeddings())
    result = evaluate(
        dataset=evaluation_dataset,
        metrics=[faithfulness, answer_relevancy, context_precision, context_recall],
        llm=judge_llm,
        embeddings=judge_embeddings,
        raise_exceptions=False,
        show_progress=True,
    )
    frame = result.to_pandas()
    metric_names = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
    aggregates: dict[str, float | None] = {}
    for name in metric_names:
        if name in frame.columns:
            values = [float(value) for value in frame[name].dropna().tolist()]
            aggregates[name] = mean(values) if values else None
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report = {
        "run_id": run_id,
        "ragas_version": "0.3.9",
        "judge_model": settings.GROQ_MODEL,
        "embedding_model": settings.EMBEDDING_MODEL,
        "sample_count": len(samples),
        "aggregate_scores": aggregates,
        "results": frame.to_dict(orient="records"),
    }
    json_path = output_dir / f"ragas-{run_id}.json"
    csv_path = output_dir / f"ragas-{run_id}.csv"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    frame.to_csv(csv_path, index=False)
    logger.info("RAGAS reports written to %s and %s", json_path, csv_path)
    return json_path