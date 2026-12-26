import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pathlib import Path

from fastapi import Header, HTTPException, status

import config


def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    if not config.REQUIRE_API_KEY:
        return
    if not x_api_key or not secrets.compare_digest(x_api_key, config.API_KEY):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недействительный или отсутствующий X-API-Key",
        )


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def detect_media_type(filename: str, content_type: Optional[str] = None) -> str:
    ext = Path(filename or "").suffix.lower()
    for media_type, exts in config.ALLOWED_EXTENSIONS.items():
        if ext in exts:
            return media_type

    if content_type:
        ct = content_type.lower()
        if ct.startswith("image/"):
            return "image"
        if ct.startswith("audio/"):
            return "audio"
        if ct.startswith("video/"):
            return "video"

    raise HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail=f"Неподдерживаемый формат файла: {filename} ({content_type})",
    )


def validate_file_size(data: bytes) -> None:
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Передан пустой файл",
        )
    if len(data) > config.MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Файл превышает лимит {config.MAX_FILE_SIZE_MB} МБ",
        )


def append_audit_log(record: Dict[str, Any]) -> None:
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **record,
    }
    config.AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(config.AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_audit_logs(limit: int = 50) -> List[Dict[str, Any]]:
    if not config.AUDIT_LOG_PATH.exists():
        return []
    lines = config.AUDIT_LOG_PATH.read_text(encoding="utf-8").splitlines()
    selected = lines[-max(1, min(limit, 500)) :]
    records = []
    for line in reversed(selected):
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def compute_audit_stats() -> Dict[str, Any]:
    records = read_audit_logs(limit=500)
    total = len(records)
    by_action = {"ALLOW": 0, "FLAG": 0, "BLOCK": 0}
    by_type = {"image": 0, "audio": 0, "video": 0}
    total_ms = 0.0

    for r in records:
        action = r.get("action", "ALLOW")
        if action in by_action:
            by_action[action] += 1
        mtype = r.get("media_type")
        if mtype in by_type:
            by_type[mtype] += 1
        total_ms += float(r.get("processing_ms", 0.0))

    avg_ms = round(total_ms / total, 1) if total else 0.0
    return {
        "total_inspected": total,
        "by_action": by_action,
        "by_media_type": by_type,
        "avg_processing_ms": avg_ms,
    }