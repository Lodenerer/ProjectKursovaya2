import time
import uuid
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import Depends, FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

import config
from detectors import MediaDetectors
from policy import evaluate_policy
from security import (
    append_audit_log,
    compute_audit_stats,
    compute_sha256,
    detect_media_type,
    read_audit_logs,
    validate_file_size,
    verify_api_key,
)

app = FastAPI(
    title="Synthetic Content Detection Agent",
    version="2.1.0",
    description="Универсальный шлюз обнаружения синтетического контента (фото, аудио, видео).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key"],
)

detectors = MediaDetectors()
INDEX_FILE = Path(__file__).resolve().parent / "index.html"


@app.get("/", include_in_schema=False)
def serve_ui():
    return FileResponse(INDEX_FILE)


@app.get("/api/v1/health")
def health():
    return {
        "status": "ok",
        "version": app.version,
        "models": {
            "image_ai": config.MODEL_AI_IMAGE,
            "face_deepfake": config.MODEL_DEEPFAKE_FACE,
            "audio_spoof": config.MODEL_AUDIO_SPOOF,
        },
    }


@app.post("/api/v1/inspect", dependencies=[Depends(verify_api_key)])
async def inspect_media(
    file: UploadFile = File(...),
    source: Optional[str] = Form(default="api_client"),
):
    started = time.perf_counter()
    raw_bytes = await file.read()
    validate_file_size(raw_bytes)

    media_type = detect_media_type(file.filename or "", file.content_type)
    file_hash = compute_sha256(raw_bytes)
    suffix = Path(file.filename or "").suffix.lower() or (
        ".jpg" if media_type == "image" else ".wav" if media_type == "audio" else ".mp4"
    )

    if media_type == "image":
        analysis = detectors.analyze_image_bytes(raw_bytes)
    elif media_type == "audio":
        analysis = detectors.analyze_audio_bytes(raw_bytes, suffix=suffix)
    else:
        analysis = detectors.analyze_video_bytes(raw_bytes, suffix=suffix)

    risk_score, action, reason = evaluate_policy(analysis["scores"])
    processing_ms = round((time.perf_counter() - started) * 1000.0, 1)
    event_id = uuid.uuid4().hex[:12]

    result = {
        "event_id": event_id,
        "source": source,
        "filename": file.filename,
        "media_type": media_type,
        "sha256": file_hash,
        "size_bytes": len(raw_bytes),
        "risk_score": risk_score,
        "action": action,
        "reason": reason,
        "scores": analysis["scores"],
        "details": analysis["details"],
        "processing_ms": processing_ms,
    }

    append_audit_log(
        {
            "event_id": event_id,
            "source": source,
            "media_type": media_type,
            "sha256": file_hash,
            "risk_score": risk_score,
            "action": action,
            "reason": reason,
            "processing_ms": processing_ms,
        }
    )

    return result


@app.get("/api/v1/logs", dependencies=[Depends(verify_api_key)])
def get_logs(limit: int = 50):
    return {"logs": read_audit_logs(limit=limit)}


@app.get("/api/v1/stats", dependencies=[Depends(verify_api_key)])
def get_stats():
    return compute_audit_stats()


if __name__ == "__main__":
    uvicorn.run("main:app", host=config.HOST, port=config.PORT, reload=False)