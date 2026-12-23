"""Generate local credentials once, without replacing an existing .env file."""

import os
import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
destination = root / ".env"
content = (root / ".env.example").read_text()
content = content.replace("CHANGE_ME", secrets.token_urlsafe(24))
content = content.replace(
    "REPLACE_WITH_A_RANDOM_SECRET_OF_AT_LEAST_32_CHARACTERS", secrets.token_urlsafe(48)
)
try:
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    print("Using existing .env (unchanged).")
else:
    with os.fdopen(descriptor, "w") as stream:
        stream.write(content)
    print("Created .env with random local credentials (permissions 0600).")
