"""Run a fictional dialogue and diagnostics demo without credentials or network access."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from app import create_app
from provider import GrokReply
from settings import Config


def main():
    with TemporaryDirectory() as work:
        config = Config(Path(work, "demo.sqlite3"), "demo-owner", "demo-session", b"demo-data",
                        "demo-webhook", "00000000-0000-4000-8000-000000000001", xai_key="mock-provider")
        app = create_app(config)
        client = app.test_client()
        runtime = app.extensions["alice"]
        storage = runtime["storage"]

        def talk(number, text):
            protocol = {"version": "1.0", "meta": {"interfaces": {}}, "session": {
                "skill_id": config.skill_id, "session_id": "fiction", "message_id": number,
                "new": number == 0, "user": {"user_id": "synthetic-demo-profile"}},
                "request": {"type": "SimpleUtterance", "original_utterance": text}}
            result = client.post("/alice/demo-webhook", json=protocol)
            assert result.status_code == 200
            answer = result.get_json()["response"]["text"]
            assert answer
            print(f"{text or '(start)'} → {answer}")
            return answer

        try:
            print("Fictional dialogue. All provider responses and token counts are simulated.\n")
            talk(0, "")
            assert "saved that fact" in talk(1, "Remember that I like astronomy.")
            assert "astronomy" in talk(2, "What do you remember?")
            storage.save_settings({"grok": True, "transcripts": True, "capture_payloads": True})
            with patch("skill.grok_request", return_value=GrokReply(
                    "The Moon reflects sunlight.", http_status=200, input_tokens=301,
                    output_tokens=7, total_tokens=308)):
                assert talk(3, "Why can we see the Moon?") == "The Moon reflects sunlight."
            row = storage.recent_calls(30)[0]
            print(json.dumps({key: row[key] for key in ("model", "status", "input_tokens", "output_tokens", "total_tokens")}))
            profile = storage.profiles(30)[0]["profile"]
            assert storage.export_profile(profile, 30)["model_calls"][0]["prompt"]

            # Shorten the application wait for this fixture. Release the provider only after the listener gets the fallback.
            release = Event()

            def delayed(*args):
                if not release.wait(5):
                    raise RuntimeError("The demo did not release its simulated provider")
                return GrokReply("Example late answer.", http_status=200)

            with patch("skill.grok_request", side_effect=delayed), patch("skill.VOICE_WAIT_SECONDS", 0.02):
                try:
                    assert "local commands" in talk(4, "Explain a lunar eclipse.")
                finally:
                    release.set()
                runtime["skill"].pool.shutdown()
            late = next(row for row in storage.recent_calls(30) if row["voice_timeout"])
            assert late["status"] == "completed"
            print("Call journal: voice_timeout=true, provider status=completed (simulated).")
            talk(5, "Forget me.")
            assert not storage.profiles(30)
            talk(6, "Goodbye!")
        finally:
            runtime["skill"].pool.shutdown()


if __name__ == "__main__":
    main()
