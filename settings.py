"""Validate settings from the owner panel and deployment environment."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
from uuid import UUID

import content_policy

TONES = {"warm": "Тёплый", "neutral": "Нейтральный", "direct": "Прямой"}
LENGTHS = {"short": "Коротко", "normal": "Подробно"}
PRESETS = {"erudite": "Эрудит", "companion": "Собеседница"}
DEFAULT_MODEL = "grok-4.20-0309-non-reasoning"
DEFAULTS = {
    "name": "Мой помощник", "greeting": "", "tone": "warm", "temperament": 3,
    "length": "short", "traits": "", "system_text": "", "memory": True, "transcripts": False,
    "retention_days": 30, "grok": False, "preset": "erudite", "model": DEFAULT_MODEL, "daily_limit": None,
    "prompt": content_policy.DEFAULTS.copy(),
}


@dataclass(frozen=True)
class Config:
    database: Path
    admin_password: str
    session_key: str
    data_key: bytes
    webhook_token: str
    skill_id: str
    domain: str = ""
    xai_key: str = ""
    xai_calls_per_day: int = 20

    @classmethod
    def from_env(cls):
        def secret(name, chars=32):
            value = os.environ.get(name, "")
            if not re.fullmatch(r"[a-f0-9]{" + str(chars) + r",128}", value):
                raise ValueError(f"Задайте {name} через python configure.py")
            return value

        domain = os.environ.get("PUBLIC_HOST", "").strip().lower()
        if domain and not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]{2,63}", domain):
            raise ValueError("PUBLIC_HOST должен быть доменом без схемы и пути")
        skill_id = str(UUID(os.environ["ALICE_SKILL_ID"]))
        quota = int(os.environ.get("XAI_CALLS_PER_DAY", "20"))
        if not 0 <= quota <= 100:
            raise ValueError("XAI_CALLS_PER_DAY должен быть от 0 до 100")
        return cls(Path(os.environ.get("ALICE_DB", "data/alice.sqlite3")), secret("ADMIN_PASSWORD"),
                   secret("SESSION_KEY", 64), bytes.fromhex(secret("DATA_KEY", 64)), secret("WEBHOOK_TOKEN", 48),
                   skill_id, domain, os.environ.get("XAI_API_KEY", "").strip(), quota)


def panel_settings(form, has_grok):
    values = {}
    for field, limit in {"name": 64, "greeting": 360, "traits": 500, "system_text": 3000}.items():
        value = form.get(field, "").strip()
        if len(value) > limit or (field == "name" and not value):
            raise ValueError(f"Проверьте длину поля «{field}» (до {limit} символов)")
        values[field] = value
    tone = form.get("tone", DEFAULTS["tone"])
    length = form.get("length", DEFAULTS["length"])
    if tone not in TONES or length not in LENGTHS:
        raise ValueError("Выберите стиль и длину ответа")
    values.update(tone=tone, length=length)
    for field, low, high in (("temperament", 1, 5), ("retention_days", 1, 90)):
        try:
            number = int(form.get(field, 3 if field == "temperament" else ""))
        except ValueError:
            raise ValueError("Укажите темперамент от 1 до 5 и срок хранения от 1 до 90 дней") from None
        if not low <= number <= high:
            raise ValueError("Темперамент должен быть от 1 до 5, срок хранения от 1 до 90 дней")
        values[field] = number
    values.update(memory="memory" in form, transcripts="transcripts" in form,
                  grok=has_grok and "grok" in form)
    preset = form.get("preset", "erudite")
    if preset not in PRESETS:
        raise ValueError("Выберите характер помощника.")
    model = form.get("model", DEFAULT_MODEL).strip()
    if not re.fullmatch(r"grok-[a-zA-Z0-9._-]{1,63}", model):
        raise ValueError("Укажите идентификатор текстовой модели Grok.")
    try:
        limit = int(form["daily_limit"]) if "daily_limit" in form else None
    except ValueError:
        raise ValueError("Укажите суточный лимит от 0 до 100.") from None
    if limit is not None and not 0 <= limit <= 100:
        raise ValueError("Суточный лимит должен быть от 0 до 100.")
    prompt = {"country": form.get("country", "RU")}
    for field, options in content_policy.CHOICES.items():
        control = field + "_slider"
        if control not in form:
            continue
        indices = tuple(options)
        try:
            index = int(form[control])
            if not 0 <= index < len(indices):
                raise ValueError
        except ValueError:
            raise ValueError("Некорректное положение ползунка.") from None
        prompt[field] = indices[index]
    if prompt.get("tone") in TONES:
        values["tone"] = prompt["tone"]
    values["temperament"] = {"calm": 2, "balanced": 3, "lively": 5}.get(prompt.get("temperament"), values["temperament"])
    if prompt.get("sentences") in LENGTHS:
        values["length"] = prompt["sentences"]
    values.update(preset=preset, model=model, daily_limit=limit, prompt=content_policy.validate(prompt))
    return values
