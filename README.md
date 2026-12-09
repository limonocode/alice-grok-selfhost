# Alice Grok Selfhost

A voice skill for Yandex Alice that you can run on your own server. It handles commands such as “remember” locally and can send open-ended questions to the Grok API. Its owner dashboard shows what the listener heard, whether the model answered before the voice deadline, and how many tokens xAI reported.

[Read the offline dialogue](examples/offline-dialogue.txt) · [Seven live integration calls](examples/live-lab-calls.csv) · [How Grok was used](BUILDERS.md) · [Continuous integration](https://github.com/limonocode/alice-grok-selfhost/actions/workflows/test.yml)

![The English owner dashboard showing the character controls and compiled system instructions for a fictional assistant](examples/owner-dashboard.png)

## Try a conversation

From a checkout, use Python 3.11 or later. CI runs Python 3.12. The demo creates a temporary database and supplies its own fictional model responses.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python demo.py
```

The listener saves an astronomy fact, recalls it, asks the model a question and deletes the profile. A second question deliberately exceeds the demo's shortened wait. The listener gets a local fallback. The journal separately records that the simulated provider eventually completed. CI checks the transcript against the example linked above.

The demo exercises the webhook in English. Use the Yandex tester and a target speaker to check speech recognition and pronunciation for the device's locale.

## Run the dashboard

```sh
python3 configure.py
docker compose up -d --build
```

Open the landing page at `http://127.0.0.1:8080/` or the owner dashboard at `http://127.0.0.1:8080/admin`. The setup script generates the owner password and instance secrets in a local `.env` file with mode `0600`. Use the value of `ADMIN_PASSWORD` to sign in. The script preserves existing configuration on a repeat run.

| Dashboard page | What you can do |
|---|---|
| Skill settings | Name the assistant, write a greeting, select a character and family content preset, adjust ten speaking-style controls and read the compiled system instructions. |
| Message history | Inspect saved turns and model-call diagnostics, see which calls missed the voice deadline, export a profile as JSON or delete its records. |
| System settings | Set the model and daily request limit, manage the xAI key and choose retention and recording settings. |

In **System settings**, save your own xAI key, select a text model your account can access and enable Grok replies. The server sends the current utterance and compiled instructions to the Responses API with `store: false`. Prior turns, saved facts and profile identifiers stay local. The owner-saved key takes precedence over `XAI_API_KEY` from the environment, including when you disconnect it. [xAI Responses API](https://docs.grok.com/developers/rest-api-reference/inference/responses) · [Grok models](https://docs.grok.com/developers/models)

The application waits up to **2.25 seconds** for the provider future. Errors, timeouts, an exhausted daily quota or both provider slots being busy all produce a local reply. The dashboard records attempts admitted to the provider, any HTTP status or usage returned, and whether waiting for the voice reply timed out. The daily attempt limit resets at midnight UTC+3. Configure an account spending limit separately in the provider console.

## Connect a smart speaker

1. Create a draft skill in Yandex Dialogs and copy its skill ID. Point a domain at your server and allow ports 80 and 443 for Caddy.
2. On a fresh installation, replace the example hostname and skill ID below. On an existing installation, edit `PUBLIC_HOST` and `ALICE_SKILL_ID` in its private `.env`, keep its existing secrets, and run the Compose command.

   ```sh
   python3 configure.py --domain alice.example.org --skill-id YOUR_SKILL_UUID
   docker compose --profile public up -d --build
   ```

3. Reach the owner dashboard through a local SSH tunnel. Replace the server login in this example.

   ```sh
   ssh -N -L 8080:127.0.0.1:8080 user@alice.example.org
   ```

4. In **System settings**, copy the webhook URL into the draft skill. Use the Yandex tester to start a session, request help, save a fact with a signed-in test account and end the session. The included proxy serves the public landing page and the configured webhook. The dashboard is available through the loopback port. [Yandex developer console](https://dialogs.yandex.ru/developer/) · [Webhook request format](https://yandex.ru/dev/dialogs/alice/doc/ru/request)

Each instance serves one skill. For multiple instances, use distinct Compose project names and `ADMIN_PORT` values and a shared HTTPS proxy. `PUBLIC_REPO_URL` controls the GitHub link on the landing page.

## Local data

Facts are saved on explicit request for signed-in listeners. SQLite uses an HMAC-derived identifier for each profile. The default retention window is 30 days and the owner can select 1–90 days. Transcript recording is off by default. Full model input and output require both transcript recording and explicit capture, with a retention ceiling of seven days. Turning capture off clears captured text. “Forget me” clears the listener's local profile records.

The `memory` Docker volume holds the database and any owner-saved xAI key. Use SQLite's backup command or stop the service before copying the database. Keep the instance secrets separately, including `DATA_KEY` to retain access to existing profiles. The host owner manages disk encryption and backup retention.

## Verification

```sh
python -m unittest discover -s tests -v
python demo.py
```

The workflow runs the tests, verifies the offline dialogue and builds the Docker image. The family presets implement product settings for a mixed-age audience. Their source references appear in the dashboard. [Test workflow](.github/workflows/test.yml) · [MIT license](LICENSE)
