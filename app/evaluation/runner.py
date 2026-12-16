"""Run offline RAGAS evaluation against the existing DocMind pipeline.

The evaluator deliberately creates a fresh conversational chain for each row so
conversation history from one benchmark question cannot leak into another.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from datasets import Dataset
from ragas import evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
from ragas.metrics import answer_relevancy, context_precision, context_recall, faithfulness

from app.core.config import Settings
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.retrieval_service import RetrievalService

logger = logging.getLogger(__name__)

REQUIRED_FIELDS = {"file_hash", "question", "reference"}


def load_dataset(path: Path) -> list[dict[str, str]]:
    """Load and validate a JSONL golden dataset.

    Each line must contain file_hash, question, and reference. The reference
    answer must be written or reviewed by a human; do not use model output as
    ground truth without human verification.
    """
    if not path.exists():
        raise FileNotFoundError(
            f"Evaluation dataset not found: {path}. See benchmarks/README.md."
        )

    rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8") as file:
        for line_number, raw_line in enumerate(file, start=1):
            if not raw_line.strip():
                continue
            try:
                row = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON on line {line_number}: {exc.msg}"
                ) from exc

            missing = REQUIRED_FIELDS - row.keys()
            if missing:
                raise ValueError(
                    f"Line {line_number} is missing fields: {', '.join(sorted(missing))}"
                )

            normalized = {key: str(row[key]).strip() for key in REQUIRED_FIELDS}
            if any(not value for value in normalized.values()):
                raise ValueError(f"Line {line_number} contains an empty required value.")
            rows.append(normalized)

    if not rows:
        raise ValueError(f"Evaluation dataset is empty: {path}")
    return rows


def build_evaluation_samples(
    rows: list[dict[str, str]], retrieval_service: RetrievalService
) -> list[dict[str, Any]]:
    """Execute one isolated RAG query per row and retain full retrieved contexts."""
    samples: list[dict[str, Any]] = []

    for index, row in enumerate(rows, start=1):
        logger.info("Running benchmark question %d/%d", index, len(rows))

        # A new chain means a new ConversationBufferMemory for every test case.
        vectorstore = retrieval_service._load_vectorstore(row["file_hash"])
        chain = retrieval_service._create_chain(vectorstore)
        response = chain.invoke({"question": row["question"]})

        source_documents = response.get("source_documents") or []
        contexts = [
            document.page_content
            for document in source_documents
            if getattr(document, "page_content", "").strip()
        ]

        if not contexts:
            logger.warning(
                "No contexts retrieved for benchmark question %d (file_hash=%s)",
                index,
                row["file_hash"],
            )

        samples.append(
            {
                "user_input": row["question"],
                "retrieved_contexts": contexts,
                "response": response.get("answer", ""),
                "reference": row["reference"],
            }
        )

    return samples


def run_evaluation(
    dataset_path: Path,
    output_dir: Path,
    settings: Settings | None = None,
) -> Path:
    """Run RAGAS and write timestamped CSV and JSON reports.

    Uses the configured Groq model as the initial judge and the same embedding
    model used by DocMind. LLM-as-a-judge scores are estimates and should be
    calibrated against manually reviewed examples.
    """
    settings = settings or Settings()
    output_dir.mkdir(parents=True, exist_ok=True)

    embedding_service = EmbeddingService(settings)
    llm_service = LLMService(settings)
    retrieval_service = RetrievalService(settings, embedding_service, llm_service)

    rows = load_dataset(dataset_path)
    samples = build_evaluation_samples(rows, retrieval_service)

    ragas_dataset = Dataset.from_list(samples)
    evaluator_llm = LangchainLLMWrapper(llm_service.get_chat_model())
    evaluator_embeddings = LangchainEmbeddingsWrapper(
        embedding_service.get_embeddings()
    )

    result = evaluate(
        dataset=ragas_dataset,
        metrics=[faithfulness, answer_relevancy, context_precision, context_recall],
        llm=evaluator_llm,
        embeddings=evaluator_embeddings,
    )

    report = result.to_pandas()
    from datetime import datetime, timezone

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    csv_path = output_dir / f"ragas-{run_id}.csv"
    json_path = output_dir / f"ragas-{run_id}.json"

    report.to_csv(csv_path, index=False)
    json_path.write_text(
        report.to_json(orient="records", indent=2), encoding="utf-8"
    )

    logger.info("RAGAS report saved: %s", csv_path)
    logger.info("RAGAS report saved: %s", json_path)
    return json_path
