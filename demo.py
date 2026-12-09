"""Run a fictional dialogue and diagnostics demo without credentials or network access."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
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
            print(text or "(запуск)", "→", result.json["response"]["text"])
            assert result.status_code == 200 and result.json["response"]["text"]
            return result.json["response"]["text"]

        try:
            print("Вымышленный диалог. Вызов Grok имитируется, сетевых запросов нет.\n")
            talk(0, "")
            assert "сохранён" in talk(1, "Запомни: я люблю астрономию.")
            assert "астрономию" in talk(2, "Что ты помнишь?")
            storage.save_settings({"grok": True, "transcripts": True, "capture_payloads": True})
            with patch("skill.grok_request", return_value=GrokReply(
                    "Луна отражает солнечный свет.", http_status=200, input_tokens=301,
                    output_tokens=7, total_tokens=308)):
                assert talk(3, "Почему видна Луна?") == "Луна отражает солнечный свет."
            row = storage.recent_calls(30)[0]
            print(json.dumps({key: row[key] for key in ("model", "status", "input_tokens", "output_tokens", "total_tokens")},
                             ensure_ascii=False))
            profile = storage.profiles(30)[0]["profile"]
            assert storage.export_profile(profile, 30)["model_calls"][0]["prompt"]
            talk(4, "Забудь меня.")
            assert not storage.profiles(30)
            talk(5, "Пока!")
        finally:
            runtime["skill"].pool.shutdown()


if __name__ == "__main__":
    main()
