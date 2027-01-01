"""
Lightweight S3 / Cloudflare R2 artifact synchronization for DuckDB and Parquet files.

Enables stateless API container replicas behind a load balancer by uploading
batch-generated artifacts to object storage and downloading a local read-only
copy atomically on container startup.
"""

import logging
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import DATA_DIR, DB_PATH

logger = logging.getLogger(__name__)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("true", "1", "yes")


def get_storage_config() -> Dict[str, Any]:
    """Return the active S3/R2 storage configuration from environment variables."""
    return {
        "enabled": _env_bool("STORAGE_SYNC_ENABLED", False),
        "endpoint_url": os.getenv("S3_ENDPOINT_URL", "").strip() or None,
        "bucket": os.getenv("S3_BUCKET", "").strip(),
        "prefix": os.getenv("S3_PREFIX", "volvantage").strip("/"),
        "region": os.getenv("S3_REGION", "auto").strip() or None,
    }


def is_sync_enabled() -> bool:
    """Return True only when sync is explicitly enabled and S3_BUCKET is set."""
    cfg = get_storage_config()
    return bool(cfg["enabled"] and cfg["bucket"])


def get_s3_client():
    """Lazily create and return a boto3 S3-compatible client (AWS S3 or Cloudflare R2)."""
    import boto3

    cfg = get_storage_config()
    kwargs: Dict[str, Any] = {}
    if cfg["endpoint_url"]:
        kwargs["endpoint_url"] = cfg["endpoint_url"]
    if cfg["region"]:
        kwargs["region_name"] = cfg["region"]
    return boto3.client("s3", **kwargs)


def _collect_local_artifacts(data_dir: Path, db_path: Optional[Path] = None) -> List[Path]:
    """Collect the DuckDB database file and Parquet files under raw/ and processed/."""
    artifacts: List[Path] = []
    seen = set()

    candidate_db = db_path if db_path is not None else DB_PATH
    if candidate_db.exists() and candidate_db.is_file():
        resolved = candidate_db.resolve()
        try:
            resolved.relative_to(data_dir.resolve())
            artifacts.append(resolved)
            seen.add(resolved)
        except ValueError:
            pass

    for subdir_name in ("raw", "processed"):
        subdir = data_dir / subdir_name
        if not subdir.exists():
            continue
        for path in sorted(subdir.rglob("*.parquet")):
            if path.is_file():
                resolved = path.resolve()
                if resolved not in seen:
                    artifacts.append(resolved)
                    seen.add(resolved)

    return artifacts


def _build_s3_key(prefix: str, rel_path: str) -> str:
    clean_rel = rel_path.replace("\\", "/").lstrip("/")
    return f"{prefix}/{clean_rel}" if prefix else clean_rel


def upload_artifacts(data_dir: Path = DATA_DIR, db_path: Optional[Path] = None) -> Dict[str, Any]:
    """
    Upload the DuckDB database file and Parquet artifacts to the configured S3/R2 bucket.

    Returns a summary dictionary with counts and any error messages.
    """
    if not is_sync_enabled():
        logger.debug("S3/R2 artifact sync is disabled; skipping upload.")
        return {"enabled": False, "uploaded": 0, "skipped": 0, "errors": []}

    cfg = get_storage_config()
    bucket = cfg["bucket"]
    prefix = cfg["prefix"]
    data_root = Path(data_dir).resolve()
    artifacts = _collect_local_artifacts(data_root, db_path=db_path)

    if not artifacts:
        logger.info("No local DuckDB or Parquet artifacts found under %s.", data_root)
        return {"enabled": True, "uploaded": 0, "skipped": 0, "errors": []}

    try:
        client = get_s3_client()
    except Exception as exc:
        msg = f"Failed to initialize S3 client for upload: {exc}"
        logger.error(msg)
        return {"enabled": True, "uploaded": 0, "skipped": len(artifacts), "errors": [msg]}

    uploaded = 0
    skipped = 0
    errors: List[str] = []

    for artifact in artifacts:
        rel_path = artifact.relative_to(data_root).as_posix()
        key = _build_s3_key(prefix, rel_path)
        try:
            client.upload_file(str(artifact), bucket, key)
            uploaded += 1
            logger.info("Uploaded artifact s3://%s/%s", bucket, key)
        except Exception as exc:
            skipped += 1
            msg = f"Failed to upload {rel_path} to s3://{bucket}/{key}: {exc}"
            logger.error(msg)
            errors.append(msg)

    return {"enabled": True, "uploaded": uploaded, "skipped": skipped, "errors": errors}


def download_artifacts(data_dir: Path = DATA_DIR) -> Dict[str, Any]:
    """
    Download DuckDB and Parquet artifacts from the configured S3/R2 bucket.

    Each file is downloaded to a temporary file in its target directory and moved
    into place with os.replace() so readers never observe a partially written file.
    """
    if not is_sync_enabled():
        logger.debug("S3/R2 artifact sync is disabled; skipping download.")
        return {"enabled": False, "downloaded": 0, "skipped": 0, "errors": []}

    cfg = get_storage_config()
    bucket = cfg["bucket"]
    prefix = cfg["prefix"]
    list_prefix = f"{prefix}/" if prefix else ""
    data_root = Path(data_dir).resolve()
    data_root.mkdir(parents=True, exist_ok=True)

    try:
        client = get_s3_client()
    except Exception as exc:
        msg = f"Failed to initialize S3 client for download: {exc}"
        logger.error(msg)
        return {"enabled": True, "downloaded": 0, "skipped": 0, "errors": [msg]}

    downloaded = 0
    skipped = 0
    errors: List[str] = []
    continuation_token: Optional[str] = None

    while True:
        params: Dict[str, Any] = {"Bucket": bucket, "Prefix": list_prefix}
        if continuation_token:
            params["ContinuationToken"] = continuation_token

        try:
            response = client.list_objects_v2(**params)
        except Exception as exc:
            msg = f"Failed to list objects in s3://{bucket}/{list_prefix}: {exc}"
            logger.error(msg)
            errors.append(msg)
            break

        contents = response.get("Contents", []) or []
        for obj in contents:
            key = obj.get("Key", "")
            if not key or key.endswith("/"):
                continue
            if not (key.endswith(".duckdb") or key.endswith(".parquet")):
                skipped += 1
                continue

            rel_key = key[len(list_prefix):] if list_prefix and key.startswith(list_prefix) else key
            target_path = (data_root / rel_key).resolve()
            try:
                target_path.relative_to(data_root)
            except ValueError:
                skipped += 1
                errors.append(f"Refusing unsafe remote object key: {key}")
                continue

            target_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path: Optional[str] = None
            try:
                with tempfile.NamedTemporaryFile(
                    dir=str(target_path.parent),
                    prefix=f".{target_path.name}.",
                    suffix=".tmp",
                    delete=False,
                ) as tmp_file:
                    tmp_path = tmp_file.name

                client.download_file(bucket, key, tmp_path)
                os.replace(tmp_path, target_path)
                tmp_path = None
                downloaded += 1
                logger.info("Downloaded artifact s3://%s/%s -> %s", bucket, key, target_path)
            except Exception as exc:
                skipped += 1
                msg = f"Failed to download s3://{bucket}/{key}: {exc}"
                logger.error(msg)
                errors.append(msg)
            finally:
                if tmp_path and os.path.exists(tmp_path):
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass

        if response.get("IsTruncated"):
            continuation_token = response.get("NextContinuationToken")
            if not continuation_token:
                break
        else:
            break

    return {"enabled": True, "downloaded": downloaded, "skipped": skipped, "errors": errors}
