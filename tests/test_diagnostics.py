import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import create_app
from provider import GrokReply, parse_response
from settings import Config


class ProviderTest(unittest.TestCase):
    def test_bad_optional_usage_does_not_discard_answer(self):
        for usage in (None, "unexpected", {"total_tokens": 15, "input_tokens_details": [1]}):
            reply = parse_response(json.dumps({"id": "resp_test", "status": "completed", "usage": usage,
                 "output": [{"type": "message", "content": [{"type": "output_text", "text": "Test reply"}]}]}))
            self.assertEqual(reply.text, "Test reply")
            self.assertEqual(reply.total_tokens, 15 if isinstance(usage, dict) else None)
            self.assertIsNone(reply.cached_tokens)

    def test_incomplete_response_preserves_reported_tokens(self):
        reply = parse_response('{"status":"incomplete","id":"resp_fake","usage":{"total_tokens":21}}')
        self.assertEqual((reply.status, reply.total_tokens, reply.response_id), ("incomplete", 21, "resp_fake"))


class JournalTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = Config(root / "test.sqlite3", "owner-secret", "test-session", b"test-data", "test-webhook",
                             "00000000-0000-4000-8000-000000000001", "alice.example.org", "synthetic-api-key", 10)
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.store = self.app.extensions["alice"]["storage"]
        self.addCleanup(self.app.extensions["alice"]["skill"].pool.shutdown)

    def request(self, number, user=True):
        session = {"skill_id": self.config.skill_id, "session_id": "fiction", "message_id": number, "new": False}
        if user:
            session["user"] = {"user_id": "imaginary-account"}
        return self.client.post("/alice/test-webhook", json={"version": "1.0", "meta": {}, "session": session,
            "request": {"type": "SimpleUtterance", "original_utterance": "What is the Moon?"}})

    def test_ledger_privacy_controls_and_delete(self):
        self.store.save_settings({"grok": True})
        with patch("skill.grok_request", return_value=GrokReply("Earth’s natural satellite.", total_tokens=11, http_status=200)):
            self.assertEqual(self.request(1).status_code, 200)
            basic = self.store.recent_calls(30)[0]
            self.assertEqual(basic["total_tokens"], 11)
            self.assertIsNone(self.store.get_call(basic["turn"], 30)["prompt"])
            self.assertEqual(self.store.profiles(30)[0]["calls"], 1)
            self.store.save_settings({"transcripts": True, "capture_payloads": True})
            self.assertEqual(self.request(2).status_code, 200)
            self.assertEqual(self.request(3, user=False).status_code, 200)
        tracked = self.store.profiles(30)[0]["profile"]
        export = self.store.export_profile(tracked, 30)
        self.assertEqual(len(export["model_calls"]), 2)
        captured = export["model_calls"][1]
        self.assertIn("SAFETY", captured["prompt"])
        self.assertEqual(captured["output"], "Earth’s natural satellite.")
        anonymous = next(call for call in self.store.recent_calls(30) if not call["profile"])
        self.assertIsNone(self.store.get_call(anonymous["turn"], 30)["utterance"])
        self.store.save_settings({"capture_payloads": False})
        self.assertIsNone(self.store.get_call(captured["turn"], 30)["output"])
        self.store.delete_profile(tracked)
        self.assertEqual(len(self.store.recent_calls(30)), 1)
        self.assertEqual(self.store.calls_today(), 3)
        self.assertIsNone(self.store.get_call(basic["turn"], 30))
        self.assertFalse(self.store.recent_messages(30))

    def test_landing_and_private_pages(self):
        page = self.client.get("/", headers={"Host": self.config.domain})
        self.assertEqual(page.status_code, 200)
        self.assertIn('<html lang="en">', page.text)
        self.assertNotRegex(page.text, r"[\u0400-\u04ff]")
        self.assertIn('id="setup"', page.text)
        for route in ("/admin", "/admin/skill", "/admin/history", "/admin/system", "/admin/calls/" + "0" * 64):
            self.assertEqual(self.client.get(route).status_code, 303)
            self.assertEqual(self.client.get(route, headers={"Host": self.config.domain}).status_code, 404)
        with self.client.session_transaction() as session:
            session["owner"] = True
        for route in ("/admin", "/admin/skill", "/admin/history", "/admin/history?view=calls", "/admin/system"):
            result = self.client.get(route)
            self.assertEqual(result.status_code, 200)
            self.assertIn('<html lang="en">', result.text)
            self.assertNotRegex(result.text, r"[\u0400-\u04ff]")
