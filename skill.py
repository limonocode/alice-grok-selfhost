"""Alice webhook protocol and an optional bounded Grok request."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from hashlib import sha256
import hmac
import json
import re
from threading import BoundedSemaphore
from urllib import request

import content_policy
from settings import DEFAULT_MODEL, TONES


HELP = "Скажи «запомни» и короткий факт, «что ты помнишь» или «забудь меня». Чтобы выйти, скажи «пока»."
TEMPERAMENTS = ("сдержанный", "спокойный", "уравновешенный", "живой", "энергичный")
CHARACTERS = {
    "erudite": "Объясняй просто, опирайся на факты, отделяй предположения от проверенного.",
    "companion": "Говори о себе в женском роде. Выслушивай, поддерживай, шути доброжелательно.",
}


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def system_prompt(settings):
    length = "Одно или два предложения." if settings["length"] == "short" else "До четырёх коротких предложений."
    role = "\n".join(filter(None, (
        f"Имя помощника: {settings['name']}. Тон: {TONES[settings['tone']]}. "
        f"Темперамент: {TEMPERAMENTS[settings['temperament'] - 1]}. {length} "
        "Пиши разговорным русским языком для озвучивания, без разметки и эмодзи.",
        CHARACTERS[settings["preset"]], "Не обещай действий, которых навык не выполняет.",
        settings["traits"], settings["system_text"])))
    return content_policy.render(settings["prompt"] | {"system_text": role}) + "\n\n" + content_policy.SPEECH


def greeting(settings):
    if settings["greeting"]:
        return settings["greeting"]
    prefix = {"warm": "Привет", "neutral": "Здравствуйте", "direct": "На связи"}[settings["tone"]]
    punctuation = "!" if settings["temperament"] >= 4 else "."
    return f"{prefix}{punctuation} Я {settings['name']}. Скажи «помощь», чтобы узнать команды."


def response(text, screen=False, end=False):
    data = {"text": text[:1024], "end_session": end}
    if screen and not end:
        data["buttons"] = [{"title": "Помощь", "hide": True}]
    return {"version": "1.0", "response": data}


def normalize(text):
    return " ".join(text.casefold().replace("ё", "е").strip(" .!?…").split())


def grok_request(key, prompt, phrase, model=DEFAULT_MODEL):
    payload = {"model": model, "instructions": prompt, "input": phrase, "store": False,
               "tools": [], "max_output_tokens": 240}
    req = request.Request("https://api.x.ai/v1/responses", data=json.dumps(payload).encode(),
                          headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with request.build_opener(NoRedirect()).open(req, timeout=2.1) as result:
        raw = result.read(131073)
    if len(raw) > 131072:
        raise ValueError("response too large")
    data = json.loads(raw)
    if data.get("status") != "completed":
        return ""
    return " ".join(part["text"] for item in data.get("output", []) if item.get("type") == "message"
                    for part in item.get("content", []) if part.get("type") == "output_text").strip()


class Skill:
    def __init__(self, config, storage, xai_key):
        self.config = config
        self.storage = storage
        self.xai_key = xai_key
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="grok")
        self.slots = BoundedSemaphore(2)

    def digest(self, scope, value):
        return hmac.new(self.config.data_key, (scope + ":" + value).encode(), sha256).hexdigest()

    def handle(self, payload, settings):
        if not isinstance(payload, dict) or payload.get("version") != "1.0":
            raise ValueError("version")
        session, command, meta = (payload.get(k) for k in ("session", "request", "meta"))
        if not all(isinstance(item, dict) for item in (session, command, meta)):
            raise ValueError("format")
        if session.get("skill_id") != self.config.skill_id:
            raise PermissionError("skill_id")
        sid, number, new = (session.get(k) for k in ("session_id", "message_id", "new"))
        if not isinstance(sid, str) or not 1 <= len(sid) <= 64 or type(number) is not int or number < 0 or type(new) is not bool:
            raise ValueError("session")
        interfaces = meta.get("interfaces")
        screen = isinstance(interfaces, dict) and "screen" in interfaces
        if command.get("type") != "SimpleUtterance":
            return response(HELP, screen)
        phrase = command.get("original_utterance", command.get("command", ""))
        if not isinstance(phrase, str) or len(phrase) > 1024:
            raise ValueError("utterance")
        user = session.get("user")
        uid = user.get("user_id") if isinstance(user, dict) else None
        profile = self.digest("profile", uid) if isinstance(uid, str) and 1 <= len(uid) <= 128 else None
        turn = self.digest("turn", json.dumps([profile, sid, number]))
        command = normalize(phrase)
        if new:
            return response(greeting(settings), screen)
        if command in {"забудь меня", "удали мои данные"}:
            if profile:
                self.storage.delete_profile(profile)
            return response("Сохранённые данные профиля удалены." if profile else "У этой сессии нет сохранённого профиля.", screen)
        if settings["transcripts"] and profile:
            saved = self.storage.replay(profile, turn, settings["retention_days"])
            if saved:
                return saved
        text, end = self.answer(command, phrase, profile, turn, settings)
        result = response(text, screen, end)
        if settings["transcripts"] and profile:
            self.storage.log(profile, turn, phrase, json.dumps(result, ensure_ascii=False))
        return result

    def answer(self, command, phrase, profile, turn, settings):
        if content_policy.blocks_request(phrase, settings["prompt"]):
            return content_policy.CONTENT_REFUSAL, False
        if command in {"пока", "выход", "закрой навык", "до свидания"}:
            return "До встречи!", True
        if command in {"помощь", "меню", "что ты умеешь"} or not command:
            return (HELP if settings["length"] == "short" else "Я умею работать с явными фактами о тебе. " + HELP), False
        if command in {"кто ты", "как тебя зовут"}:
            return f"Я {settings['name']}.", False
        if command in {"что ты помнишь", "что ты обо мне помнишь", "что ты знаешь обо мне"}:
            facts = self.storage.facts(profile, settings["retention_days"]) if profile and settings["memory"] else []
            return ("Я помню: " + ", ".join(facts) if facts else "В моей памяти пока нет сохранённых фактов."), False
        match = re.match(r"^\s*запомни[\s,:]+(.+)", phrase, flags=re.IGNORECASE | re.DOTALL)
        if match:
            if not settings["memory"] or not profile:
                return "Память сейчас недоступна для этой сессии.", False
            fact = " ".join(match[1].split())
            if 1 <= len(fact) <= 160:
                self.storage.remember(profile, fact)
                return "Этот факт сохранён.", False
            return "Скажи один короткий факт, чтобы я его сохранил.", False
        key = self.xai_key.get() if settings["grok"] else ""
        if key:
            output = self.ask(phrase, turn, settings, key)
            return (output or "Сейчас свободный ответ недоступен. Скажи «помощь», чтобы открыть команды."), False
        return "Доступны локальные команды. Скажи «помощь», чтобы их посмотреть.", False

    def ask(self, phrase, turn, settings, key):
        if not self.slots.acquire(blocking=False):
            return ""
        try:
            limit = settings["daily_limit"]
            if limit is None:
                limit = self.config.xai_calls_per_day
            if not self.storage.reserve_call(turn, limit):
                self.slots.release()
                return ""
            future = self.pool.submit(grok_request, key, system_prompt(settings), phrase, settings["model"])
        except BaseException:
            self.slots.release()
            raise
        future.add_done_callback(lambda _: self.slots.release())
        try:
            return future.result(timeout=2.25)
        except (FutureTimeout, OSError, ValueError, KeyError, TypeError):
            return ""
