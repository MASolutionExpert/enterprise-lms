import base64
import os
import secrets
from pathlib import Path

path = Path(".env")
if path.is_symlink() or not path.is_file():
    raise SystemExit("A regular .env file is required")
data = path.read_text()
if not any(
    line.startswith("LMS_ENCRYPTION_KEYS=") and line.partition("=")[2].strip()
    for line in data.splitlines()
):
    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    with path.open("a") as file:
        file.write("\nLMS_ENCRYPTION_KEYS=" + key + "\n")
os.chmod(path, 0o600)
print("Encryption key configuration ensured without exposing the key")
