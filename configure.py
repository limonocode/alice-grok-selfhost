"""Generate instance secrets and configure the public domain and skill ID."""
import argparse
import os
from pathlib import Path
import re
import secrets
from uuid import UUID, uuid4

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--domain", default="")
parser.add_argument("--skill-id", type=UUID)
args = parser.parse_args()
domain = args.domain.strip().lower()
if domain and (args.skill_id is None or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9]{2,63}", domain)):
    parser.error("Provide a hostname and the skill UUID from Yandex Dialogs")
path = Path(__file__).resolve().with_name(".env")
values = {
    "PUBLIC_HOST": domain, "ALICE_SKILL_ID": str(args.skill_id or uuid4()),
    "ADMIN_PASSWORD": secrets.token_hex(24), "SESSION_KEY": secrets.token_hex(32),
    "DATA_KEY": secrets.token_hex(32), "WEBHOOK_TOKEN": secrets.token_hex(24),
    "XAI_API_KEY": "", "XAI_CALLS_PER_DAY": "20",
}
try:
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as file:
        file.writelines(f"{key}={value}\n" for key, value in values.items())
except FileExistsError:
    parser.exit(1, ".env already exists. Edit it in place to keep access to existing profiles.\n")
print("Created private .env. Open it locally to read the owner password and copy the webhook URL from the panel.")
