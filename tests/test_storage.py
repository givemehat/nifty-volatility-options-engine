"""
Unit tests for S3/R2 artifact sync and read-only DuckDB access guard.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.common import db, storage


def test_is_sync_enabled_requires_flag_and_bucket(monkeypatch):
    monkeypatch.delenv("STORAGE_SYNC_ENABLED", raising=False)
    monkeypatch.delenv("S3_BUCKET", raising=False)
    assert storage.is_sync_enabled() is False

    monkeypatch.setenv("STORAGE_SYNC_ENABLED", "true")
    monkeypatch.setenv("S3_BUCKET", "")
    assert storage.is_sync_enabled() is False

    monkeypatch.setenv("STORAGE_SYNC_ENABLED", "false")
    monkeypatch.setenv("S3_BUCKET", "my-bucket")
    assert storage.is_sync_enabled() is False

    monkeypatch.setenv("STORAGE_SYNC_ENABLED", "true")
    monkeypatch.setenv("S3_BUCKET", "my-bucket")
    assert storage.is_sync_enabled() is True


def test_upload_artifacts_noop_when_disabled(monkeypatch, tmp_path):
    monkeypatch.setenv("STORAGE_SYNC_ENABLED", "false")
    result = storage.upload_artifacts(data_dir=tmp_path)
    assert result == {"enabled": False, "uploaded": 0, "skipped": 0, "errors": []}


def test_upload_artifacts_uploads_duckdb_and_parquet(monkeypatch, tmp_path):
    monkeypatch.setenv("STORAGE_SYNC_ENABLED", "true")
    monkeypatch.setenv("S3_BUCKET", "volvantage-bucket")
    monkeypatch.setenv("S3_PREFIX", "volvantage")

    db_file = tmp_path / "database" / "alphagrey.duckdb"
    db_file.parent.mkdir(parents=True)
    db_file.write_bytes(b"duckdb-content")

    parquet_file = tmp_path / "processed" / "rv_daily.parquet"
    parquet_file.parent.mkdir(parents=True)
    parquet_file.write_bytes(b"parquet-content")

    ignored_file = tmp_path / "processed" / "notes.txt"
    ignored_file.write_text("ignore me")

    mock_client = MagicMock()
    with patch("src.common.storage.get_s3_client", return_value=mock_client):
        result = storage.upload_artifacts(data_dir=tmp_path, db_path=db_file)

    assert result["enabled"] is True
    assert result["uploaded"] == 2
    assert result["skipped"] == 0
    assert result["errors"] == []

    uploaded_keys = {call.args[2] for call in mock_client.upload_file.call_args_list}
    assert uploaded_keys == {
        "volvantage/database/alphagrey.duckdb",
        "volvantage/processed/rv_daily.parquet",
    }


def test_download_artifacts_writes_atomically_and_filters_extensions(monkeypatch, tmp_path):
    monkeypatch.setenv("STORAGE_SYNC_ENABLED", "true")
    monkeypatch.setenv("S3_BUCKET", "volvantage-bucket")
    monkeypatch.setenv("S3_PREFIX", "volvantage")

    mock_client = MagicMock()
    mock_client.list_objects_v2.return_value = {
        "Contents": [
            {"Key": "volvantage/database/alphagrey.duckdb"},
            {"Key": "volvantage/processed/chain.parquet"},
            {"Key": "volvantage/processed/readme.txt"},
        ],
        "IsTruncated": False,
    }

    def fake_download_file(bucket, key, filename):
        assert bucket == "volvantage-bucket"
        assert filename.endswith(".tmp")
        Path(filename).write_bytes(f"data:{key}".encode())

    mock_client.download_file.side_effect = fake_download_file

    with patch("src.common.storage.get_s3_client", return_value=mock_client):
        result = storage.download_artifacts(data_dir=tmp_path)

    assert result["enabled"] is True
    assert result["downloaded"] == 2
    assert result["skipped"] == 1
    assert result["errors"] == []

    db_target = tmp_path / "database" / "alphagrey.duckdb"
    pq_target = tmp_path / "processed" / "chain.parquet"
    assert db_target.read_bytes() == b"data:volvantage/database/alphagrey.duckdb"
    assert pq_target.read_bytes() == b"data:volvantage/processed/chain.parquet"
    # No stray temp files left behind
    assert list(tmp_path.rglob("*.tmp")) == []


def test_download_artifacts_cleans_up_temp_file_on_error(monkeypatch, tmp_path):
    monkeypatch.setenv("STORAGE_SYNC_ENABLED", "true")
    monkeypatch.setenv("S3_BUCKET", "volvantage-bucket")
    monkeypatch.setenv("S3_PREFIX", "volvantage")

    mock_client = MagicMock()
    mock_client.list_objects_v2.return_value = {
        "Contents": [{"Key": "volvantage/database/alphagrey.duckdb"}],
        "IsTruncated": False,
    }
    mock_client.download_file.side_effect = RuntimeError("network timeout")

    with patch("src.common.storage.get_s3_client", return_value=mock_client):
        result = storage.download_artifacts(data_dir=tmp_path)

    assert result["enabled"] is True
    assert result["downloaded"] == 0
    assert result["skipped"] == 1
    assert len(result["errors"]) == 1
    assert list(tmp_path.rglob("*.tmp")) == []


def test_get_connection_blocks_write_when_db_read_only(monkeypatch):
    monkeypatch.setenv("DB_READ_ONLY", "true")
    with pytest.raises(PermissionError, match="DB_READ_ONLY=true"):
        db.get_connection(read_only=False)
