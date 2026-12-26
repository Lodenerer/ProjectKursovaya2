from typing import Dict, Optional, Tuple

import config


def evaluate_policy(scores: Dict[str, Optional[float]]) -> Tuple[float, str, str]:
    """
    Вычисляет итоговый взвешенный риск-скор и применяет политику безопасности
    с учётом индивидуальных порогов по модальностям (более строгих для лиц),
    консенсуса и явных маркеров происхождения (C2PA/XMP/EXIF).

    Возвращает: (risk_score, action, reason).
    action: ALLOW | FLAG | BLOCK
    """
    weighted_sum = 0.0
    active_weight = 0.0
    reasons = []
    high_modalities = 0

    metadata_score = scores.get("metadata_anomaly")
    has_explicit_provenance = (
        metadata_score is not None and metadata_score >= config.POLICY_PROVENANCE_BLOCK
    )

    face_score = scores.get("face_deepfake")

    for key, value in scores.items():
        if value is None:
            continue
        weight = config.MODALITY_WEIGHTS.get(key, 0.0)
        if weight <= 0:
            continue

        clamped = max(0.0, min(1.0, float(value)))
        weighted_sum += clamped * weight
        active_weight += weight

        if key != "metadata_anomaly":
            thr = config.MODALITY_HIGH_THRESHOLDS.get(key, 0.75)
            if clamped >= thr:
                high_modalities += 1
                reasons.append(f"{key}={clamped:.2f}")

    if active_weight == 0.0:
        return 0.0, "ALLOW", "Нет активных детекторов для оценки"

    risk_score = round(weighted_sum / active_weight, 4)

    # 1. Явные маркеры ИИ-происхождения в C2PA/XMP/EXIF
    if has_explicit_provenance:
        return (
            max(risk_score, round(float(metadata_score), 4)),
            "BLOCK",
            "Обнаружены явные маркеры ИИ-происхождения в метаданных (C2PA/XMP/EXIF)",
        )

    # 2. Консенсусная блокировка (с защитой от одиночного выброса по лицу)
    can_block_by_face = (
        face_score is not None and float(face_score) >= config.FACE_BLOCK_THRESHOLD
    )
    if risk_score >= config.POLICY_BLOCK_THRESHOLD and (
        (high_modalities >= 2 and (face_score is None or can_block_by_face))
        or risk_score >= config.POLICY_EXTREME_RISK
    ):
        action = "BLOCK"
        reason = (
            "Высокий риск синтетического контента"
            + (f" ({', '.join(reasons)})" if reasons else "")
        )
    # 3. Отправка на ручную модерацию
    elif (
        risk_score >= config.POLICY_FLAG_THRESHOLD
        or high_modalities >= 1
        or (face_score is not None and float(face_score) >= config.FACE_FLAG_THRESHOLD)
    ):
        action = "FLAG"
        reason = (
            "Подозрительный контент — требуется ручная модерация"
            + (f" ({', '.join(reasons)})" if reasons else "")
        )
    else:
        action = "ALLOW"
        reason = "Признаков синтетического вмешательства выше порога не выявлено"

    return risk_score, action, reason
