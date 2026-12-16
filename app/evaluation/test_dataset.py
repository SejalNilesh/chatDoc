"""Tests for evaluation dataset validation."""
import json
import pytest
from app.evaluation.runner import load_dataset

def test_load_dataset_valid_jsonl(tmp_path):
    path = tmp_path / "golden.jsonl"
    row = {"file_hash":"abc123","question":"What is the finding?","reference":"A verified finding."}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert load_dataset(path) == [row]

def test_load_dataset_rejects_missing_fields(tmp_path):
    path = tmp_path / "invalid.jsonl"
    path.write_text('{"file_hash":"abc123"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="missing required fields"):
        load_dataset(path)

def test_load_dataset_rejects_empty_dataset(tmp_path):
    path = tmp_path / "empty.jsonl"
    path.write_text("\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        load_dataset(path)