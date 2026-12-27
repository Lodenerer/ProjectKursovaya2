import asyncio
import json
import mimetypes
import os
import secrets
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import uvicorn
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

AGENT_URL = os.getenv("AGENT_URL", "http://127.0.0.1:8000").rstrip("/")
AGENT_API_KEY = os.getenv("AGENT_API_KEY", "dev-secret-key-2026")
ADMIN_PASSWORD = os.getenv("PORTAL_ADMIN_PASS", "sec2026")
PORTAL_HOST = os.getenv("PORTAL_HOST", "127.0.0.1")
PORTAL_PORT = int(os.getenv("PORTAL_PORT", "8001"))
MAX_POSTS = 60

ALLOWED_EXT_MAP = {
    "image": {".jpg", ".jpeg", ".png", ".webp", ".bmp"},
    "audio": {".wav", ".mp3", ".ogg", ".m4a", ".flac"},
    "video": {".mp4", ".avi", ".mov", ".mkv", ".webm"},
}

EMPLOYEE_PROFILES = {
    "Анна Смирнова": {"role": "Отдел маркетинга", "initials": "АС", "color": "#2563eb"},
    "Сергей Лебедев": {"role": "Отдел продаж", "initials": "СЛ", "color": "#0f766e"},
    "Ольга Ковалёва": {"role": "HR-отдел", "initials": "ОК", "color": "#7c3aed"},
    "Наталья Громова": {"role": "Бухгалтерия", "initials": "НГ", "color": "#be123c"},
    "Дмитрий Волков": {"role": "Отдел разработки", "initials": "ДВ", "color": "#b45309"},
    "Алексей Морозов": {"role": "Операционный директор", "initials": "АМ", "color": "#0369a1"},
}

app = FastAPI(title="Вектор — Корпоративный портал", version="4.2.0")

# Состояние в памяти (файлы не записываются на диск)
POSTS: List[Dict[str, Any]] = []
MEDIA_BLOBS: Dict[str, Tuple[bytes, str]] = {}
ADMIN_TOKENS: Set[str] = set()
PROTECTION_ENABLED: bool = True

POLL: Dict[str, Any] = {
    "question": "Куда пойдём на командный ужин в январе?",
    "options": [
        {"id": "pizza", "label": "Пиццерия у парка", "votes": 14},
        {"id": "bowling", "label": "Боулинг-клуб", "votes": 9},
        {"id": "boardgames", "label": "Вечер настолок в офисе", "votes": 11},
    ],
    "voted_by": {},
}


def make_initials(name: str) -> str:
    parts = [p for p in name.strip().split() if p]
    if not parts:
        return "СП"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


def get_avatar_meta(name: str, role: str = "") -> Dict[str, str]:
    preset = EMPLOYEE_PROFILES.get(name.strip())
    if preset:
        return {
            "role": role or preset["role"],
            "initials": preset["initials"],
            "color": preset["color"],
        }
    palette = ["#2563eb", "#0f766e", "#7c3aed", "#c2410c", "#0369a1", "#4f46e5"]
    idx = sum(ord(ch) for ch in name) % len(palette)
    return {
        "role": role or "Сотрудник компании",
        "initials": make_initials(name),
        "color": palette[idx],
    }


def _seed_banners() -> Dict[str, bytes]:
    banners = {
        "q4_results": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 370" width="880" height="370">
  <defs>
    <linearGradient id="g1" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0f172a"/>
      <stop offset="100%" stop-color="#1d4ed8"/>
    </linearGradient>
    <linearGradient id="gb" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#93c5fd"/>
      <stop offset="100%" stop-color="#3b82f6"/>
    </linearGradient>
  </defs>
  <rect width="880" height="370" rx="18" fill="url(#g1)"/>
  <circle cx="800" cy="60" r="140" fill="#60a5fa" opacity="0.14"/>
  <circle cx="110" cy="340" r="115" fill="#38bdf8" opacity="0.10"/>
  <rect x="44" y="40" width="166" height="28" rx="14" fill="#ffffff" opacity="0.15"/>
  <text x="127" y="59" font-family="Segoe UI, Arial, sans-serif" font-size="12.5" font-weight="700" fill="#e0f2fe" text-anchor="middle">ИТОГИ · IV КВАРТАЛ</text>
  <text x="44" y="118" font-family="Segoe UI, Arial, sans-serif" font-size="34" font-weight="700" fill="#ffffff">Закрыли квартал с ростом</text>
  <text x="44" y="159" font-family="Segoe UI, Arial, sans-serif" font-size="34" font-weight="700" fill="#93c5fd">ключевых проектов на 18%</text>
  <text x="44" y="198" font-family="Segoe UI, Arial, sans-serif" font-size="15.5" fill="#cbd5e1">Спасибо всей команде за слаженную работу перед праздниками</text>
  <g transform="translate(44, 236)">
    <rect width="170" height="90" rx="12" fill="#ffffff" opacity="0.10"/>
    <text x="20" y="34" font-family="Segoe UI, Arial, sans-serif" font-size="12.5" fill="#bfdbfe">Новых клиентов</text>
    <text x="20" y="69" font-family="Segoe UI, Arial, sans-serif" font-size="28" font-weight="700" fill="#ffffff">+42</text>
  </g>
  <g transform="translate(230, 236)">
    <rect width="170" height="90" rx="12" fill="#ffffff" opacity="0.10"/>
    <text x="20" y="34" font-family="Segoe UI, Arial, sans-serif" font-size="12.5" fill="#bfdbfe">Выполнение плана</text>
    <text x="20" y="69" font-family="Segoe UI, Arial, sans-serif" font-size="28" font-weight="700" fill="#34d399">104%</text>
  </g>
  <g transform="translate(480, 88)">
    <rect width="350" height="238" rx="14" fill="#ffffff" opacity="0.08" stroke="#ffffff" stroke-opacity="0.16"/>
    <text x="24" y="34" font-family="Segoe UI, Arial, sans-serif" font-size="13.5" font-weight="600" fill="#e2e8f0">Динамика отгрузок</text>
    <line x1="24" y1="192" x2="326" y2="192" stroke="#ffffff" stroke-opacity="0.22"/>
    <rect x="34" y="136" width="32" height="56" rx="6" fill="url(#gb)" opacity="0.72"/>
    <rect x="82" y="114" width="32" height="78" rx="6" fill="url(#gb)" opacity="0.80"/>
    <rect x="130" y="122" width="32" height="70" rx="6" fill="url(#gb)" opacity="0.84"/>
    <rect x="178" y="96" width="32" height="96" rx="6" fill="url(#gb)" opacity="0.90"/>
    <rect x="226" y="76" width="32" height="116" rx="6" fill="url(#gb)" opacity="0.95"/>
    <rect x="274" y="56" width="32" height="136" rx="6" fill="#34d399"/>
    <text x="50" y="214" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#cbd5e1" text-anchor="middle">Июл</text>
    <text x="98" y="214" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#cbd5e1" text-anchor="middle">Авг</text>
    <text x="146" y="214" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#cbd5e1" text-anchor="middle">Сен</text>
    <text x="194" y="214" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#cbd5e1" text-anchor="middle">Окт</text>
    <text x="242" y="214" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#cbd5e1" text-anchor="middle">Ноя</text>
    <text x="290" y="214" font-family="Segoe UI, Arial, sans-serif" font-size="12" font-weight="700" fill="#a7f3d0" text-anchor="middle">Дек</text>
  </g>
</svg>""",
        "coffee_day": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 320" width="880" height="320">
  <defs>
    <linearGradient id="g2" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#fff7ed"/>
      <stop offset="55%" stop-color="#fef3c7"/>
      <stop offset="100%" stop-color="#eff6ff"/>
    </linearGradient>
  </defs>
  <rect width="880" height="320" rx="18" fill="url(#g2)"/>
  <circle cx="745" cy="95" r="110" fill="#fb923c" opacity="0.14"/>
  <circle cx="660" cy="260" r="85" fill="#60a5fa" opacity="0.13"/>
  <rect x="44" y="40" width="174" height="28" rx="14" fill="#ffedd5"/>
  <text x="131" y="59" font-family="Segoe UI, Arial, sans-serif" font-size="12.5" font-weight="700" fill="#c2410c" text-anchor="middle">ЖИЗНЬ КОМАНДЫ</text>
  <text x="44" y="116" font-family="Segoe UI, Arial, sans-serif" font-size="36" font-weight="700" fill="#0f172a">Пятничный кофе-дей</text>
  <text x="44" y="156" font-family="Segoe UI, Arial, sans-serif" font-size="27" font-weight="700" fill="#c2410c">и знакомство с новичками</text>
  <text x="44" y="196" font-family="Segoe UI, Arial, sans-serif" font-size="15.5" fill="#475569">Приходите пообщаться в неформальной обстановке, будут круассаны</text>
  <g transform="translate(44, 224)">
    <rect width="166" height="58" rx="12" fill="#ffffff" stroke="#fed7aa"/>
    <text x="18" y="24" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#64748b">Когда</text>
    <text x="18" y="45" font-family="Segoe UI, Arial, sans-serif" font-size="15" font-weight="700" fill="#0f172a">Пт · 15:30–16:30</text>
  </g>
  <g transform="translate(226, 224)">
    <rect width="206" height="58" rx="12" fill="#ffffff" stroke="#fed7aa"/>
    <text x="18" y="24" font-family="Segoe UI, Arial, sans-serif" font-size="12" fill="#64748b">Где встречаемся</text>
    <text x="18" y="45" font-family="Segoe UI, Arial, sans-serif" font-size="15" font-weight="700" fill="#0f172a">Лаунж, 4 этаж + зум</text>
  </g>
  <g transform="translate(612, 66)">
    <rect width="206" height="188" rx="22" fill="#ffffff" stroke="#fed7aa" stroke-width="1.5"/>
    <rect x="64" y="72" width="76" height="68" rx="14" fill="#ea580c"/>
    <path d="M140 84 H152 A14 14 0 0 1 152 114 H140" fill="none" stroke="#ea580c" stroke-width="8" stroke-linecap="round"/>
    <rect x="52" y="142" width="100" height="9" rx="4.5" fill="#9a3412" opacity="0.25"/>
    <path d="M84 58 Q80 46 88 38" fill="none" stroke="#fdba74" stroke-width="4" stroke-linecap="round"/>
    <path d="M104 58 Q100 44 108 36" fill="none" stroke="#fb923c" stroke-width="4" stroke-linecap="round"/>
    <path d="M124 58 Q120 46 128 38" fill="none" stroke="#fdba74" stroke-width="4" stroke-linecap="round"/>
  </g>
</svg>""",
        "webinar_capture": """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 320" width="880" height="320">
  <rect width="880" height="320" rx="16" fill="#fffbeb" stroke="#fcd34d" stroke-width="2"/>
  <rect x="44" y="40" width="218" height="28" rx="14" fill="#fde68a"/>
  <text x="153" y="59" font-family="Segoe UI, Arial, sans-serif" font-size="12.5" font-weight="700" fill="#92400e" text-anchor="middle">ОБЪЕКТ В КАРАНТИНЕ</text>
  <text x="44" y="118" font-family="Segoe UI, Arial, sans-serif" font-size="30" font-weight="700" fill="#78350f">Скриншот отраслевого вебинара</text>
  <text x="44" y="156" font-family="Segoe UI, Arial, sans-serif" font-size="15.5" fill="#92400e">Изображение утратило EXIF после пересылки в мессенджере.</text>
  <text x="44" y="182" font-family="Segoe UI, Arial, sans-serif" font-size="15.5" fill="#92400e">Приостановлено для ручного подтверждения.</text>
  <g transform="translate(44, 214)">
    <rect width="480" height="66" rx="10" fill="#ffffff" stroke="#fde68a"/>
    <text x="18" y="28" font-family="Segoe UI, Arial, sans-serif" font-size="12.5" fill="#64748b">webinar_speaker_capture.png · 503×475 · PNG</text>
    <text x="18" y="50" font-family="Segoe UI, Arial, sans-serif" font-size="13.5" font-weight="700" fill="#b45309">Лицо: 81% · Кадр: 71% · Метаданные: 15%</text>
  </g>
  <g transform="translate(596, 56)">
    <rect width="224" height="208" rx="16" fill="#1e293b"/>
    <rect x="18" y="18" width="188" height="122" rx="10" fill="#334155"/>
    <circle cx="112" cy="68" r="24" fill="#64748b"/>
    <path d="M68 128 C72 100 152 100 156 128" fill="#64748b"/>
    <rect x="78" y="34" width="68" height="76" rx="6" fill="none" stroke="#f59e0b" stroke-width="2.5" stroke-dasharray="6 4"/>
    <text x="112" y="168" font-family="Segoe UI, Arial, sans-serif" font-size="13" font-weight="700" fill="#fbbf24" text-anchor="middle">Спорный образец</text>
    <text x="112" y="190" font-family="Segoe UI, Arial, sans-serif" font-size="11.5" fill="#cbd5e1" text-anchor="middle">Требует решения оператора</text>
  </g>
</svg>""",
    }
    return {k: v.encode("utf-8") for k, v in banners.items()}


STATIC_BANNERS = _seed_banners()


def seed_initial_posts() -> None:
    if POSTS:
        return
    seeds = [
        {
            "id": "seed_ops_01",
            "status": "ALLOW",
            "checked": True,
            "moderated": False,
            "pinned": True,
            "author": "Алексей Морозов",
            "role": "Операционный директор",
            "initials": "АМ",
            "avatar_color": "#0369a1",
            "caption": (
                "Коллеги, подвели итоги четвёртого квартала — все ключевые проекты сдали в срок, "
                "прирост составил 18%. График работы офиса на январские праздники уже лежит в разделе "
                "«Объявления», дежурная поддержка работает в штатном режиме."
            ),
            "filename": "q4_company_results.svg",
            "media_type": "image",
            "source": "corporate_portal",
            "risk_score": 0.08,
            "reason": "Признаков синтетического вмешательства выше порога не выявлено",
            "scores": {"image_ai": 0.09, "metadata_anomaly": 0.05},
            "details": {"resolution": "880×370", "faces_detected": 0},
            "event_id": "a49c210f7b3e",
            "sha256": "6e8b92f01d3a4b7c8e9f0123456789abcdef0123456789abcdef0123456789ab",
            "processing_ms": 342.4,
            "created_at": "Сегодня, 09:42",
            "likes": 18,
            "liked_by": ["Ольга Ковалёва"],
            "bookmarked_by": ["Анна Смирнова"],
            "comments": [
                {
                    "id": "c1",
                    "author": "Дмитрий Волков",
                    "initials": "ДВ",
                    "color": "#b45309",
                    "time": "09:58",
                    "text": "Крутой результат! Отдельный респект ребятам из отдела сопровождения.",
                },
                {
                    "id": "c2",
                    "author": "Наталья Громова",
                    "initials": "НГ",
                    "color": "#be123c",
                    "time": "10:14",
                    "text": "По закрытию премиальной части всё согласовали, выплаты пройдут вовремя.",
                },
            ],
            "_banner": "q4_results",
        },
        {
            "id": "seed_fin_02",
            "status": "ALLOW",
            "checked": False,
            "moderated": False,
            "pinned": False,
            "author": "Наталья Громова",
            "role": "Бухгалтерия",
            "initials": "НГ",
            "avatar_color": "#be123c",
            "caption": (
                "Напоминание по закрытию месяца: пожалуйста, пришлите оригиналы актов, чеки по "
                "командировкам и подписанные табели до вторника, 17:00. Если возникают вопросы "
                "по авансовым отчётам — пишите прямо в рабочие обсуждения или заходите в кабинет 208."
            ),
            "filename": "",
            "media_type": "text",
            "source": "internal_chat",
            "risk_score": None,
            "reason": "",
            "scores": {},
            "details": {},
            "event_id": None,
            "sha256": None,
            "processing_ms": None,
            "created_at": "Сегодня, 08:50",
            "likes": 9,
            "liked_by": [],
            "bookmarked_by": [],
            "comments": [],
            "_banner": None,
        },
        {
            "id": "seed_hr_03",
            "status": "ALLOW",
            "checked": True,
            "moderated": False,
            "pinned": False,
            "author": "Ольга Ковалёва",
            "role": "HR-отдел",
            "initials": "ОК",
            "avatar_color": "#7c3aed",
            "caption": (
                "В эту пятницу в 15:30 собираемся в лаунже на 4 этаже на короткий кофе-дей! "
                "Познакомимся с ребятами, которые вышли к нам в декабре, и просто переключимся "
                "перед концом недели. Для удалённых коллег скинем ссылку в чат за 10 минут до начала."
            ),
            "filename": "friday_coffee_day.svg",
            "media_type": "image",
            "source": "corporate_portal",
            "risk_score": 0.06,
            "reason": "Признаков синтетического вмешательства выше порога не выявлено",
            "scores": {"image_ai": 0.05, "metadata_anomaly": 0.10},
            "details": {"resolution": "880×320", "faces_detected": 0},
            "event_id": "7f30e19c42a8",
            "sha256": "1c4d8a7e9b2f560132457890abcdef1234567890abcdef1234567890abcdef12",
            "processing_ms": 338.1,
            "created_at": "Вчера, 17:15",
            "likes": 24,
            "liked_by": ["Анна Смирнова"],
            "bookmarked_by": [],
            "comments": [
                {
                    "id": "c3",
                    "author": "Анна Смирнова",
                    "initials": "АС",
                    "color": "#2563eb",
                    "time": "17:32",
                    "text": "Супер, обязательно загляну! Захвачу свежие макеты к презентации.",
                }
            ],
            "_banner": "coffee_day",
        },
        # Запись в скрытом карантине (видна только в служебной консоли)
        {
            "id": "seed_flag_04",
            "status": "FLAG",
            "checked": True,
            "moderated": False,
            "pinned": False,
            "author": "Сергей Лебедев",
            "role": "Отдел продаж",
            "initials": "СЛ",
            "avatar_color": "#0f766e",
            "caption": "Кадр с отраслевого вебинара для внутренней презентации клиентам.",
            "filename": "webinar_speaker_capture.png",
            "media_type": "image",
            "source": "corporate_portal",
            "risk_score": 0.72,
            "reason": "Подозрительный контент — требуется ручная модерация (face_deepfake=0.81)",
            "scores": {"image_ai": 0.71, "face_deepfake": 0.81, "metadata_anomaly": 0.15},
            "details": {"resolution": "503×475", "faces_detected": 1},
            "event_id": "d1dd080cc333",
            "sha256": "9a7b6c5d4e3f210987654321fedcba0987654321fedcba0987654321fedcba09",
            "processing_ms": 525.3,
            "created_at": "Вчера, 16:08",
            "likes": 0,
            "liked_by": [],
            "bookmarked_by": [],
            "comments": [],
            "_banner": "webinar_capture",
        },
        # Скрытый перехват (виден только в служебной консоли)
        {
            "id": "seed_block_05",
            "status": "BLOCK",
            "checked": True,
            "moderated": False,
            "pinned": False,
            "author": "Партнёрский канал",
            "role": "Внешняя загрузка",
            "initials": "ПК",
            "avatar_color": "#dc2626",
            "caption": "Промо-материал, загруженный через партнёрскую форму.",
            "filename": "promo_banner_external.jpg",
            "media_type": "image",
            "source": "kyc_gateway",
            "risk_score": 0.95,
            "reason": "Обнаружены явные маркеры ИИ-происхождения в метаданных (C2PA/XMP/EXIF)",
            "scores": {"image_ai": 0.24, "metadata_anomaly": 0.95},
            "details": {"resolution": "864×1152", "faces_detected": 0},
            "event_id": "e81b4420a1c9",
            "sha256": "4f8e2d1c9b7a650432198765abcdef9876543210fedcba1234567890abcdef00",
            "processing_ms": 362.7,
            "created_at": "Вчера, 14:22",
            "likes": 0,
            "liked_by": [],
            "bookmarked_by": [],
            "comments": [],
            "_banner": None,
        },
    ]

    for item in seeds:
        banner_key = item.pop("_banner", None)
        if banner_key and banner_key in STATIC_BANNERS:
            MEDIA_BLOBS[item["id"]] = (STATIC_BANNERS[banner_key], "image/svg+xml")
        POSTS.append(item)


seed_initial_posts()


class CommentIn(BaseModel):
    author: str = "Анна Смирнова"
    text: str


class VoteIn(BaseModel):
    option_id: str
    viewer: str = "Анна Смирнова"


class AdminLoginIn(BaseModel):
    password: str


class ProtectionIn(BaseModel):
    enabled: bool


def verify_admin(x_admin_token: Optional[str] = Header(default=None)) -> None:
    if not x_admin_token or x_admin_token not in ADMIN_TOKENS:
        raise HTTPException(status_code=401, detail="Требуется авторизация администратора")


def serialize_public_post(p: Dict[str, Any], viewer: str) -> Dict[str, Any]:
    """Обычный ответ для сотрудников — без внутренних полей модерации и ИБ."""
    return {
        "id": p["id"],
        "pinned": bool(p.get("pinned", False)),
        "author": p["author"],
        "role": p.get("role", "Сотрудник"),
        "initials": p.get("initials", "СП"),
        "avatar_color": p.get("avatar_color", "#2563eb"),
        "caption": p.get("caption", ""),
        "filename": p.get("filename", "") if p["status"] == "ALLOW" else p.get("filename", ""),
        "media_type": p.get("media_type", "text"),
        "source": p.get("source", "corporate_portal"),
        "created_at": p.get("created_at", ""),
        "likes": int(p.get("likes", 0)),
        "liked": viewer in p.get("liked_by", []),
        "bookmarked": viewer in p.get("bookmarked_by", []),
        "comments": p.get("comments", []),
        "pending": p["status"] == "FLAG",
    }


def serialize_admin_post(p: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": p["id"],
        "status": p["status"],
        "checked": bool(p.get("checked", False)),
        "moderated": bool(p.get("moderated", False)),
        "author": p["author"],
        "role": p.get("role", "Сотрудник"),
        "initials": p.get("initials", "СП"),
        "avatar_color": p.get("avatar_color", "#2563eb"),
        "caption": p.get("caption", ""),
        "filename": p.get("filename", ""),
        "media_type": p.get("media_type", "text"),
        "source": p.get("source", "corporate_portal"),
        "risk_score": p.get("risk_score"),
        "reason": p.get("reason", ""),
        "scores": p.get("scores") or {},
        "details": p.get("details") or {},
        "event_id": p.get("event_id"),
        "sha256": p.get("sha256"),
        "processing_ms": p.get("processing_ms"),
        "created_at": p.get("created_at", ""),
        "has_media": p["id"] in MEDIA_BLOBS,
    }


def guess_media_type(filename: str, content_type: str) -> str:
    ext = Path(filename or "").suffix.lower()
    for mtype, exts in ALLOWED_EXT_MAP.items():
        if ext in exts:
            return mtype
    ct = (content_type or "").lower()
    if ct.startswith("image/"):
        return "image"
    if ct.startswith("audio/"):
        return "audio"
    if ct.startswith("video/"):
        return "video"
    return "unknown"


def build_multipart(
    fields: Dict[str, str],
    file_field: str,
    filename: str,
    content_type: str,
    file_bytes: bytes,
) -> Tuple[bytes, str]:
    boundary = f"----PortalBoundary{uuid.uuid4().hex}"
    chunks: List[bytes] = []
    for key, value in fields.items():
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                f"{value}\r\n"
            ).encode("utf-8")
        )
    safe_name = (filename or "upload.bin").replace('"', "").replace("\r", "").replace("\n", "")
    chunks.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{safe_name}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
    )
    chunks.append(file_bytes)
    chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def inspect_with_agent(raw_bytes: bytes, filename: str, content_type: str, source: str) -> Dict[str, Any]:
    body, mp_header = build_multipart(
        fields={"source": source},
        file_field="file",
        filename=filename,
        content_type=content_type,
        file_bytes=raw_bytes,
    )
    req = urllib.request.Request(
        url=f"{AGENT_URL}/api/v1/inspect",
        data=body,
        method="POST",
        headers={
            "Content-Type": mp_header,
            "X-API-Key": AGENT_API_KEY,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 415:
            raise HTTPException(status_code=415, detail="Этот формат файла не поддерживается.")
        if exc.code == 413:
            raise HTTPException(status_code=413, detail="Размер файла превышает допустимый лимит (50 МБ).")
        raise HTTPException(status_code=502, detail="Не удалось обработать вложение. Попробуйте позже.")
    except urllib.error.URLError:
        # fail-closed: обычным пользователям не показываем детали шлюза
        raise HTTPException(
            status_code=503,
            detail="Сервис загрузки медиафайлов временно недоступен. Попробуйте чуть позже.",
        )


def probe_agent_online() -> bool:
    for probe in ("/api/v1/health", "/"):
        try:
            req = urllib.request.Request(f"{AGENT_URL}{probe}", method="GET")
            with urllib.request.urlopen(req, timeout=2) as resp:
                if 200 <= resp.status < 400:
                    return True
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and probe != "/":
                continue
            return True
        except Exception:
            return False
    return False


def save_post(record: Dict[str, Any], raw_bytes: Optional[bytes], content_type: str) -> None:
    if raw_bytes is not None:
        MEDIA_BLOBS[record["id"]] = (raw_bytes, content_type)
    POSTS.insert(0, record)
    while len(POSTS) > MAX_POSTS:
        for i in range(len(POSTS) - 1, -1, -1):
            if not POSTS[i].get("pinned"):
                removed = POSTS.pop(i)
                MEDIA_BLOBS.pop(removed["id"], None)
                break
        else:
            break


# ---------- Публичные маршруты корпоративного портала ----------

@app.get("/api/posts")
def list_posts(viewer: str = Query(default="Анна Смирнова")) -> Dict[str, Any]:
    public_items = [serialize_public_post(p, viewer) for p in POSTS if p["status"] == "ALLOW"]
    pending_mine = [
        serialize_public_post(p, viewer)
        for p in POSTS
        if p["status"] == "FLAG" and p["author"] == viewer
    ]
    return {"items": public_items, "pending": pending_mine}


@app.get("/api/media/{post_id}")
def get_public_media(post_id: str) -> Response:
    post = next((p for p in POSTS if p["id"] == post_id and p["status"] == "ALLOW"), None)
    if not post or post_id not in MEDIA_BLOBS:
        raise HTTPException(status_code=404, detail="Файл не найден")
    data, ct = MEDIA_BLOBS[post_id]
    return Response(content=data, media_type=ct)


@app.post("/api/posts")
async def create_post(
    author: str = Form(default="Анна Смирнова"),
    role: str = Form(default=""),
    caption: str = Form(default=""),
    source: str = Form(default="corporate_portal"),
    file: Optional[UploadFile] = File(default=None),
) -> Dict[str, Any]:
    clean_caption = caption.strip()
    has_file = file is not None and bool(file.filename)
    if not clean_caption and not has_file:
        raise HTTPException(status_code=400, detail="Добавьте текст или прикрепите файл.")

    clean_author = author.strip() or "Сотрудник"
    meta = get_avatar_meta(clean_author, role.strip())
    post_id = uuid.uuid4().hex[:10]
    created_at = f"Сегодня, {datetime.now().strftime('%H:%M')}"

    # Обычная текстовая заметка без медиавложений
    if not has_file:
        record = {
            "id": post_id,
            "status": "ALLOW",
            "checked": False,
            "moderated": False,
            "pinned": False,
            "author": clean_author,
            "role": meta["role"],
            "initials": meta["initials"],
            "avatar_color": meta["color"],
            "caption": clean_caption,
            "filename": "",
            "media_type": "text",
            "source": source,
            "risk_score": None,
            "reason": "",
            "scores": {},
            "details": {},
            "event_id": None,
            "sha256": None,
            "processing_ms": None,
            "created_at": created_at,
            "likes": 0,
            "liked_by": [],
            "bookmarked_by": [],
            "comments": [],
        }
        save_post(record, None, "")
        return {
            "result": "published",
            "message": "Публикация добавлена в ленту.",
            "post": serialize_public_post(record, clean_author),
        }

    assert file is not None
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Прикреплён пустой файл.")

    filename = file.filename or "upload.bin"
    content_type = file.content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"

    # Если проверка временно отключена администратором — публикуем напрямую
    if not PROTECTION_ENABLED:
        record = {
            "id": post_id,
            "status": "ALLOW",
            "checked": False,
            "moderated": False,
            "pinned": False,
            "author": clean_author,
            "role": meta["role"],
            "initials": meta["initials"],
            "avatar_color": meta["color"],
            "caption": clean_caption,
            "filename": filename,
            "media_type": guess_media_type(filename, content_type),
            "source": source,
            "risk_score": None,
            "reason": "Опубликовано в обход проверки (контроль был отключён)",
            "scores": {},
            "details": {},
            "event_id": None,
            "sha256": None,
            "processing_ms": None,
            "created_at": created_at,
            "likes": 0,
            "liked_by": [],
            "bookmarked_by": [],
            "comments": [],
        }
        save_post(record, raw_bytes, content_type)
        return {
            "result": "published",
            "message": "Публикация добавлена в ленту.",
            "post": serialize_public_post(record, clean_author),
        }

    # Скрытая Inline-проверка на стороне сервера через REST-шлюз Media Guard
    verdict = await asyncio.to_thread(inspect_with_agent, raw_bytes, filename, content_type, source)
    action = verdict.get("action", "FLAG")

    record = {
        "id": post_id,
        "status": action,
        "checked": True,
        "moderated": False,
        "pinned": False,
        "author": clean_author,
        "role": meta["role"],
        "initials": meta["initials"],
        "avatar_color": meta["color"],
        "caption": clean_caption,
        "filename": filename,
        "media_type": verdict.get("media_type") or guess_media_type(filename, content_type),
        "source": source,
        "risk_score": verdict.get("risk_score"),
        "reason": verdict.get("reason", ""),
        "scores": verdict.get("scores") or {},
        "details": verdict.get("details") or {},
        "event_id": verdict.get("event_id"),
        "sha256": verdict.get("sha256"),
        "processing_ms": verdict.get("processing_ms"),
        "created_at": created_at,
        "likes": 0,
        "liked_by": [],
        "bookmarked_by": [],
        "comments": [],
    }

    if action == "BLOCK":
        # Файл не сохраняется в хранилище портала
        save_post(record, None, content_type)
        return {
            "result": "rejected",
            "message": "Не удалось опубликовать файл: материал не соответствует правилам размещения контента.",
        }

    save_post(record, raw_bytes, content_type)
    if action == "FLAG":
        return {
            "result": "pending",
            "message": "Публикация отправлена на проверку и появится в общей ленте после подтверждения.",
            "post": serialize_public_post(record, clean_author),
        }

    return {
        "result": "published",
        "message": "Публикация добавлена в ленту.",
        "post": serialize_public_post(record, clean_author),
    }


@app.post("/api/posts/{post_id}/like")
def toggle_like(post_id: str, viewer: str = Query(default="Анна Смирнова")) -> Dict[str, Any]:
    for item in POSTS:
        if item["id"] == post_id and item["status"] == "ALLOW":
            liked_by = item.setdefault("liked_by", [])
            if viewer in liked_by:
                liked_by.remove(viewer)
                item["likes"] = max(0, int(item.get("likes", 0)) - 1)
                liked = False
            else:
                liked_by.append(viewer)
                item["likes"] = int(item.get("likes", 0)) + 1
                liked = True
            return {"id": post_id, "likes": item["likes"], "liked": liked}
    raise HTTPException(status_code=404, detail="Публикация не найдена")


@app.post("/api/posts/{post_id}/bookmark")
def toggle_bookmark(post_id: str, viewer: str = Query(default="Анна Смирнова")) -> Dict[str, Any]:
    for item in POSTS:
        if item["id"] == post_id and item["status"] == "ALLOW":
            saved = item.setdefault("bookmarked_by", [])
            if viewer in saved:
                saved.remove(viewer)
                state = False
            else:
                saved.append(viewer)
                state = True
            return {"id": post_id, "bookmarked": state}
    raise HTTPException(status_code=404, detail="Публикация не найдена")


@app.post("/api/posts/{post_id}/comments")
def add_comment(post_id: str, payload: CommentIn) -> Dict[str, Any]:
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Пустой комментарий")
    author = payload.author.strip() or "Анна Смирнова"
    meta = get_avatar_meta(author)
    for item in POSTS:
        if item["id"] == post_id and item["status"] == "ALLOW":
            comment = {
                "id": uuid.uuid4().hex[:8],
                "author": author,
                "initials": meta["initials"],
                "color": meta["color"],
                "time": datetime.now().strftime("%H:%M"),
                "text": text,
            }
            item.setdefault("comments", []).append(comment)
            return comment
    raise HTTPException(status_code=404, detail="Публикация не найдена")


@app.delete("/api/posts/{post_id}")
def delete_own_post(post_id: str, viewer: str = Query(default="Анна Смирнова")) -> Dict[str, Any]:
    for idx, item in enumerate(POSTS):
        if item["id"] == post_id and item["status"] in ("ALLOW", "FLAG") and item["author"] == viewer:
            POSTS.pop(idx)
            MEDIA_BLOBS.pop(post_id, None)
            return {"deleted": post_id}
    raise HTTPException(status_code=403, detail="Удалить можно только свою публикацию")


@app.get("/api/poll")
def get_poll(viewer: str = Query(default="Анна Смирнова")) -> Dict[str, Any]:
    return {
        "question": POLL["question"],
        "options": POLL["options"],
        "selected": POLL["voted_by"].get(viewer),
        "total": sum(o["votes"] for o in POLL["options"]),
    }


@app.post("/api/poll/vote")
def vote_poll(payload: VoteIn) -> Dict[str, Any]:
    option_ids = {o["id"] for o in POLL["options"]}
    if payload.option_id not in option_ids:
        raise HTTPException(status_code=400, detail="Вариант не найден")
    prev = POLL["voted_by"].get(payload.viewer)
    if prev == payload.option_id:
        return get_poll(payload.viewer)
    for opt in POLL["options"]:
        if opt["id"] == prev:
            opt["votes"] = max(0, opt["votes"] - 1)
        if opt["id"] == payload.option_id:
            opt["votes"] += 1
    POLL["voted_by"][payload.viewer] = payload.option_id
    return get_poll(payload.viewer)


# ---------- Закрытые маршруты служебной консоли (только по токену) ----------

@app.post("/api/admin/login")
def admin_login(payload: AdminLoginIn) -> Dict[str, str]:
    if not secrets.compare_digest(payload.password, ADMIN_PASSWORD):
        raise HTTPException(status_code=401, detail="Неверный пароль доступа")
    token = secrets.token_urlsafe(24)
    ADMIN_TOKENS.add(token)
    return {"token": token}


@app.post("/api/admin/logout")
def admin_logout(x_admin_token: Optional[str] = Header(default=None)) -> Dict[str, bool]:
    if x_admin_token:
        ADMIN_TOKENS.discard(x_admin_token)
    return {"ok": True}


@app.get("/api/admin/overview", dependencies=[Depends(verify_admin)])
def admin_overview() -> Dict[str, Any]:
    quarantine = [serialize_admin_post(p) for p in POSTS if p["status"] == "FLAG"]
    blocked = [serialize_admin_post(p) for p in POSTS if p["status"] == "BLOCK"]
    journal = [
        serialize_admin_post(p)
        for p in POSTS
        if p.get("media_type") != "text"
    ]
    checked_total = sum(1 for p in POSTS if p.get("checked"))
    allow_media = sum(1 for p in POSTS if p["status"] == "ALLOW" and p.get("media_type") != "text")
    return {
        "agent_online": probe_agent_online(),
        "agent_url": AGENT_URL,
        "protection_enabled": PROTECTION_ENABLED,
        "stats": {
            "checked": checked_total,
            "allow": allow_media,
            "flag": len(quarantine),
            "block": len(blocked),
        },
        "quarantine": quarantine,
        "blocked": blocked,
        "journal": journal,
    }


@app.post("/api/admin/protection", dependencies=[Depends(verify_admin)])
def set_protection(payload: ProtectionIn) -> Dict[str, bool]:
    global PROTECTION_ENABLED
    PROTECTION_ENABLED = bool(payload.enabled)
    return {"protection_enabled": PROTECTION_ENABLED}


@app.get("/api/admin/media/{post_id}")
def get_admin_media(post_id: str, token: str = Query(default="")) -> Response:
    if token not in ADMIN_TOKENS:
        raise HTTPException(status_code=401, detail="Недействительный токен")
    if post_id not in MEDIA_BLOBS:
        raise HTTPException(status_code=404, detail="Файл отсутствует в хранилище")
    data, ct = MEDIA_BLOBS[post_id]
    return Response(content=data, media_type=ct)


@app.post("/api/admin/posts/{post_id}/approve", dependencies=[Depends(verify_admin)])
def admin_approve(post_id: str) -> Dict[str, Any]:
    for item in POSTS:
        if item["id"] == post_id and item["status"] == "FLAG":
            item["status"] = "ALLOW"
            item["moderated"] = True
            item["reason"] = "Одобрено оператором вручную · " + item["reason"]
            return serialize_admin_post(item)
    raise HTTPException(status_code=404, detail="Запись в карантине не найдена")


@app.post("/api/admin/posts/{post_id}/reject", dependencies=[Depends(verify_admin)])
def admin_reject(post_id: str) -> Dict[str, Any]:
    for item in POSTS:
        if item["id"] == post_id and item["status"] == "FLAG":
            item["status"] = "BLOCK"
            item["moderated"] = True
            item["reason"] = "Отклонено оператором и удалено из хранилища · " + item["reason"]
            MEDIA_BLOBS.pop(post_id, None)
            return serialize_admin_post(item)
    raise HTTPException(status_code=404, detail="Запись в карантине не найдена")


@app.delete("/api/admin/posts/{post_id}", dependencies=[Depends(verify_admin)])
def admin_delete(post_id: str) -> Dict[str, str]:
    for idx, item in enumerate(POSTS):
        if item["id"] == post_id:
            POSTS.pop(idx)
            MEDIA_BLOBS.pop(post_id, None)
            return {"deleted": post_id}
    raise HTTPException(status_code=404, detail="Запись не найдена")


INDEX_HTML = r"""<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Вектор — Корпоративный портал</title>
  <style>
    :root {
      --bg: #f3f5f8;
      --surface: #ffffff;
      --surface-soft: #f8fafc;
      --border: #e2e8f0;
      --border-strong: #cbd5e1;
      --text: #0f172a;
      --text-2: #334155;
      --muted: #64748b;
      --primary: #2563eb;
      --primary-hover: #1d4ed8;
      --primary-soft: #eff6ff;
      --ok: #059669;
      --ok-bg: #ecfdf5;
      --ok-text: #065f46;
      --ok-border: #a7f3d0;
      --warn: #d97706;
      --warn-bg: #fffbeb;
      --warn-text: #92400e;
      --warn-border: #fde68a;
      --bad: #dc2626;
      --bad-bg: #fef2f2;
      --bad-text: #991b1b;
      --bad-border: #fecaca;
      --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04);
      --shadow-lg: 0 20px 50px rgba(15, 23, 42, 0.22);
      --radius: 14px;
    }

    * { box-sizing: border-box; }
    html, body { margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.48;
      -webkit-font-smoothing: antialiased;
    }
    button, input, select, textarea { font-family: inherit; }

    /* ---- Top Bar ---- */
    .topbar {
      position: sticky;
      top: 0;
      z-index: 40;
      background: rgba(255, 255, 255, 0.96);
      backdrop-filter: blur(10px);
      border-bottom: 1px solid var(--border);
    }
    .topbar-inner {
      max-width: 1360px;
      margin: 0 auto;
      height: 62px;
      padding: 0 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      text-decoration: none;
      color: var(--text);
      flex-shrink: 0;
    }
    .brand-mark {
      width: 34px;
      height: 34px;
      border-radius: 10px;
      background: linear-gradient(135deg, #2563eb 0%, #1e40af 100%);
      color: #fff;
      font-weight: 800;
      font-size: 17px;
      display: grid;
      place-items: center;
      box-shadow: 0 3px 10px rgba(37, 99, 235, 0.25);
    }
    .brand-name { font-size: 16px; font-weight: 800; letter-spacing: -0.01em; line-height: 1.1; }
    .brand-sub { font-size: 11px; color: var(--muted); }

    .search-box { flex: 1; max-width: 440px; position: relative; }
    .search-box svg {
      position: absolute; left: 13px; top: 50%; transform: translateY(-50%);
      color: #94a3b8; pointer-events: none;
    }
    .search-box input {
      width: 100%; height: 38px; border-radius: 999px;
      border: 1px solid var(--border); background: var(--surface-soft);
      padding: 0 14px 0 38px; font-size: 13.5px; outline: none;
      transition: border-color 0.15s, background 0.15s;
    }
    .search-box input:focus { border-color: var(--primary); background: #fff; }

    .profile-menu-wrap { position: relative; flex-shrink: 0; }
    .profile-trigger {
      display: flex; align-items: center; gap: 9px;
      border: 1px solid transparent; background: transparent;
      padding: 4px 8px 4px 4px; border-radius: 999px; cursor: pointer;
      transition: background 0.14s, border-color 0.14s;
    }
    .profile-trigger:hover { background: var(--surface-soft); border-color: var(--border); }
    .profile-trigger-name { font-size: 13px; font-weight: 600; color: var(--text); }
    .profile-dropdown {
      position: absolute; right: 0; top: calc(100% + 8px);
      width: 248px; background: #fff; border: 1px solid var(--border);
      border-radius: 12px; box-shadow: var(--shadow-lg); padding: 6px;
      display: none; z-index: 60;
    }
    .profile-dropdown.open { display: block; }
    .dd-label {
      font-size: 11px; font-weight: 700; text-transform: uppercase;
      letter-spacing: 0.04em; color: #94a3b8; padding: 6px 10px 4px;
    }
    .dd-item {
      width: 100%; border: none; background: transparent; text-align: left;
      padding: 8px 10px; border-radius: 8px; cursor: pointer;
      display: flex; align-items: center; gap: 9px; font-size: 13px; color: var(--text-2);
    }
    .dd-item:hover { background: var(--surface-soft); color: var(--text); }
    .dd-item.active { background: var(--primary-soft); color: var(--primary); font-weight: 600; }
    .dd-sub { font-size: 11px; color: var(--muted); display: block; font-weight: 400; }

    .avatar {
      width: 38px; height: 38px; border-radius: 50%;
      display: grid; place-items: center; color: #fff;
      font-size: 13px; font-weight: 700; flex-shrink: 0; user-select: none;
    }
    .avatar.sm { width: 32px; height: 32px; font-size: 11.5px; }
    .avatar.lg { width: 46px; height: 46px; font-size: 15px; }

    /* ---- Main 3-column Layout ---- */
    .shell {
      max-width: 1360px; margin: 22px auto 40px; padding: 0 20px;
      display: grid; grid-template-columns: 248px minmax(0, 1fr) 292px;
      gap: 20px; align-items: start;
    }
    @media (max-width: 1160px) {
      .shell { grid-template-columns: 228px minmax(0, 1fr); }
      .right-col { display: none; }
    }
    @media (max-width: 820px) {
      .shell { grid-template-columns: 1fr; }
      .search-box, .profile-trigger-name { display: none; }
    }

    .sticky-col {
      position: sticky; top: 82px;
      display: flex; flex-direction: column; gap: 14px;
    }
    .card {
      background: var(--surface); border: 1px solid var(--border);
      border-radius: var(--radius); box-shadow: var(--shadow-sm);
    }
    .card-pad { padding: 16px; }
    .card-title { font-size: 13px; font-weight: 700; color: var(--text); margin: 0 0 12px; }

    /* ---- Left Sidebar ---- */
    .me-row { display: flex; align-items: center; gap: 11px; }
    .me-name { font-size: 14.5px; font-weight: 700; line-height: 1.25; }
    .me-role { font-size: 12px; color: var(--muted); }
    .me-meta {
      margin-top: 12px; padding-top: 11px; border-top: 1px solid var(--border);
      display: flex; justify-content: space-between; font-size: 12px; color: var(--muted);
    }
    .me-meta b { color: var(--text-2); font-weight: 600; }

    .nav-list { display: flex; flex-direction: column; gap: 3px; padding: 8px; }
    .nav-btn {
      width: 100%; border: none; background: transparent; color: var(--text-2);
      padding: 9px 11px; border-radius: 9px; font-size: 13.5px; font-weight: 600;
      display: flex; align-items: center; justify-content: space-between;
      cursor: pointer; text-align: left; transition: background 0.14s, color 0.14s;
    }
    .nav-btn-left { display: flex; align-items: center; gap: 9px; }
    .nav-btn:hover { background: var(--surface-soft); color: var(--text); }
    .nav-btn.active { background: var(--primary-soft); color: var(--primary); }
    .nav-count {
      font-size: 11.5px; font-weight: 700; padding: 1px 7px; border-radius: 999px;
      background: #e2e8f0; color: #334155;
    }
    .nav-btn.active .nav-count { background: #dbeafe; color: #1d4ed8; }

    .sidebar-foot {
      padding: 4px 8px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 11.5px;
      color: #94a3b8;
    }
    /* Неприметная скрытая кнопка для администратора */
    .subtle-lock {
      border: none;
      background: transparent;
      color: #94a3b8;
      opacity: 0.42;
      padding: 4px;
      border-radius: 6px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      transition: opacity 0.18s, color 0.18s, background 0.18s;
    }
    .subtle-lock:hover {
      opacity: 0.9;
      color: var(--text-2);
      background: rgba(148, 163, 184, 0.16);
    }

    /* ---- Composer ---- */
    .center-col { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
    .composer { padding: 16px 18px; }
    .composer-row { display: flex; gap: 12px; align-items: flex-start; }
    .composer-body { flex: 1; min-width: 0; }
    .composer textarea {
      width: 100%; border: 1px solid transparent; background: var(--surface-soft);
      border-radius: 11px; padding: 10px 13px; font-size: 14px; color: var(--text);
      resize: vertical; min-height: 66px; outline: none;
      transition: border-color 0.15s, background 0.15s;
    }
    .composer textarea:focus { border-color: #93c5fd; background: #fff; }

    .preview-box {
      margin-top: 10px; border: 1px solid var(--border); border-radius: 11px;
      padding: 10px; background: var(--surface-soft); display: none;
    }
    .preview-box.show { display: block; }
    .preview-top {
      display: flex; align-items: center; justify-content: space-between;
      gap: 10px; margin-bottom: 8px;
    }
    .preview-name { font-size: 12.5px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .preview-size { font-size: 11.5px; color: var(--muted); }
    .remove-file {
      border: none; background: #e2e8f0; color: #334155;
      width: 24px; height: 24px; border-radius: 6px; cursor: pointer; font-weight: 700;
    }
    .remove-file:hover { background: #fecaca; color: #991b1b; }
    .preview-box img, .preview-box video { max-width: 100%; max-height: 240px; border-radius: 8px; display: block; background: #0f172a; }
    .preview-box audio { width: 100%; }

    .composer-bar {
      margin-top: 11px; padding-top: 10px; border-top: 1px solid var(--border);
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
    }
    .composer-tools { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
    .attach-btn {
      height: 34px; padding: 0 12px; border-radius: 8px;
      border: 1px solid var(--border); background: #fff; color: var(--text-2);
      font-size: 12.5px; font-weight: 600; cursor: pointer;
      display: inline-flex; align-items: center; gap: 6px;
    }
    .attach-btn:hover { background: var(--surface-soft); border-color: var(--border-strong); }
    .channel-sel {
      height: 34px; padding: 0 10px; border-radius: 8px;
      border: 1px solid var(--border); background: var(--surface-soft);
      color: var(--text-2); font-size: 12.5px; font-weight: 600; outline: none;
    }
    .publish-btn {
      height: 36px; padding: 0 19px; border: none; border-radius: 9px;
      background: var(--primary); color: #fff; font-size: 13.5px; font-weight: 700;
      cursor: pointer; display: inline-flex; align-items: center; gap: 7px;
    }
    .publish-btn:hover:not(:disabled) { background: var(--primary-hover); }
    .publish-btn:disabled { opacity: 0.7; cursor: wait; }

    .composer.dragover { border-color: var(--primary); box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.14); }
    .spinner {
      width: 14px; height: 14px; border: 2px solid rgba(255, 255, 255, 0.35);
      border-top-color: #fff; border-radius: 50%; animation: spin 0.7s linear infinite;
    }
    @keyframes spin { to { transform: rotate(360deg); } }

    .composer-msg {
      margin-top: 10px; padding: 9px 12px; border-radius: 9px;
      font-size: 13px; border: 1px solid; display: none;
    }
    .composer-msg.show { display: block; }
    .composer-msg.ok { background: var(--ok-bg); color: var(--ok-text); border-color: var(--ok-border); }
    .composer-msg.warn { background: var(--warn-bg); color: var(--warn-text); border-color: var(--warn-border); }
    .composer-msg.bad { background: var(--bad-bg); color: var(--bad-text); border-color: var(--bad-border); }

    /* ---- Feed ---- */
    .feed-head {
      display: flex; align-items: center; justify-content: space-between;
      flex-wrap: wrap; gap: 8px; padding: 0 2px;
    }
    .feed-title { font-size: 16.5px; font-weight: 800; letter-spacing: -0.01em; }
    .feed-sub { font-size: 12.5px; color: var(--muted); }

    .post { padding: 18px 20px; }
    .pinned-tag {
      display: inline-flex; align-items: center; gap: 5px;
      font-size: 11.5px; font-weight: 700; color: var(--primary);
      background: var(--primary-soft); padding: 3px 9px; border-radius: 999px; margin-bottom: 10px;
    }
    .pending-tag {
      display: inline-flex; align-items: center; gap: 5px;
      font-size: 11.5px; font-weight: 700; color: var(--warn-text);
      background: var(--warn-bg); border: 1px solid var(--warn-border);
      padding: 3px 9px; border-radius: 999px;
    }
    .post-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
    .post-author-row { display: flex; align-items: center; gap: 11px; min-width: 0; }
    .post-author { font-size: 14.5px; font-weight: 700; line-height: 1.25; }
    .post-meta { font-size: 12px; color: var(--muted); margin-top: 2px; }
    .sep { margin: 0 5px; color: #cbd5e1; }
    .icon-btn {
      border: none; background: transparent; color: #94a3b8;
      width: 28px; height: 28px; border-radius: 7px; display: grid; place-items: center; cursor: pointer;
    }
    .icon-btn:hover { background: var(--bad-bg); color: var(--bad); }

    .post-text {
      margin: 12px 0; font-size: 14.5px; color: #1e293b;
      white-space: pre-wrap; word-break: break-word;
    }
    .post-media {
      margin: 10px 0 4px; border-radius: 12px; overflow: hidden;
      border: 1px solid var(--border); background: #0f172a;
    }
    .post-media.svg-media { background: transparent; border: none; }
    .post-media img, .post-media video { width: 100%; max-height: 460px; object-fit: contain; display: block; }
    .post-media.svg-media img { border-radius: 12px; border: 1px solid var(--border); }
    .post-audio {
      margin: 10px 0 4px; padding: 12px 14px; border-radius: 12px;
      background: var(--surface-soft); border: 1px solid var(--border);
    }
    .post-audio-name { font-size: 12.5px; font-weight: 600; color: var(--text-2); margin-bottom: 6px; }
    .post-audio audio { width: 100%; }

    .pending-file-box {
      margin-top: 8px; padding: 10px 12px; border-radius: 10px;
      background: var(--surface-soft); border: 1px dashed var(--border-strong);
      font-size: 12.5px; color: var(--muted);
    }

    .post-actions {
      margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--border);
      display: flex; align-items: center; justify-content: space-between;
    }
    .act-group { display: flex; gap: 4px; }
    .act-btn {
      border: none; background: transparent; color: var(--muted);
      padding: 6px 10px; border-radius: 8px; font-size: 12.5px; font-weight: 600;
      display: inline-flex; align-items: center; gap: 6px; cursor: pointer;
    }
    .act-btn:hover { background: var(--surface-soft); color: var(--text); }
    .act-btn.liked { color: #dc2626; background: #fef2f2; }
    .act-btn.saved { color: var(--primary); background: var(--primary-soft); }

    .comments-box {
      margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border);
      display: flex; flex-direction: column; gap: 8px;
    }
    .comment-item { display: flex; gap: 9px; align-items: flex-start; }
    .comment-bubble {
      flex: 1; background: var(--surface-soft); border: 1px solid var(--border);
      border-radius: 10px; padding: 7px 11px; font-size: 13px;
    }
    .comment-head { display: flex; gap: 7px; align-items: center; margin-bottom: 2px; }
    .comment-author { font-weight: 700; font-size: 12.5px; }
    .comment-time { font-size: 11px; color: var(--muted); }
    .comment-form { display: flex; gap: 8px; margin-top: 2px; }
    .comment-form input {
      flex: 1; height: 34px; border-radius: 999px; border: 1px solid var(--border);
      background: var(--surface-soft); padding: 0 13px; font-size: 13px; outline: none;
    }
    .comment-form input:focus { border-color: var(--primary); background: #fff; }
    .comment-form button {
      border: none; border-radius: 999px; background: var(--primary); color: #fff;
      font-size: 12.5px; font-weight: 600; padding: 0 14px; cursor: pointer;
    }

    .empty { padding: 40px 18px; text-align: center; color: var(--muted); font-size: 13.5px; }
    .empty strong { display: block; color: var(--text-2); font-size: 15px; margin-bottom: 4px; }

    /* ---- Right Sidebar Widgets ---- */
    .event-list { display: flex; flex-direction: column; gap: 11px; }
    .event-item { display: flex; gap: 10px; align-items: center; }
    .event-date {
      width: 42px; height: 44px; border-radius: 10px;
      background: var(--primary-soft); color: var(--primary);
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      flex-shrink: 0; line-height: 1.05;
    }
    .event-date .d { font-size: 15px; font-weight: 800; }
    .event-date .m { font-size: 10px; font-weight: 700; text-transform: uppercase; }
    .event-name { font-size: 13px; font-weight: 600; line-height: 1.25; }
    .event-sub { font-size: 11.5px; color: var(--muted); }

    .poll-q { font-size: 13px; font-weight: 600; color: var(--text-2); margin-bottom: 10px; }
    .poll-opt {
      width: 100%; border: 1px solid var(--border); background: var(--surface-soft);
      border-radius: 9px; padding: 8px 10px; margin-bottom: 7px; cursor: pointer;
      text-align: left; position: relative; overflow: hidden;
    }
    .poll-opt:hover { border-color: #93c5fd; }
    .poll-opt.selected { border-color: var(--primary); background: var(--primary-soft); }
    .poll-fill {
      position: absolute; left: 0; top: 0; bottom: 0;
      background: rgba(37, 99, 235, 0.13); transition: width 0.25s; pointer-events: none;
    }
    .poll-row {
      position: relative; z-index: 1; display: flex; justify-content: space-between;
      font-size: 12.5px; font-weight: 600; color: var(--text);
    }
    .poll-foot { font-size: 11.5px; color: var(--muted); margin-top: 2px; }

    .team-list { display: flex; flex-direction: column; gap: 9px; }
    .team-row { display: flex; align-items: center; gap: 9px; }
    .avatar-wrap { position: relative; }
    .online-dot {
      position: absolute; right: -1px; bottom: -1px; width: 10px; height: 10px;
      border-radius: 50%; background: #10b981; border: 2px solid #fff;
    }
    .team-name { font-size: 12.5px; font-weight: 600; line-height: 1.2; }
    .team-role { font-size: 11px; color: var(--muted); }

    /* ---- Toast ---- */
    .toast-wrap {
      position: fixed; right: 20px; bottom: 20px; z-index: 140;
      display: flex; flex-direction: column; gap: 8px; max-width: 360px;
    }
    .toast {
      background: #0f172a; color: #fff; padding: 11px 14px; border-radius: 10px;
      font-size: 13px; border-left: 4px solid #3b82f6;
      box-shadow: var(--shadow-lg);
    }
    .toast.ok { border-left-color: #10b981; }
    .toast.warn { border-left-color: #f59e0b; }
    .toast.bad { border-left-color: #ef4444; }

    /* ---- Hidden Modals (Admin Login + Admin Console) ---- */
    .backdrop {
      position: fixed; inset: 0; z-index: 120;
      background: rgba(15, 23, 42, 0.56);
      backdrop-filter: blur(4px);
      display: none; align-items: center; justify-content: center; padding: 20px;
    }
    .backdrop.open { display: flex; }

    .login-card {
      width: 100%; max-width: 360px; background: #fff; border-radius: 16px;
      padding: 24px; box-shadow: var(--shadow-lg); border: 1px solid var(--border);
    }
    .login-card h3 { margin: 0 0 6px; font-size: 18px; }
    .login-card p { margin: 0 0 16px; font-size: 13px; color: var(--muted); }
    .login-card input {
      width: 100%; height: 40px; border-radius: 9px; border: 1px solid var(--border-strong);
      padding: 0 12px; font-size: 14px; outline: none; margin-bottom: 10px;
    }
    .login-card input:focus { border-color: var(--primary); }
    .login-err { font-size: 12.5px; color: var(--bad); margin-bottom: 10px; min-height: 16px; }
    .login-actions { display: flex; gap: 8px; justify-content: flex-end; }
    .btn-ghost {
      height: 36px; padding: 0 14px; border-radius: 8px;
      border: 1px solid var(--border); background: #fff; color: var(--text-2);
      font-size: 13px; font-weight: 600; cursor: pointer;
    }
    .btn-dark {
      height: 36px; padding: 0 16px; border-radius: 8px;
      border: none; background: #0f172a; color: #fff;
      font-size: 13px; font-weight: 600; cursor: pointer;
    }

    .admin-shell {
      width: 100%; max-width: 1080px; max-height: 90vh;
      background: #f8fafc; border-radius: 16px; overflow: hidden;
      display: flex; flex-direction: column; box-shadow: var(--shadow-lg);
      border: 1px solid #334155;
    }
    .admin-head {
      background: #0f172a; color: #fff; padding: 15px 22px;
      display: flex; align-items: center; justify-content: space-between;
      flex-wrap: wrap; gap: 12px;
    }
    .admin-title { font-size: 16px; font-weight: 700; display: flex; align-items: center; gap: 9px; }
    .admin-sub { font-size: 12px; color: #94a3b8; margin-top: 2px; }
    .admin-head-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .admin-pill {
      display: inline-flex; align-items: center; gap: 7px;
      padding: 5px 11px; border-radius: 999px; font-size: 12px; font-weight: 600;
      background: #1e293b; border: 1px solid #334155; color: #e2e8f0; text-decoration: none;
    }
    .dot { width: 8px; height: 8px; border-radius: 50%; background: #94a3b8; }
    .dot.online { background: #10b981; }
    .dot.offline { background: #ef4444; }
    .admin-btn-top {
      padding: 6px 12px; border-radius: 8px; font-size: 12px; font-weight: 600;
      background: #2563eb; color: #fff; border: none; cursor: pointer; text-decoration: none;
    }
    .admin-btn-top.sec { background: #334155; }

    .admin-body { padding: 18px 22px 24px; overflow-y: auto; display: flex; flex-direction: column; gap: 16px; }
    .admin-controls {
      background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 13px 16px;
      display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;
    }
    .switch { position: relative; display: inline-block; width: 44px; height: 24px; flex-shrink: 0; }
    .switch input { opacity: 0; width: 0; height: 0; }
    .slider {
      position: absolute; inset: 0; cursor: pointer; background: #cbd5e1;
      border-radius: 999px; transition: background 0.18s;
    }
    .slider::before {
      content: ""; position: absolute; width: 18px; height: 18px; left: 3px; top: 3px;
      border-radius: 50%; background: #fff; transition: transform 0.18s;
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
    }
    .switch input:checked + .slider { background: #059669; }
    .switch input:checked + .slider::before { transform: translateX(20px); }

    .kpi-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
    @media (max-width: 720px) { .kpi-grid { grid-template-columns: repeat(2, 1fr); } }
    .kpi-card {
      background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 12px 15px;
    }
    .kpi-val { font-size: 24px; font-weight: 800; line-height: 1.1; }
    .kpi-val.ok { color: var(--ok); }
    .kpi-val.warn { color: var(--warn); }
    .kpi-val.bad { color: var(--bad); }
    .kpi-lbl { font-size: 12px; color: var(--muted); margin-top: 3px; font-weight: 600; }

    .admin-tabs { display: flex; gap: 8px; flex-wrap: wrap; }
    .atab {
      border: 1px solid var(--border); background: #fff; color: var(--text-2);
      padding: 8px 14px; border-radius: 9px; font-size: 13px; font-weight: 600; cursor: pointer;
    }
    .atab.active { background: #0f172a; color: #fff; border-color: #0f172a; }

    .adm-item {
      background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 15px;
      margin-bottom: 12px;
    }
    .adm-item-head {
      display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; flex-wrap: wrap;
      margin-bottom: 8px;
    }
    .chip {
      font-size: 11.5px; font-weight: 700; padding: 3px 10px; border-radius: 999px; border: 1px solid;
    }
    .chip.allow { background: var(--ok-bg); color: var(--ok-text); border-color: var(--ok-border); }
    .chip.flag { background: var(--warn-bg); color: var(--warn-text); border-color: var(--warn-border); }
    .chip.block { background: var(--bad-bg); color: var(--bad-text); border-color: var(--bad-border); }
    .chip.raw { background: #f1f5f9; color: #475569; border-color: #cbd5e1; }

    .adm-preview { margin: 8px 0 10px; }
    .adm-preview img, .adm-preview video {
      max-width: 100%; max-height: 240px; border-radius: 9px; border: 1px solid var(--border); display: block;
    }
    .adm-preview audio { width: 100%; }

    .bars-grid {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 9px; margin: 10px 0;
    }
    .bar-label { display: flex; justify-content: space-between; font-size: 11.5px; font-weight: 600; color: #475569; margin-bottom: 3px; }
    .bar-track { height: 7px; border-radius: 999px; background: #e2e8f0; overflow: hidden; }
    .bar-fill { height: 100%; border-radius: 999px; }
    .bar-fill.low { background: #10b981; }
    .bar-fill.mid { background: #f59e0b; }
    .bar-fill.high { background: #ef4444; }

    .adm-tech {
      padding-top: 9px; border-top: 1px dashed var(--border-strong);
      display: flex; flex-wrap: wrap; gap: 8px 16px; font-size: 11.5px; color: var(--muted);
    }
    .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
    .copy-hash {
      border: none; background: #e2e8f0; color: #1e293b; padding: 1px 6px;
      border-radius: 5px; font-size: 11px; font-weight: 600; cursor: pointer; margin-left: 4px;
    }
    .mod-bar { margin-top: 11px; display: flex; gap: 8px; flex-wrap: wrap; }
    .mod-btn {
      padding: 7px 13px; border-radius: 8px; font-size: 12.5px; font-weight: 700;
      cursor: pointer; border: 1px solid;
    }
    .mod-btn.ok { background: var(--ok-bg); color: var(--ok-text); border-color: var(--ok-border); }
    .mod-btn.no { background: var(--bad-bg); color: var(--bad-text); border-color: var(--bad-border); }
  </style>
</head>
<body>

  <!-- Верхняя панель обычного корпоративного портала -->
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand" href="#top" onclick="event.preventDefault(); setView('ALL');">
        <div class="brand-mark">В</div>
        <div>
          <div class="brand-name">Вектор</div>
          <div class="brand-sub">Корпоративный портал</div>
        </div>
      </a>

      <div class="search-box">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>
        </svg>
        <input id="searchInput" type="search" placeholder="Поиск по новостям, коллегам и файлам..." />
      </div>

      <div class="profile-menu-wrap">
        <button id="profileTrigger" type="button" class="profile-trigger" aria-expanded="false">
          <div id="topAvatar" class="avatar sm" style="background:#2563eb">АС</div>
          <span id="topName" class="profile-trigger-name">Анна Смирнова</span>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="2"><path d="m6 9 6 6 6-6"/></svg>
        </button>
        <div id="profileDropdown" class="profile-dropdown">
          <div class="dd-label">Переключить сотрудника</div>
          <div id="profileSwitchList"></div>
        </div>
      </div>
    </div>
  </header>

  <main class="shell" id="top">
    <!-- Левая колонка -->
    <aside class="sticky-col">
      <div class="card card-pad">
        <div class="me-row">
          <div id="sideAvatar" class="avatar lg" style="background:#2563eb">АС</div>
          <div>
            <div id="sideName" class="me-name">Анна Смирнова</div>
            <div id="sideRole" class="me-role">Отдел маркетинга</div>
          </div>
        </div>
        <div class="me-meta">
          <span>Локация</span>
          <b>Главный офис · 4 эт.</b>
        </div>
      </div>

      <nav class="card nav-list" aria-label="Разделы портала">
        <button class="nav-btn active" data-view="ALL">
          <span class="nav-btn-left">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 22h16a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v16a2 2 0 0 1-2 2Zm0 0a2 2 0 0 1-2-2v-9c0-1.1.9-2 2-2h2"/><path d="M18 14h-8"/><path d="M15 18h-5"/><path d="M10 6h8v4h-8V6Z"/></svg>
            Лента новостей
          </span>
        </button>
        <button class="nav-btn" data-view="corporate_portal">
          <span class="nav-btn-left">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>
            Объявления
          </span>
        </button>
        <button class="nav-btn" data-view="internal_chat">
          <span class="nav-btn-left">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
            Рабочие обсуждения
          </span>
        </button>
        <button class="nav-btn" data-view="BOOKMARKS">
          <span class="nav-btn-left">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/></svg>
            Закладки
          </span>
          <span id="cntBookmarks" class="nav-count">0</span>
        </button>
        <button class="nav-btn" data-view="MINE">
          <span class="nav-btn-left">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="8" r="4"/><path d="M4 21v-1a6 6 0 0 1 12 0v1"/></svg>
            Мои публикации
          </span>
          <span id="cntPending" class="nav-count" style="display:none;background:#fef3c7;color:#92400e;">0</span>
        </button>
      </nav>

      <!-- Неприметная подпись + единственная скрытая кнопка (замочек) -->
      <div class="sidebar-foot">
        <span>© 2026 ООО «Вектор» · v4.2</span>
        <button id="adminTriggerBtn" type="button" class="subtle-lock" title="Служебный вход" aria-label="Служебный вход">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
            <rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>
          </svg>
        </button>
      </div>
    </aside>

    <!-- Центральная лента -->
    <section class="center-col">
      <div id="composerCard" class="card composer">
        <form id="postForm">
          <div class="composer-row">
            <div id="composerAvatar" class="avatar" style="background:#2563eb">АС</div>
            <div class="composer-body">
              <textarea id="captionInput" placeholder="Поделитесь новостью, фото с мероприятия или рабочей заметкой..."></textarea>

              <input id="fileInput" type="file" accept="image/*,audio/*,video/*" hidden />
              <div id="previewBox" class="preview-box">
                <div class="preview-top">
                  <div style="min-width:0">
                    <div id="previewName" class="preview-name"></div>
                    <div id="previewSize" class="preview-size"></div>
                  </div>
                  <button id="removeFileBtn" type="button" class="remove-file" title="Убрать вложение">×</button>
                </div>
                <div id="previewMedia"></div>
              </div>
            </div>
          </div>

          <div class="composer-bar">
            <div class="composer-tools">
              <button id="attachBtn" type="button" class="attach-btn">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48"/></svg>
                Прикрепить файл
              </button>
              <select id="channelSelect" class="channel-sel" aria-label="Раздел публикации">
                <option value="corporate_portal">В объявления</option>
                <option value="internal_chat">В обсуждения</option>
                <option value="kyc_gateway">Партнёрский раздел</option>
              </select>
            </div>
            <button id="publishBtn" type="submit" class="publish-btn">
              <span>Опубликовать</span>
            </button>
          </div>
          <div id="composerMsg" class="composer-msg"></div>
        </form>
      </div>

      <div class="feed-head">
        <div>
          <div id="feedTitle" class="feed-title">Лента новостей</div>
          <div id="feedSub" class="feed-sub">Актуальные события и объявления команды</div>
        </div>
      </div>

      <div id="feedList" style="display:flex; flex-direction:column; gap:14px;"></div>
    </section>

    <!-- Правая колонка -->
    <aside class="sticky-col right-col">
      <div class="card card-pad">
        <h3 class="card-title">Ближайшие события</h3>
        <div class="event-list">
          <div class="event-item">
            <div class="event-date"><span class="d">29</span><span class="m">дек</span></div>
            <div>
              <div class="event-name">Короткая планерка</div>
              <div class="event-sub">Пн · 10:00 · Переговорная 2</div>
            </div>
          </div>
          <div class="event-item">
            <div class="event-date"><span class="d">02</span><span class="m">янв</span></div>
            <div>
              <div class="event-name">Пятничный кофе-дей</div>
              <div class="event-sub">Пт · 15:30 · Лаунж, 4 эт.</div>
            </div>
          </div>
          <div class="event-item">
            <div class="event-date"><span class="d">06</span><span class="m">янв</span></div>
            <div>
              <div class="event-name">Сдача отчётов за месяц</div>
              <div class="event-sub">Вт · до 17:00 · Каб. 208</div>
            </div>
          </div>
        </div>
      </div>

      <div class="card card-pad">
        <h3 class="card-title">Опрос команды</h3>
        <div id="pollBox"></div>
      </div>

      <div class="card card-pad">
        <h3 class="card-title">Коллеги онлайн</h3>
        <div class="team-list">
          <div class="team-row">
            <div class="avatar-wrap"><div class="avatar sm" style="background:#0369a1">АМ</div><span class="online-dot"></span></div>
            <div><div class="team-name">Алексей Морозов</div><div class="team-role">Операционный директор</div></div>
          </div>
          <div class="team-row">
            <div class="avatar-wrap"><div class="avatar sm" style="background:#7c3aed">ОК</div><span class="online-dot"></span></div>
            <div><div class="team-name">Ольга Ковалёва</div><div class="team-role">HR-отдел</div></div>
          </div>
          <div class="team-row">
            <div class="avatar-wrap"><div class="avatar sm" style="background:#be123c">НГ</div><span class="online-dot"></span></div>
            <div><div class="team-name">Наталья Громова</div><div class="team-role">Бухгалтерия</div></div>
          </div>
          <div class="team-row">
            <div class="avatar-wrap"><div class="avatar sm" style="background:#b45309">ДВ</div><span class="online-dot"></span></div>
            <div><div class="team-name">Дмитрий Волков</div><div class="team-role">Отдел разработки</div></div>
          </div>
        </div>
      </div>
    </aside>
  </main>

  <!-- Скрытая модалка входа администратора -->
  <div id="loginBackdrop" class="backdrop" role="dialog" aria-modal="true" aria-label="Служебный вход">
    <form id="adminLoginForm" class="login-card">
      <h3>Служебный вход</h3>
      <p>Введите пароль для доступа к внутренней панели модерации и аудита.</p>
      <input id="adminPasswordInput" type="password" placeholder="Пароль" autocomplete="off" required />
      <div id="adminLoginErr" class="login-err"></div>
      <div class="login-actions">
        <button id="cancelLoginBtn" type="button" class="btn-ghost">Отмена</button>
        <button type="submit" class="btn-dark">Войти</button>
      </div>
    </form>
  </div>

  <!-- Скрытая консоль администратора / ИБ -->
  <div id="adminBackdrop" class="backdrop" role="dialog" aria-modal="true" aria-label="Служебная консоль">
    <div class="admin-shell">
      <div class="admin-head">
        <div>
          <div class="admin-title">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#60a5fa" stroke-width="2.2"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>
            Служебная консоль · Media Guard Agent v2.1
          </div>
          <div class="admin-sub">Скрытая Inline-интеграция корпоративного портала «Вектор»</div>
        </div>
        <div class="admin-head-right">
          <div class="admin-pill">
            <span id="admDot" class="dot"></span>
            <span id="admAgentState">Проверка...</span>
          </div>
          <a id="admAgentLink" class="admin-btn-top" href="http://127.0.0.1:8000" target="_blank" rel="noopener">Панель шлюза →</a>
          <button id="admCloseBtn" type="button" class="admin-btn-top sec">Скрыть</button>
          <button id="admLogoutBtn" type="button" class="admin-btn-top sec">Выйти</button>
        </div>
      </div>

      <div class="admin-body">
        <div class="admin-controls">
          <div>
            <div style="font-size:13.5px;font-weight:700;">Автоматический перехват вложений (Inline)</div>
            <div id="admProtDesc" style="font-size:12px;color:#64748b;">Все загружаемые фото, аудио и видео проверяются шлюзом до публикации.</div>
          </div>
          <label class="switch" title="Включить или выключить скрытую проверку">
            <input id="admProtectToggle" type="checkbox" checked />
            <span class="slider"></span>
          </label>
        </div>

        <div class="kpi-grid">
          <div class="kpi-card"><div id="admKpiChecked" class="kpi-val">0</div><div class="kpi-lbl">Проверено агентом</div></div>
          <div class="kpi-card"><div id="admKpiAllow" class="kpi-val ok">0</div><div class="kpi-lbl">Пропущено (ALLOW)</div></div>
          <div class="kpi-card"><div id="admKpiFlag" class="kpi-val warn">0</div><div class="kpi-lbl">Карантин (FLAG)</div></div>
          <div class="kpi-card"><div id="admKpiBlock" class="kpi-val bad">0</div><div class="kpi-lbl">Перехвачено (BLOCK)</div></div>
        </div>

        <div class="admin-tabs">
          <button type="button" class="atab active" data-atab="FLAG">Карантин (<span id="admCntFlag">0</span>)</button>
          <button type="button" class="atab" data-atab="BLOCK">Блокировки (<span id="admCntBlock">0</span>)</button>
          <button type="button" class="atab" data-atab="JOURNAL">Журнал проверок (<span id="admCntJournal">0</span>)</button>
        </div>

        <div id="admList"></div>
      </div>
    </div>
  </div>

  <div id="toastWrap" class="toast-wrap" aria-live="polite"></div>

  <script>
    const USERS = [
      { name: "Анна Смирнова", role: "Отдел маркетинга", initials: "АС", color: "#2563eb" },
      { name: "Сергей Лебедев", role: "Отдел продаж", initials: "СЛ", color: "#0f766e" },
      { name: "Ольга Ковалёва", role: "HR-отдел", initials: "ОК", color: "#7c3aed" },
      { name: "Дмитрий Волков", role: "Отдел разработки", initials: "ДВ", color: "#b45309" }
    ];
    const CHANNEL_LABELS = {
      corporate_portal: "Объявления",
      internal_chat: "Обсуждения",
      kyc_gateway: "Партнёрский раздел"
    };
    const SCORE_LABELS = {
      image_ai: "ИИ-генерация кадра",
      face_deepfake: "Дипфейк лица",
      audio_spoof: "Синтез речи",
      metadata_anomaly: "Метаданные"
    };

    let currentUser = USERS[0];
    let publicPosts = [];
    let pendingMine = [];
    let activeView = "ALL";
    let searchQuery = "";
    let selectedFile = null;
    let previewUrl = null;
    const expandedComments = new Set(["seed_ops_01"]);

    // Служебная сессия хранится только в оперативной памяти вкладки
    let adminToken = null;
    let adminData = null;
    let activeAdminTab = "FLAG";
    let adminPollTimer = null;

    function esc(v) {
      return String(v ?? "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
    }

    function pct(v) {
      return (v === null || v === undefined) ? "—" : Math.round(Number(v) * 1000) / 10 + "%";
    }

    function formatBytes(b) {
      if (b < 1024) return b + " Б";
      if (b < 1024 * 1024) return (b / 1024).toFixed(1) + " КБ";
      return (b / (1024 * 1024)).toFixed(2) + " МБ";
    }

    function showToast(kind, text) {
      const wrap = document.getElementById("toastWrap");
      const el = document.createElement("div");
      el.className = "toast " + (kind || "");
      el.textContent = text;
      wrap.appendChild(el);
      setTimeout(() => {
        el.style.transition = "opacity 0.25s, transform 0.25s";
        el.style.opacity = "0";
        el.style.transform = "translateY(6px)";
        setTimeout(() => el.remove(), 260);
      }, 4200);
    }

    function setComposerMsg(kind, text) {
      const el = document.getElementById("composerMsg");
      if (!text) { el.className = "composer-msg"; el.textContent = ""; return; }
      el.className = "composer-msg show " + kind;
      el.textContent = text;
    }

    function applyUserUI() {
      ["topAvatar", "sideAvatar", "composerAvatar"].forEach(id => {
        const node = document.getElementById(id);
        node.textContent = currentUser.initials;
        node.style.background = currentUser.color;
      });
      document.getElementById("topName").textContent = currentUser.name;
      document.getElementById("sideName").textContent = currentUser.name;
      document.getElementById("sideRole").textContent = currentUser.role;

      const list = document.getElementById("profileSwitchList");
      list.innerHTML = USERS.map(u => `
        <button type="button" class="dd-item ${u.name === currentUser.name ? "active" : ""}" data-switch-user="${esc(u.name)}">
          <span class="avatar sm" style="background:${esc(u.color)}">${esc(u.initials)}</span>
          <span>${esc(u.name)}<span class="dd-sub">${esc(u.role)}</span></span>
        </button>
      `).join("");
    }

    function setView(view) {
      activeView = view;
      document.querySelectorAll("[data-view]").forEach(btn => {
        btn.classList.toggle("active", btn.dataset.view === view);
      });
      const titles = {
        ALL: ["Лента новостей", "Актуальные события и объявления команды"],
        corporate_portal: ["Объявления", "Официальные новости и материалы компании"],
        internal_chat: ["Рабочие обсуждения", "Заметки и вопросы по текущим задачам"],
        BOOKMARKS: ["Закладки", "Публикации, которые вы сохранили"],
        MINE: ["Мои публикации", "Ваши записи и материалы на проверке"]
      };
      document.getElementById("feedTitle").textContent = titles[view][0];
      document.getElementById("feedSub").textContent = titles[view][1];
      renderFeed();
    }

    function renderFeed() {
      const bmCount = publicPosts.filter(p => p.bookmarked).length;
      document.getElementById("cntBookmarks").textContent = bmCount;

      const pendBadge = document.getElementById("cntPending");
      if (pendingMine.length > 0) {
        pendBadge.textContent = pendingMine.length;
        pendBadge.style.display = "inline-block";
      } else {
        pendBadge.style.display = "none";
      }

      let items = [];
      if (activeView === "ALL") {
        items = [...publicPosts];
      } else if (activeView === "BOOKMARKS") {
        items = publicPosts.filter(p => p.bookmarked);
      } else if (activeView === "MINE") {
        items = [...pendingMine, ...publicPosts.filter(p => p.author === currentUser.name)];
      } else {
        items = publicPosts.filter(p => p.source === activeView);
      }

      const q = searchQuery.trim().toLowerCase();
      if (q) {
        items = items.filter(p =>
          (p.author || "").toLowerCase().includes(q) ||
          (p.caption || "").toLowerCase().includes(q) ||
          (p.filename || "").toLowerCase().includes(q)
        );
      }

      items.sort((a, b) => (b.pending ? 1 : 0) - (a.pending ? 1 : 0) || (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0));

      const container = document.getElementById("feedList");
      if (!items.length) {
        container.innerHTML = `<div class="card empty"><strong>Здесь пока ничего нет</strong>Попробуйте переключить раздел или опубликовать новую запись.</div>`;
        return;
      }

      container.innerHTML = items.map(p => {
        const isOwn = p.author === currentUser.name;
        let mediaHtml = "";
        if (p.pending) {
          mediaHtml = `<div class="pending-file-box">Вложение «${esc(p.filename)}» ожидает подтверждения перед публикацией в общей ленте.</div>`;
        } else if (p.media_type === "image") {
          const isSvg = (p.filename || "").toLowerCase().endsWith(".svg");
          mediaHtml = `<div class="post-media ${isSvg ? "svg-media" : ""}"><img src="/api/media/${encodeURIComponent(p.id)}" alt="${esc(p.filename)}" loading="lazy" /></div>`;
        } else if (p.media_type === "video") {
          mediaHtml = `<div class="post-media"><video src="/api/media/${encodeURIComponent(p.id)}" controls preload="metadata"></video></div>`;
        } else if (p.media_type === "audio") {
          mediaHtml = `<div class="post-audio"><div class="post-audio-name">${esc(p.filename)}</div><audio src="/api/media/${encodeURIComponent(p.id)}" controls preload="metadata"></audio></div>`;
        }

        const comments = p.comments || [];
        const commentsOpen = expandedComments.has(p.id);
        const footerHtml = !p.pending ? `
          <div class="post-actions">
            <div class="act-group">
              <button type="button" class="act-btn ${p.liked ? "liked" : ""}" data-action="like" data-id="${esc(p.id)}">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="${p.liked ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/></svg>
                <span>${p.likes || 0}</span>
              </button>
              <button type="button" class="act-btn" data-action="comments" data-id="${esc(p.id)}">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
                <span>${comments.length}</span>
              </button>
            </div>
            <button type="button" class="act-btn ${p.bookmarked ? "saved" : ""}" data-action="bookmark" data-id="${esc(p.id)}">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="${p.bookmarked ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2"><path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/></svg>
              <span>${p.bookmarked ? "Сохранено" : "В закладки"}</span>
            </button>
          </div>
          ${commentsOpen ? `
            <div class="comments-box">
              ${comments.map(c => `
                <div class="comment-item">
                  <div class="avatar sm" style="background:${esc(c.color || '#2563eb')}">${esc(c.initials || 'СП')}</div>
                  <div class="comment-bubble">
                    <div class="comment-head"><span class="comment-author">${esc(c.author)}</span><span class="comment-time">${esc(c.time)}</span></div>
                    <div>${esc(c.text)}</div>
                  </div>
                </div>
              `).join("")}
              <form class="comment-form" data-comment-form="${esc(p.id)}">
                <input type="text" name="text" placeholder="Написать комментарий..." required />
                <button type="submit">Отправить</button>
              </form>
            </div>
          ` : ""}
        ` : "";

        return `
          <article class="card post">
            ${p.pinned ? `<div class="pinned-tag">Закреплённое объявление</div>` : ""}
            <div class="post-head">
              <div class="post-author-row">
                <div class="avatar" style="background:${esc(p.avatar_color)}">${esc(p.initials)}</div>
                <div>
                  <div class="post-author">${esc(p.author)}</div>
                  <div class="post-meta">${esc(p.role)}<span class="sep">·</span>${esc(p.created_at)}<span class="sep">·</span>${esc(CHANNEL_LABELS[p.source] || p.source)}</div>
                </div>
              </div>
              <div style="display:flex;align-items:center;gap:6px">
                ${p.pending ? `<span class="pending-tag">На проверке</span>` : ""}
                ${isOwn ? `<button type="button" class="icon-btn" data-action="delete" data-id="${esc(p.id)}" title="Удалить публикацию"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/></svg></button>` : ""}
              </div>
            </div>
            ${p.caption ? `<div class="post-text">${esc(p.caption)}</div>` : ""}
            ${mediaHtml}
            ${footerHtml}
          </article>
        `;
      }).join("");
    }

    async function loadPosts() {
      const res = await fetch(`/api/posts?viewer=${encodeURIComponent(currentUser.name)}`);
      const data = await res.json();
      publicPosts = data.items || [];
      pendingMine = data.pending || [];
      renderFeed();
    }

    async function loadPoll() {
      const res = await fetch(`/api/poll?viewer=${encodeURIComponent(currentUser.name)}`);
      const p = await res.json();
      const total = p.total || 0;
      document.getElementById("pollBox").innerHTML = `
        <div class="poll-q">${esc(p.question)}</div>
        ${p.options.map(o => {
          const share = total ? Math.round((o.votes / total) * 100) : 0;
          return `<button type="button" class="poll-opt ${p.selected === o.id ? "selected" : ""}" data-vote="${esc(o.id)}">
            <div class="poll-fill" style="width:${share}%"></div>
            <div class="poll-row"><span>${esc(o.label)}</span><span>${share}%</span></div>
          </button>`;
        }).join("")}
        <div class="poll-foot">Проголосовало: ${total}</div>
      `;
    }

    function clearFile() {
      selectedFile = null;
      document.getElementById("fileInput").value = "";
      if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
      document.getElementById("previewBox").classList.remove("show");
      document.getElementById("previewMedia").innerHTML = "";
    }

    function pickFile(file) {
      if (!file) return;
      selectedFile = file;
      setComposerMsg("", "");
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = URL.createObjectURL(file);
      document.getElementById("previewName").textContent = file.name;
      document.getElementById("previewSize").textContent = formatBytes(file.size);
      const wrap = document.getElementById("previewMedia");
      if (file.type.startsWith("image/")) wrap.innerHTML = `<img src="${previewUrl}" alt="Предпросмотр" />`;
      else if (file.type.startsWith("video/")) wrap.innerHTML = `<video src="${previewUrl}" controls></video>`;
      else if (file.type.startsWith("audio/")) wrap.innerHTML = `<audio src="${previewUrl}" controls></audio>`;
      else wrap.innerHTML = "";
      document.getElementById("previewBox").classList.add("show");
    }

    // ---- Служебная скрытая консоль ----
    function openAdminEntry() {
      if (adminToken) {
        document.getElementById("adminBackdrop").classList.add("open");
        loadAdminOverview();
        if (!adminPollTimer) adminPollTimer = setInterval(loadAdminOverview, 6000);
      } else {
        document.getElementById("adminLoginErr").textContent = "";
        document.getElementById("adminPasswordInput").value = "";
        document.getElementById("loginBackdrop").classList.add("open");
        setTimeout(() => document.getElementById("adminPasswordInput").focus(), 40);
      }
    }

    function hideAdminOverlay() {
      document.getElementById("adminBackdrop").classList.remove("open");
      if (adminPollTimer) { clearInterval(adminPollTimer); adminPollTimer = null; }
    }

    async function loadAdminOverview() {
      if (!adminToken) return;
      const res = await fetch("/api/admin/overview", { headers: { "X-Admin-Token": adminToken } });
      if (res.status === 401) {
        adminToken = null;
        hideAdminOverlay();
        return;
      }
      adminData = await res.json();
      renderAdmin();
    }

    function renderAdminBars(scores) {
      const entries = Object.entries(scores || {}).filter(([, v]) => v !== null && v !== undefined);
      if (!entries.length) return "";
      return `<div class="bars-grid">${entries.map(([k, v]) => {
        const n = Math.max(0, Math.min(1, Number(v)));
        const cls = n >= 0.80 ? "high" : (n >= 0.50 ? "mid" : "low");
        return `<div>
          <div class="bar-label"><span>${esc(SCORE_LABELS[k] || k)}</span><span>${pct(n)}</span></div>
          <div class="bar-track"><div class="bar-fill ${cls}" style="width:${Math.round(n * 100)}%"></div></div>
        </div>`;
      }).join("")}</div>`;
    }

    function renderAdmin() {
      if (!adminData) return;
      document.getElementById("admDot").className = "dot " + (adminData.agent_online ? "online" : "offline");
      document.getElementById("admAgentState").textContent = adminData.agent_online ? "Шлюз подключён" : "Шлюз недоступен";
      document.getElementById("admAgentLink").href = adminData.agent_url;

      const protToggle = document.getElementById("admProtectToggle");
      protToggle.checked = adminData.protection_enabled;
      document.getElementById("admProtDesc").textContent = adminData.protection_enabled
        ? "Все загружаемые фото, аудио и видео скрытно проверяются шлюзом до публикации."
        : "Внимание: скрытый контроль отключён — вложения попадают в ленту напрямую.";

      document.getElementById("admKpiChecked").textContent = adminData.stats.checked;
      document.getElementById("admKpiAllow").textContent = adminData.stats.allow;
      document.getElementById("admKpiFlag").textContent = adminData.stats.flag;
      document.getElementById("admKpiBlock").textContent = adminData.stats.block;
      document.getElementById("admCntFlag").textContent = adminData.quarantine.length;
      document.getElementById("admCntBlock").textContent = adminData.blocked.length;
      document.getElementById("admCntJournal").textContent = adminData.journal.length;

      let list = [];
      if (activeAdminTab === "FLAG") list = adminData.quarantine;
      else if (activeAdminTab === "BLOCK") list = adminData.blocked;
      else list = adminData.journal;

      const box = document.getElementById("admList");
      if (!list.length) {
        box.innerHTML = `<div class="adm-item" style="text-align:center;color:#64748b">Записей в этом разделе пока нет.</div>`;
        return;
      }

      box.innerHTML = list.map(p => {
        let chipCls = "raw", chipTxt = "БЕЗ ПРОВЕРКИ";
        if (p.checked) {
          if (p.status === "ALLOW") { chipCls = "allow"; chipTxt = `ALLOW · риск ${pct(p.risk_score)}`; }
          if (p.status === "FLAG")  { chipCls = "flag";  chipTxt = `FLAG · риск ${pct(p.risk_score)}`; }
          if (p.status === "BLOCK") { chipCls = "block"; chipTxt = `BLOCK · риск ${pct(p.risk_score)}`; }
        }

        let mediaPrev = "";
        if (p.status === "BLOCK") {
          mediaPrev = `<div style="font-size:12.5px;color:#991b1b;background:#fef2f2;border:1px solid #fecaca;padding:8px 11px;border-radius:8px;margin:6px 0">Исходный файл не сохранён в хранилище портала.</div>`;
        } else if (p.has_media && adminToken) {
          const url = `/api/admin/media/${encodeURIComponent(p.id)}?token=${encodeURIComponent(adminToken)}`;
          if (p.media_type === "image") mediaPrev = `<div class="adm-preview"><img src="${url}" alt="${esc(p.filename)}" /></div>`;
          else if (p.media_type === "video") mediaPrev = `<div class="adm-preview"><video src="${url}" controls></video></div>`;
          else if (p.media_type === "audio") mediaPrev = `<div class="adm-preview"><audio src="${url}" controls></audio></div>`;
        }

        const tech = [];
        if (p.event_id) tech.push(`<span>event_id: <b class="mono">${esc(p.event_id)}</b></span>`);
        if (p.processing_ms !== null && p.processing_ms !== undefined) tech.push(`<span>Время: <b>${esc(p.processing_ms)} мс</b></span>`);
        if (p.details && p.details.resolution) tech.push(`<span>Размер: <b>${esc(p.details.resolution)}</b></span>`);
        if (p.details && p.details.faces_detected !== undefined && p.details.faces_detected !== null) tech.push(`<span>Лиц: <b>${esc(p.details.faces_detected)}</b></span>`);
        if (p.sha256) {
          tech.push(`<span>SHA-256: <b class="mono">${esc(p.sha256.slice(0, 14))}…</b><button type="button" class="copy-hash" data-adm="copy" data-hash="${esc(p.sha256)}">Копировать</button></span>`);
        }

        const modBtns = p.status === "FLAG" ? `
          <div class="mod-bar">
            <button type="button" class="mod-btn ok" data-adm="approve" data-id="${esc(p.id)}">Одобрить и опубликовать в ленту</button>
            <button type="button" class="mod-btn no" data-adm="reject" data-id="${esc(p.id)}">Отклонить и удалить файл</button>
          </div>` : "";

        return `
          <div class="adm-item">
            <div class="adm-item-head">
              <div>
                <div style="font-size:14px;font-weight:700">${esc(p.filename || "(без файла)")} <span style="font-weight:400;color:#64748b">· ${esc(p.author)}</span></div>
                <div style="font-size:12px;color:#64748b">${esc(p.created_at)} · канал: <b>${esc(p.source)}</b></div>
              </div>
              <span class="chip ${chipCls}">${chipTxt}</span>
            </div>
            ${p.caption ? `<div style="font-size:13px;color:#334155;margin-bottom:6px">«${esc(p.caption)}»</div>` : ""}
            ${mediaPrev}
            <div style="font-size:12.5px;color:#334155"><b>Причина:</b> ${esc(p.reason || "—")}</div>
            ${renderAdminBars(p.scores)}
            ${tech.length ? `<div class="adm-tech">${tech.join("")}</div>` : ""}
            ${modBtns}
          </div>
        `;
      }).join("");
    }

    // ---- Привязка событий ----
    document.getElementById("profileTrigger").addEventListener("click", (e) => {
      e.stopPropagation();
      document.getElementById("profileDropdown").classList.toggle("open");
    });
    document.addEventListener("click", () => {
      document.getElementById("profileDropdown").classList.remove("open");
    });
    document.getElementById("profileDropdown").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-switch-user]");
      if (!btn) return;
      const found = USERS.find(u => u.name === btn.dataset.switchUser);
      if (found) {
        currentUser = found;
        applyUserUI();
        loadPosts();
        loadPoll();
      }
      document.getElementById("profileDropdown").classList.remove("open");
    });

    document.querySelectorAll("[data-view]").forEach(btn => {
      btn.addEventListener("click", () => setView(btn.dataset.view));
    });
    document.getElementById("searchInput").addEventListener("input", (e) => {
      searchQuery = e.target.value;
      renderFeed();
    });

    const composerCard = document.getElementById("composerCard");
    const fileInput = document.getElementById("fileInput");
    document.getElementById("attachBtn").addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", () => pickFile(fileInput.files[0]));
    document.getElementById("removeFileBtn").addEventListener("click", clearFile);
    composerCard.addEventListener("dragover", (e) => { e.preventDefault(); composerCard.classList.add("dragover"); });
    composerCard.addEventListener("dragleave", () => composerCard.classList.remove("dragover"));
    composerCard.addEventListener("drop", (e) => {
      e.preventDefault();
      composerCard.classList.remove("dragover");
      if (e.dataTransfer.files.length) pickFile(e.dataTransfer.files[0]);
    });

    document.getElementById("postForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const caption = document.getElementById("captionInput").value.trim();
      if (!caption && !selectedFile) {
        setComposerMsg("warn", "Напишите текст или прикрепите файл.");
        return;
      }
      setComposerMsg("", "");
      const btn = document.getElementById("publishBtn");
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner"></span><span>Публикация...</span>`;

      const fd = new FormData();
      fd.append("author", currentUser.name);
      fd.append("role", currentUser.role);
      fd.append("caption", caption);
      fd.append("source", document.getElementById("channelSelect").value);
      if (selectedFile) fd.append("file", selectedFile);

      try {
        const res = await fetch("/api/posts", { method: "POST", body: fd });
        const data = await res.json();
        if (!res.ok) {
          setComposerMsg("bad", data.detail || "Не удалось опубликовать запись.");
          return;
        }
        document.getElementById("captionInput").value = "";
        clearFile();
        if (data.result === "published") {
          setComposerMsg("ok", data.message);
          showToast("ok", "Публикация добавлена в ленту");
          setView("ALL");
        } else if (data.result === "pending") {
          setComposerMsg("warn", data.message);
          showToast("warn", "Материал отправлен на проверку");
          setView("MINE");
        } else {
          setComposerMsg("bad", data.message);
          showToast("bad", "Файл не прошёл проверку правил");
        }
        await loadPosts();
        if (adminToken) await loadAdminOverview();
      } catch (err) {
        setComposerMsg("bad", "Ошибка соединения с сервером. Попробуйте позже.");
      } finally {
        btn.disabled = false;
        btn.innerHTML = `<span>Опубликовать</span>`;
      }
    });

    document.getElementById("feedList").addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn) return;
      const act = btn.dataset.action;
      const id = btn.dataset.id;
      if (act === "like") {
        await fetch(`/api/posts/${encodeURIComponent(id)}/like?viewer=${encodeURIComponent(currentUser.name)}`, { method: "POST" });
        await loadPosts();
      } else if (act === "bookmark") {
        await fetch(`/api/posts/${encodeURIComponent(id)}/bookmark?viewer=${encodeURIComponent(currentUser.name)}`, { method: "POST" });
        await loadPosts();
      } else if (act === "comments") {
        if (expandedComments.has(id)) expandedComments.delete(id); else expandedComments.add(id);
        renderFeed();
      } else if (act === "delete") {
        await fetch(`/api/posts/${encodeURIComponent(id)}?viewer=${encodeURIComponent(currentUser.name)}`, { method: "DELETE" });
        showToast("", "Публикация удалена");
        await loadPosts();
        if (adminToken) await loadAdminOverview();
      }
    });

    document.getElementById("feedList").addEventListener("submit", async (e) => {
      const form = e.target.closest("[data-comment-form]");
      if (!form) return;
      e.preventDefault();
      const input = form.querySelector("input[name='text']");
      const text = input.value.trim();
      if (!text) return;
      await fetch(`/api/posts/${encodeURIComponent(form.dataset.commentForm)}/comments`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ author: currentUser.name, text })
      });
      expandedComments.add(form.dataset.commentForm);
      await loadPosts();
    });

    document.getElementById("pollBox").addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-vote]");
      if (!btn) return;
      await fetch("/api/poll/vote", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ option_id: btn.dataset.vote, viewer: currentUser.name })
      });
      await loadPoll();
    });

    // Скрытый вход: маленький замочек внизу слева или Alt + Shift + I
    document.getElementById("adminTriggerBtn").addEventListener("click", openAdminEntry);
    document.addEventListener("keydown", (e) => {
      if (e.altKey && e.shiftKey && e.code === "KeyI") {
        e.preventDefault();
        openAdminEntry();
      } else if (e.key === "Escape") {
        document.getElementById("loginBackdrop").classList.remove("open");
        hideAdminOverlay();
      }
    });
    document.getElementById("cancelLoginBtn").addEventListener("click", () => {
      document.getElementById("loginBackdrop").classList.remove("open");
    });
    document.getElementById("loginBackdrop").addEventListener("click", (e) => {
      if (e.target.id === "loginBackdrop") document.getElementById("loginBackdrop").classList.remove("open");
    });

    document.getElementById("adminLoginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const pw = document.getElementById("adminPasswordInput").value;
      const err = document.getElementById("adminLoginErr");
      err.textContent = "";
      const res = await fetch("/api/admin/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: pw })
      });
      if (!res.ok) {
        err.textContent = "Неверный пароль доступа.";
        return;
      }
      const data = await res.json();
      adminToken = data.token;
      document.getElementById("loginBackdrop").classList.remove("open");
      openAdminEntry();
    });

    document.getElementById("admCloseBtn").addEventListener("click", hideAdminOverlay);
    document.getElementById("admLogoutBtn").addEventListener("click", async () => {
      if (adminToken) {
        await fetch("/api/admin/logout", { method: "POST", headers: { "X-Admin-Token": adminToken } });
      }
      adminToken = null;
      adminData = null;
      hideAdminOverlay();
    });
    document.getElementById("adminBackdrop").addEventListener("click", (e) => {
      if (e.target.id === "adminBackdrop") hideAdminOverlay();
    });
    document.getElementById("admProtectToggle").addEventListener("change", async (e) => {
      if (!adminToken) return;
      await fetch("/api/admin/protection", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Admin-Token": adminToken },
        body: JSON.stringify({ enabled: e.target.checked })
      });
      await loadAdminOverview();
    });
    document.querySelectorAll("[data-atab]").forEach(btn => {
      btn.addEventListener("click", () => {
        activeAdminTab = btn.dataset.atab;
        document.querySelectorAll("[data-atab]").forEach(b => b.classList.toggle("active", b.dataset.atab === activeAdminTab));
        renderAdmin();
      });
    });
    document.getElementById("admList").addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-adm]");
      if (!btn || !adminToken) return;
      const act = btn.dataset.adm;
      if (act === "copy") {
        try { await navigator.clipboard.writeText(btn.dataset.hash); showToast("ok", "SHA-256 скопирован"); }
        catch { showToast("warn", "Не удалось скопировать"); }
        return;
      }
      const url = act === "approve"
        ? `/api/admin/posts/${encodeURIComponent(btn.dataset.id)}/approve`
        : `/api/admin/posts/${encodeURIComponent(btn.dataset.id)}/reject`;
      const res = await fetch(url, { method: "POST", headers: { "X-Admin-Token": adminToken } });
      if (res.ok) {
        showToast(act === "approve" ? "ok" : "bad", act === "approve" ? "Одобрено и опубликовано в ленту" : "Отклонено и удалено");
        await loadAdminOverview();
        await loadPosts();
      }
    });

    applyUserUI();
    loadPosts();
    loadPoll();
  </script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def serve_portal() -> str:
    return INDEX_HTML


if __name__ == "__main__":
    uvicorn.run(app, host=PORTAL_HOST, port=PORTAL_PORT)