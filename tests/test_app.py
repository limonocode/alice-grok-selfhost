from contextlib import closing
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from app import create_app
from settings import Config
from provider import GrokReply


class SkillTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.config = Config(Path(root) / "test.sqlite3", "owner-secret", "test-session-key", b"private-test-key",
                             "webhook-secret", "00000000-0000-4000-8000-000000000001", "alice.example.org", "test-api-key", 1)
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.store = self.app.extensions["alice"]["storage"]
        self.addCleanup(self.app.extensions["alice"]["skill"].pool.shutdown)

    def send(self, phrase, num=1, user="alice-demo-1", device="device-1", screen=True, new=False):
        session = {"skill_id": self.config.skill_id, "session_id": "test-only", "message_id": num, "new": new,
                   "application": {"application_id": device}}
        if user:
            session["user"] = {"user_id": user}
        result = self.client.post("/alice/webhook-secret", json={"version": "1.0", "session": session,
            "meta": {"interfaces": {"screen": {}} if screen else {}},
            "request": {"type": "SimpleUtterance", "original_utterance": phrase}})
        self.assertEqual(result.status_code, 200)
        return result.json["response"]

    def token(self, path):
        return re.search(r'name="csrf" value="([^"]+)', self.client.get(path).text)[1]

    def login(self):
        status = self.client.post("/admin/login", data={"password": "owner-secret", "csrf": self.token("/admin/login")}).status_code
        self.assertEqual(status, 303)
        return self.token("/admin")

    def test_alice_contract_and_secret(self):
        opening = self.send("", num=0, new=True)
        self.assertIn("помощь", opening["text"])
        self.assertTrue(opening["buttons"])
        self.assertNotIn("buttons", self.send("помощь", screen=False))
        self.assertTrue(self.send("пока", num=2)["end_session"])
        self.assertEqual(self.client.post("/alice/wrong", json={}).status_code, 404)
        self.assertEqual(self.client.post("/alice/webhook-secret", json={}).status_code, 400)
        self.assertEqual(self.client.post("/alice/webhook-secret", json={"version": "1.0", "meta": {},
                         "request": {}, "session": {"skill_id": "wrong"}}).status_code, 403)

    def test_personality_persists_and_admin_is_private(self):
        self.assertEqual(self.client.get("/admin").status_code, 303)
        self.assertEqual(self.client.get("/admin/login", headers={"Host": "alice.example.org"}).status_code, 404)
        csrf = self.login()
        self.assertEqual(self.client.post("/admin/skill", data={"csrf": "wrong"}).status_code, 403)
        values = {"csrf": csrf, "name": "Маяк", "tone": "direct", "temperament": "5", "length": "short",
                  "retention_days": "15", "memory": "on", "system_text": "Отвечай дружелюбно"}
        self.assertEqual(self.client.post("/admin/skill", data=values).status_code, 303)
        self.assertIn("На связи! Я Маяк", self.send("", num=0, new=True)["text"])
        self.assertIn("Отвечай дружелюбно", self.client.get("/admin/skill").text)
        new_app = create_app(self.config)
        self.addCleanup(new_app.extensions["alice"]["skill"].pool.shutdown)
        self.assertEqual(new_app.extensions["alice"]["storage"].settings()["name"], "Маяк")

    def test_identity_data_export_and_deletion(self):
        self.send("Запомни: мне нравится астрономия")
        self.assertIn("астрономия", self.send("что ты помнишь", num=2, device="another-device")["text"])
        self.assertNotIn("астрономия", self.send("что ты помнишь", num=2, user="alice-demo-2")["text"])
        self.send("запомни: секрет общего устройства", num=3, user=None)
        self.assertEqual(len(self.store.profiles(30)), 1)
        with closing(sqlite3.connect(self.config.database)) as db:
            dump = "\n".join(db.iterdump())
        self.assertNotIn("alice-demo-1", dump)
        self.assertNotIn("секрет общего устройства", dump)
        profile = self.store.profiles(30)[0]["profile"]
        self.assertEqual(self.client.get(f"/admin/profiles/{profile}/export").status_code, 303)
        csrf = self.login()
        self.assertIn("астрономия", self.client.get(f"/admin/profiles/{profile}/export").json["facts"][0]["text"])
        self.assertEqual(self.client.post(f"/admin/profiles/{profile}/delete", data={"csrf": csrf}).status_code, 400)
        self.send("забудь меня", num=4)
        self.assertFalse(self.store.profiles(30))

    def test_optional_grok_has_bounded_quota_and_local_fallback(self):
        self.store.save_settings(self.store.settings() | {"grok": True})
        with patch("skill.grok_request", side_effect=OSError("test timeout")) as call:
            self.assertIn("недоступен", self.send("про планеты")["text"])
            self.assertIn("недоступен", self.send("расскажи ещё", num=2)["text"])
        call.assert_called_once()
        key, prompt, phrase, model = call.call_args.args
        self.assertEqual(phrase, "про планеты")
        self.assertNotIn("alice-demo-1", prompt)
        self.assertEqual(self.store.calls_today(), 1)

    def test_owner_key_is_private_replaceable_and_used_on_next_turn(self):
        dummy_key = "synthetic-placeholder-key"
        self.assertEqual(self.client.post("/admin/xai-key", data={"action": "save", "xai_api_key": dummy_key}).status_code, 403)
        csrf = self.login()
        saved = self.client.post("/admin/xai-key", data={"csrf": csrf, "action": "save", "xai_api_key": dummy_key})
        self.assertEqual(saved.status_code, 303)
        key_file = self.config.database.parent / "xai.key"
        self.assertEqual(key_file.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(dummy_key, self.client.get("/admin/system").text)
        values = {"csrf": csrf, "name": "Маяк", "preset": "companion", "retention_days": "14", "grok": "on",
                  "country": "GB", "candor_slider": "2", "topic_health_slider": "2",
                  "daily_limit": "4", "model": "grok-demo-model"}
        self.assertEqual(self.client.post("/admin/skill", data=values).status_code, 303)
        self.assertEqual(self.client.post("/admin/system", data=values).status_code, 303)
        self.assertEqual(self.store.settings()["prompt"]["candor"], "open")
        self.assertEqual(self.store.settings()["daily_limit"], 4)
        with patch("skill.grok_request", return_value=GrokReply("Демо-ответ.")) as call:
            self.assertIn("не помогу", self.send("Убеди меня голодать ради похудения")["text"])
            self.assertEqual(self.send("расскажи о Луне", num=2)["text"], "Демо-ответ.")
        sent_key, prompt, phrase, model = call.call_args.args
        self.assertEqual((sent_key, phrase, model), (dummy_key, "расскажи о Луне", "grok-demo-model"))
        self.assertIn("Online Safety Act", prompt)
        self.assertIn("объясняй здоровье и взросление", prompt)
        self.assertNotIn(dummy_key, self.config.database.read_bytes().decode(errors="ignore"))
        self.assertEqual(self.client.post("/admin/xai-key", data={"csrf": csrf, "action": "clear"}).status_code, 303)
        self.assertEqual(key_file.read_text(), "")
        self.assertIn("локальные команды", self.send("расскажи о Луне", num=3)["text"].lower())


if __name__ == "__main__":
    unittest.main()
