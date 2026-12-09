"""Validate settings from the owner panel and deployment environment."""

from dataclasses import dataclass
import os
from pathlib import Path
import re
from uuid import UUID

import content_policy

TONES = {"warm": "Warm", "neutral": "Neutral", "direct": "Direct"}
LENGTHS = {"short": "Brief", "normal": "Detailed"}
PRESETS = {"erudite": "Explainer", "companion": "Companion"}
PROJECT_URL = "https://github.com/limonocode/alice-grok-selfhost"
DEFAULT_MODEL = "grok-4.20-0309-non-reasoning"
DEFAULTS = {
    "name": "Atlas", "greeting": "", "tone": "warm", "temperament": 3,
    "length": "short", "traits": "", "system_text": "", "memory": True, "transcripts": False,
    "retention_days": 30, "grok": False, "capture_payloads": False,
    "preset": "erudite", "model": DEFAULT_MODEL, "daily_limit": None,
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
    repository_url: str = PROJECT_URL

    @classmethod
    def from_env(cls):
        def secret(name, chars=32):
            value = os.environ.get(name, "")
            if not re.fullmatch(r"[a-f0-9]{" + str(chars) + r",128}", value):
                raise ValueError(f"Set {name} with python configure.py")
            return value

        domain = os.environ.get("PUBLIC_HOST", "").strip().lower()
        if domain and not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]{2,63}", domain):
            raise ValueError("PUBLIC_HOST must be a hostname without a scheme or path")
        skill_id = str(UUID(os.environ["ALICE_SKILL_ID"]))
        quota = int(os.environ.get("XAI_CALLS_PER_DAY", "20"))
        if not 0 <= quota <= 100:
            raise ValueError("XAI_CALLS_PER_DAY must be between 0 and 100")
        repository_url = os.environ.get("PUBLIC_REPO_URL", PROJECT_URL).strip()
        if repository_url and not re.fullmatch(r"https://github\.com/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", repository_url):
            raise ValueError("PUBLIC_REPO_URL must point to a GitHub repository")
        return cls(Path(os.environ.get("ALICE_DB", "data/alice.sqlite3")), secret("ADMIN_PASSWORD"),
                   secret("SESSION_KEY", 64), bytes.fromhex(secret("DATA_KEY", 64)), secret("WEBHOOK_TOKEN", 48),
                   skill_id, domain, os.environ.get("XAI_API_KEY", "").strip(), quota, repository_url)


def skill_settings(form):
    values = {}
    for field, limit in {"name": 64, "greeting": 360, "traits": 500, "system_text": 3000}.items():
        value = form.get(field, "").strip()
        if len(value) > limit or (field == "name" and not value):
            raise ValueError(f"Check the {field} field (maximum {limit} characters)")
        values[field] = value
    tone = form.get("tone", DEFAULTS["tone"])
    length = form.get("length", DEFAULTS["length"])
    if tone not in TONES or length not in LENGTHS:
        raise ValueError("Choose a valid tone and reply length")
    values.update(tone=tone, length=length)
    values["temperament"] = number_field(form, "temperament", 1, 5, 3, "Temperament")
    preset = form.get("preset", "erudite")
    if preset not in PRESETS:
        raise ValueError("Select a character preset.")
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
            raise ValueError("Choose a valid slider position.") from None
        prompt[field] = indices[index]
    if prompt.get("tone") in TONES:
        values["tone"] = prompt["tone"]
    values["temperament"] = {"calm": 2, "balanced": 3, "lively": 5}.get(prompt.get("temperament"), values["temperament"])
    if prompt.get("sentences") in LENGTHS:
        values["length"] = prompt["sentences"]
    values.update(preset=preset, prompt=content_policy.validate(prompt))
    return values


def number_field(form, key, low, high, default, label):
    try:
        value = int(form.get(key, default))
        if low <= value <= high:
            return value
    except (ValueError, TypeError):
        pass
    raise ValueError(f"{label} must be a number from {low} to {high}.")


def system_settings(form, has_grok, default_limit):
    model = form.get("model", DEFAULT_MODEL).strip()
    if not re.fullmatch(r"grok-[a-zA-Z0-9._-]{1,63}", model):
        raise ValueError("Enter a Grok text model ID.")
    transcripts = "transcripts" in form
    return {
        "model": model,
        "daily_limit": number_field(form, "daily_limit", 0, 100, default_limit, "Daily limit"),
        "retention_days": number_field(form, "retention_days", 1, 90, 30, "Retention period"),
        "grok": has_grok and "grok" in form,
        "memory": "memory" in form,
        "transcripts": transcripts,
        "capture_payloads": transcripts and "capture_payloads" in form,
    }
