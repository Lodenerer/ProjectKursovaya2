import io
import os
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from PIL import ExifTags, Image

import config

AI_METADATA_KEYWORDS = (
    "midjourney",
    "stable diffusion",
    "stablediffusion",
    "dall-e",
    "dalle",
    "comfyui",
    "automatic1111",
    "firefly",
    "flux",
    "imagen",
    "gemini",
    "made with google ai",
    "elevenlabs",
    "suno",
    "ai generated",
    "trainedalgorithmicmedia",
    "synthetic",
)

RAW_BYTE_MARKERS = (
    b"c2pa",
    b"jumb",
    b"trainedalgorithmicmedia",
    b"made with google ai",
    b"google llc",
    b"gemini",
    b"imagen",
    b"midjourney",
    b"stable diffusion",
    b"stablediffusion",
    b"comfyui",
    b"automatic1111",
    b"dall-e",
    b"firefly",
    b"digitalSourceType",
)

FAKE_LABEL_TOKENS = (
    "fake",
    "deepfake",
    "spoof",
    "ai",
    "artificial",
    "synth",
    "generated",
)
REAL_LABEL_TOKENS = (
    "real",
    "authentic",
    "human",
    "bonafide",
    "genuine",
    "realism",
)


def _extract_fake_score(predictions: List[Dict[str, Any]], tag: str = "") -> float:
    if config.DEBUG_PREDS:
        print(f"[DEBUG][{tag}] raw predictions: {predictions}")

    for pred in predictions:
        label = str(pred.get("label", "")).lower()
        if any(tok in label for tok in FAKE_LABEL_TOKENS):
            return float(pred.get("score", 0.0))

    for pred in predictions:
        label = str(pred.get("label", "")).lower()
        if any(tok in label for tok in REAL_LABEL_TOKENS):
            return max(0.0, 1.0 - float(pred.get("score", 0.0)))

    for pred in predictions:
        label = str(pred.get("label", "")).lower()
        if label == "label_1":
            return float(pred.get("score", 0.0))
    return 0.0


def _scan_raw_markers(raw_bytes: bytes) -> List[str]:
    if not raw_bytes:
        return []
    head = raw_bytes[:512_000].lower()
    tail = raw_bytes[-65_536:].lower() if len(raw_bytes) > 512_000 else b""
    blob = head + b" " + tail
    found: List[str] = []
    for marker in RAW_BYTE_MARKERS:
        if marker.lower() in blob:
            decoded = marker.decode("ascii", errors="ignore")
            if decoded not in found:
                found.append(decoded)
    return found


def _crop_face_square(np_rgb: np.ndarray, x: int, y: int, w: int, h: int) -> np.ndarray:
    img_h, img_w = np_rgb.shape[:2]
    side = int(max(w, h) * (1.0 + 2.0 * config.FACE_PAD_RATIO))
    cx = x + w // 2
    cy = y + h // 2

    x1 = max(0, cx - side // 2)
    y1 = max(0, cy - side // 2)
    x2 = min(img_w, cx + side // 2)
    y2 = min(img_h, cy + side // 2)
    return np_rgb[y1:y2, x1:x2]


def _is_sharp_enough(crop_rgb: np.ndarray) -> bool:
    gray = cv2.cvtColor(crop_rgb, cv2.COLOR_RGB2GRAY)
    variance = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return variance >= config.FACE_MIN_SHARPNESS


class MediaDetectors:
    def __init__(self) -> None:
        self._face_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        self._ai_image_pipe = None
        self._deepfake_face_pipe = None
        self._audio_spoof_pipe = None

    def _get_ai_image_pipe(self):
        if self._ai_image_pipe is None:
            from transformers import pipeline

            print(f"[*] Загрузка модели ИИ-изображений: {config.MODEL_AI_IMAGE}")
            self._ai_image_pipe = pipeline(
                "image-classification", model=config.MODEL_AI_IMAGE
            )
        return self._ai_image_pipe

    def _get_deepfake_face_pipe(self):
        if self._deepfake_face_pipe is None:
            from transformers import pipeline

            print(f"[*] Загрузка модели дипфейков лиц: {config.MODEL_DEEPFAKE_FACE}")
            self._deepfake_face_pipe = pipeline(
                "image-classification", model=config.MODEL_DEEPFAKE_FACE
            )
        return self._deepfake_face_pipe

    def _get_audio_spoof_pipe(self):
        if self._audio_spoof_pipe is None:
            from transformers import pipeline

            print(f"[*] Загрузка аудиомодели: {config.MODEL_AUDIO_SPOOF}")
            self._audio_spoof_pipe = pipeline(
                "audio-classification", model=config.MODEL_AUDIO_SPOOF
            )
        return self._audio_spoof_pipe

    def inspect_metadata(
        self, pil_img: Image.Image, raw_bytes: Optional[bytes] = None
    ) -> Dict[str, Any]:
        notes: List[str] = []

        raw_hits = _scan_raw_markers(raw_bytes) if raw_bytes else []
        strong_hits = [
            h for h in raw_hits if h.lower() not in ("jumb", "c2pa", "google llc")
        ]

        raw_info = " ".join(
            f"{k}:{v}"
            for k, v in (pil_img.info or {}).items()
            if isinstance(v, (str, bytes))
        ).lower()

        exif = pil_img.getexif()
        has_camera_make = False
        if exif:
            for tag_id, value in exif.items():
                tag = ExifTags.TAGS.get(tag_id, str(tag_id))
                raw_info += f" {tag.lower()}:{str(value).lower()}"
                if tag in ("Make", "Model"):
                    has_camera_make = True

        exif_hits = [kw for kw in AI_METADATA_KEYWORDS if kw in raw_info]

        if strong_hits or exif_hits:
            all_hits = sorted(set(strong_hits + exif_hits))
            score = 0.95
            notes.append(f"Найдены маркеры ИИ-генерации: {', '.join(all_hits)}")
        elif raw_hits:
            score = 0.55
            notes.append(
                f"Обнаружены метаданные происхождения (нужна проверка): {', '.join(raw_hits)}"
            )
        elif not exif:
            score = 0.15
            notes.append(
                "EXIF-метаданные отсутствуют (возможно, файл прошёл сжатие/мессенджер)"
            )
        elif not has_camera_make:
            score = 0.10
            notes.append("Нет данных камеры (Make/Model)")
        else:
            score = 0.05
            notes.append("Присутствуют стандартные EXIF-данные камеры")

        return {"score": round(score, 4), "notes": notes}

    def analyze_pil_image(self, pil_img: Image.Image) -> Dict[str, Any]:
        rgb_img = pil_img.convert("RGB")
        ai_preds = self._get_ai_image_pipe()(rgb_img)
        image_ai_score = _extract_fake_score(ai_preds, tag="image_ai")

        np_rgb = np.array(rgb_img)
        gray = cv2.cvtColor(np_rgb, cv2.COLOR_RGB2GRAY)
        min_sz = (config.FACE_MIN_SIZE, config.FACE_MIN_SIZE)
        faces = self._face_cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=6, minSize=min_sz
        )

        # Берём самые крупные лица
        faces_sorted = sorted(faces, key=lambda f: f[2] * f[3], reverse=True)
        face_scores: List[float] = []
        skipped_blurry = 0

        for (x, y, w, h) in faces_sorted[: config.FACE_MAX_COUNT]:
            crop_rgb = _crop_face_square(np_rgb, int(x), int(y), int(w), int(h))
            if crop_rgb.size == 0:
                continue
            if not _is_sharp_enough(crop_rgb):
                skipped_blurry += 1
                continue
            df_preds = self._get_deepfake_face_pipe()(Image.fromarray(crop_rgb))
            face_scores.append(_extract_fake_score(df_preds, tag="face_deepfake"))

        face_deepfake_score = (
            float(np.median(face_scores)) if face_scores else None
        )

        return {
            "image_ai": round(image_ai_score, 4),
            "face_deepfake": (
                round(face_deepfake_score, 4)
                if face_deepfake_score is not None
                else None
            ),
            "faces_detected": int(len(face_scores)),
            "faces_skipped_blurry": int(skipped_blurry),
        }

    def analyze_image_bytes(self, data: bytes) -> Dict[str, Any]:
        pil_img = Image.open(io.BytesIO(data))
        meta = self.inspect_metadata(pil_img, raw_bytes=data)
        visual = self.analyze_pil_image(pil_img)
        return {
            "scores": {
                "image_ai": visual["image_ai"],
                "face_deepfake": visual["face_deepfake"],
                "audio_spoof": None,
                "metadata_anomaly": meta["score"],
            },
            "details": {
                "faces_detected": visual["faces_detected"],
                "faces_skipped_blurry": visual["faces_skipped_blurry"],
                "metadata_notes": meta["notes"],
                "resolution": f"{pil_img.width}x{pil_img.height}",
            },
        }

    def analyze_audio_path(self, audio_path: str) -> Dict[str, Any]:
        import librosa

        waveform, sr = librosa.load(audio_path, sr=16000, mono=True)
        duration = round(len(waveform) / float(sr), 2) if sr else 0.0
        max_samples = 16000 * 20
        if len(waveform) > max_samples:
            waveform = waveform[:max_samples]

        preds = self._get_audio_spoof_pipe()(waveform)
        spoof_score = _extract_fake_score(preds, tag="audio_spoof")
        return {
            "audio_spoof": round(spoof_score, 4),
            "duration_sec": duration,
        }

    def analyze_audio_bytes(self, data: bytes, suffix: str = ".wav") -> Dict[str, Any]:
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(data)
                tmp_path = tmp.name
            res = self.analyze_audio_path(tmp_path)
            return {
                "scores": {
                    "image_ai": None,
                    "face_deepfake": None,
                    "audio_spoof": res["audio_spoof"],
                    "metadata_anomaly": None,
                },
                "details": {
                    "duration_sec": res["duration_sec"],
                },
            }
        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.remove(tmp_path)

    def _extract_audio_from_video(self, video_path: str) -> Optional[str]:
        if shutil.which("ffmpeg") is None:
            return None
        tmp_wav = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
        tmp_wav.close()
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            video_path,
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-t",
            "20",
            tmp_wav.name,
        ]
        try:
            proc = subprocess.run(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20
            )
            if proc.returncode == 0 and os.path.getsize(tmp_wav.name) > 1024:
                return tmp_wav.name
        except Exception:
            pass
        if os.path.exists(tmp_wav.name):
            os.remove(tmp_wav.name)
        return None

    def analyze_video_bytes(self, data: bytes, suffix: str = ".mp4") -> Dict[str, Any]:
        tmp_video = None
        tmp_wav = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(data)
                tmp_video = tmp.name

            cap = cv2.VideoCapture(tmp_video)
            fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            step = max(1, int(fps * config.VIDEO_SAMPLE_INTERVAL_SEC))

            ai_scores: List[float] = []
            face_scores: List[float] = []
            frames_checked = 0
            faces_total = 0
            current = 0

            while cap.isOpened() and frames_checked < config.VIDEO_MAX_FRAMES:
                if total_frames > 0 and current >= total_frames:
                    break
                cap.set(cv2.CAP_PROP_POS_FRAMES, current)
                ret, frame = cap.read()
                if not ret:
                    break

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                res = self.analyze_pil_image(Image.fromarray(rgb))
                ai_scores.append(res["image_ai"])
                if res["face_deepfake"] is not None:
                    face_scores.append(res["face_deepfake"])
                faces_total += res["faces_detected"]
                frames_checked += 1
                current += step

            cap.release()

            def _aggregate(vals: List[float]) -> Optional[float]:
                if not vals:
                    return None
                return round(float(np.percentile(vals, 75)), 4)

            audio_spoof = None
            audio_duration = None
            tmp_wav = self._extract_audio_from_video(tmp_video)
            if tmp_wav:
                try:
                    a_res = self.analyze_audio_path(tmp_wav)
                    audio_spoof = a_res["audio_spoof"]
                    audio_duration = a_res["duration_sec"]
                except Exception:
                    audio_spoof = None

            return {
                "scores": {
                    "image_ai": _aggregate(ai_scores),
                    "face_deepfake": _aggregate(face_scores),
                    "audio_spoof": audio_spoof,
                    "metadata_anomaly": None,
                },
                "details": {
                    "frames_checked": frames_checked,
                    "faces_detected_total": faces_total,
                    "audio_analyzed": audio_spoof is not None,
                    "audio_duration_sec": audio_duration,
                },
            }
        finally:
            if tmp_video and os.path.exists(tmp_video):
                os.remove(tmp_video)
            if tmp_wav and os.path.exists(tmp_wav):
                os.remove(tmp_wav)