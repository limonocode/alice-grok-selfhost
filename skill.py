"""Alice webhook protocol and an optional bounded Grok request."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from hashlib import sha256
import hmac
import json
import re
from threading import BoundedSemaphore
from time import monotonic

import content_policy
from provider import GrokReply, grok_request
from settings import TONES


HELP = ('Say "remember" and a short fact, "what do you remember?", or "forget me". '
        'Say "goodbye" to end the session.')
TEMPERAMENTS = ("reserved", "calm", "balanced", "lively", "energetic")
CHARACTERS = {
    "erudite": "Explain things simply. Distinguish facts from assumptions.",
    "companion": "Listen closely, be supportive and use kind humor when appropriate.",
}
VOICE_WAIT_SECONDS = 2.25


def system_prompt(settings):
    length = "Use one or two sentences." if settings["length"] == "short" else "Use up to four short sentences."
    role = "\n".join(filter(None, (
        f"Your name is {settings['name']}. Use a {TONES[settings['tone']].lower()} tone "
        f"and a {TEMPERAMENTS[settings['temperament'] - 1]} temperament. {length} "
        "Use conversational English suitable for speech. Omit markup and emoji.",
        CHARACTERS[settings["preset"]], "Only offer actions the skill supports.",
        settings["traits"], settings["system_text"])))
    return content_policy.render(settings["prompt"] | {"system_text": role}) + "\n\n" + content_policy.SPEECH


def greeting(settings):
    if settings["greeting"]:
        return settings["greeting"]
    prefix = {"warm": "Hi", "neutral": "Hello", "direct": "Ready"}[settings["tone"]]
    punctuation = "!" if settings["temperament"] >= 4 else "."
    return f'{prefix}{punctuation} I am {settings["name"]}. Say "help" to hear the commands.'


def response(text, screen=False, end=False):
    data = {"text": text[:1024], "end_session": end}
    if screen and not end:
        data["buttons"] = [{"title": "Help", "hide": True}]
    return {"version": "1.0", "response": data}


def normalize(text):
    return " ".join(text.casefold().replace("ё", "е").strip(" .!?…").split())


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
        if command in {"forget me", "delete my data", "забудь меня", "удали мои данные"}:
            if profile:
                self.storage.delete_profile(profile)
            return response("Your saved profile data has been deleted." if profile else "This session has no saved profile.", screen)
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
        if command in {"goodbye", "bye", "exit", "close the skill", "пока", "выход", "закрой навык", "до свидания"}:
            return "Goodbye!", True
        if command in {"help", "menu", "what can you do", "помощь", "меню", "что ты умеешь"} or not command:
            return (HELP if settings["length"] == "short" else "I can save facts you ask me to remember. " + HELP), False
        if command in {"who are you", "what is your name", "кто ты", "как тебя зовут"}:
            return f"I am {settings['name']}.", False
        if command in {"what do you remember", "what do you remember about me", "what do you know about me",
                       "что ты помнишь", "что ты обо мне помнишь", "что ты знаешь обо мне"}:
            facts = self.storage.facts(profile, settings["retention_days"]) if profile and settings["memory"] else []
            return ("I remember this about you. " + ", ".join(facts) if facts else "I do not have any saved facts yet."), False
        match = re.match(r"^\s*(?:remember(?:\s+that)?|запомни)[\s,:]+(.+)", phrase, flags=re.IGNORECASE | re.DOTALL)
        if match:
            if not settings["memory"] or not profile:
                return "Memory is unavailable for this session.", False
            fact = " ".join(match[1].split())
            if 1 <= len(fact) <= 160:
                self.storage.remember(profile, fact)
                return "I have saved that fact.", False
            return "Give me one short fact to save.", False
        key = self.xai_key.get() if settings["grok"] else ""
        if key:
            output = self.ask(phrase, turn, settings, key, profile)
            return (output or "I could not get a reply from Grok in this turn. Say “help” for local commands."), False
        return "Local commands are available. Say “help” to hear them.", False

    def complete(self, turn, key, prompt, phrase, model):
        started = monotonic()
        reply = GrokReply(status="internal_error")
        try:
            reply = grok_request(key, prompt, phrase, model)
            return reply.text
        finally:
            self.storage.finish_call(turn, round((monotonic() - started) * 1000), reply)

    def ask(self, phrase, turn, settings, key, profile):
        if not self.slots.acquire(blocking=False):
            return ""
        try:
            limit = settings["daily_limit"]
            if limit is None:
                limit = self.config.xai_calls_per_day
            prompt = system_prompt(settings)
            model = settings["model"]
            if not self.storage.reserve_call(turn, limit, profile, model, prompt, phrase):
                self.slots.release()
                return ""
            future = self.pool.submit(self.complete, turn, key, prompt, phrase, model)
        except BaseException:
            self.slots.release()
            raise
        future.add_done_callback(lambda _: self.slots.release())
        try:
            return future.result(timeout=VOICE_WAIT_SECONDS)
        except FutureTimeout:
            self.storage.voice_timeout(turn)
            return ""
        except (OSError, ValueError, KeyError, TypeError):
            return ""
