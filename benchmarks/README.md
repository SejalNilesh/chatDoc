# DocMind evaluation benchmark

Create `golden_dataset.jsonl` with one JSON object per line:

```json
{"file_hash":"<hash-returned-by-ingestion>","question":"What is the central research question?","reference":"A manually verified answer grounded in the uploaded PDF."}
```

## Dataset rules

- Use a real `file_hash` returned by the ingestion API. The matching FAISS index must exist locally under `FAISS_STORE_DIR` when evaluation runs.
- Write reference answers from the source PDF and manually verify them.
- Include factual, multi-hop, numerical, ambiguous, and unanswerable questions.
- For unanswerable questions, the reference should state that the requested information is absent from the supplied documents.
- Keep private documents and personal information out of the public repository.
- Keep the benchmark stable between experiments; version dataset changes deliberately.

## Run

```bash
pip install -r requirements-evaluation.txt
python -m scripts.run_ragas_eval --dataset benchmarks/golden_dataset.jsonl --output-dir evaluation_results
```

Set `GROQ_API_KEY` and ensure all referenced FAISS indexes are available. The configured Groq model is used as the initial LLM judge; the existing Hugging Face embedding model is used for embedding-based metrics. The runner writes timestamped CSV and JSON reports. LLM-judge scores are estimates, not ground truth; manually review a sample of outputs and calibrate the judge before treating scores as release criteria.
