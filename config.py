import os
from pathlib import Path

# === Сервер и аутентификация ===
HOST = os.getenv("AGENT_HOST", "127.0.0.1")
PORT = int(os.getenv("AGENT_PORT", "8000"))

API_KEY = os.getenv("AGENT_API_KEY", "dev-secret-key-2026")
REQUIRE_API_KEY = os.getenv("REQUIRE_API_KEY", "true").lower() == "true"
DEBUG_PREDS = os.getenv("DEBUG_PREDS", "true").lower() == "true"

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "http://127.0.0.1:8000,http://localhost:8000,http://127.0.0.1:5500,http://localhost:3000",
    ).split(",")
    if origin.strip()
]

# === Лимиты и валидация ===
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "50"))
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

ALLOWED_EXTENSIONS = {
    "image": {".jpg", ".jpeg", ".png", ".webp", ".bmp"},
    "audio": {".wav", ".mp3", ".ogg", ".flac", ".m4a"},
    "video": {".mp4", ".avi", ".mov", ".mkv", ".webm"},
}

# === Журнал событий ИБ (без сохранения самого медиаконтента) ===
BASE_DIR = Path(__file__).resolve().parent
AUDIT_LOG_PATH = Path(os.getenv("AUDIT_LOG_PATH", str(BASE_DIR / "audit_log.jsonl")))

# === Модели Hugging Face ===
MODEL_AI_IMAGE = os.getenv("MODEL_AI_IMAGE", "Organika/sdxl-detector")
MODEL_DEEPFAKE_FACE = os.getenv(
    "MODEL_DEEPFAKE_FACE", "prithivMLmods/Deep-Fake-Detector-v2-Model"
)
MODEL_AUDIO_SPOOF = os.getenv(
    "MODEL_AUDIO_SPOOF", "MelodyMachine/Deepfake-audio-detection-V2"
)

# === Параметры детекции и фильтрации лиц ===
FACE_MIN_SIZE = int(os.getenv("FACE_MIN_SIZE", "130"))
FACE_PAD_RATIO = float(os.getenv("FACE_PAD_RATIO", "0.28"))
FACE_MIN_SHARPNESS = float(os.getenv("FACE_MIN_SHARPNESS", "35.0"))
FACE_MAX_COUNT = int(os.getenv("FACE_MAX_COUNT", "5"))

# === Параметры анализа видео ===
VIDEO_SAMPLE_INTERVAL_SEC = float(os.getenv("VIDEO_SAMPLE_INTERVAL_SEC", "1.0"))
VIDEO_MAX_FRAMES = int(os.getenv("VIDEO_MAX_FRAMES", "15"))

# === Пороги политик безопасности (R in [0, 1]) ===
POLICY_FLAG_THRESHOLD = float(os.getenv("POLICY_FLAG_THRESHOLD", "0.62"))
POLICY_BLOCK_THRESHOLD = float(os.getenv("POLICY_BLOCK_THRESHOLD", "0.86"))
POLICY_EXTREME_RISK = float(os.getenv("POLICY_EXTREME_RISK", "0.93"))
POLICY_PROVENANCE_BLOCK = float(os.getenv("POLICY_PROVENANCE_BLOCK", "0.90"))

# Индивидуальные пороги высокой уверенности по модальностям
MODALITY_HIGH_THRESHOLDS = {
    "image_ai": 0.72,
    "face_deepfake": 0.85,
    "audio_spoof": 0.75,
}
FACE_FLAG_THRESHOLD = float(os.getenv("FACE_FLAG_THRESHOLD", "0.80"))
FACE_BLOCK_THRESHOLD = float(os.getenv("FACE_BLOCK_THRESHOLD", "0.90"))

# === Базовые веса модальностей (автоматически нормализуются) ===
MODALITY_WEIGHTS = {
    "image_ai": 0.45,
    "face_deepfake": 0.30,
    "audio_spoof": 0.45,
    "metadata_anomaly": 0.08,
}