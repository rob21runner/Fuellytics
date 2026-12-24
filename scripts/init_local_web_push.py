"""Enable Web Push for the local development origin without exposing its key."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key
from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parents[1]


def main():
    env_file = ROOT / ".env"
    values = dotenv_values(env_file)
    if urlsplit(values.get("PUBLIC_BASE_URL") or "http://127.0.0.1:8010").hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("Local setup requires a loopback PUBLIC_BASE_URL.")
    if values.get("WEB_PUSH_KEY_FILE") and values["WEB_PUSH_KEY_FILE"] != ".private/web-push-vapid.pem":
        raise SystemExit("An operator-managed Web Push key is already configured.")
    key_path = ROOT / ".private" / "web-push-vapid.pem"
    if not key_path.exists():
        key_path.parent.mkdir(exist_ok=True)
        key = generate_private_key(SECP256R1()).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        descriptor = os.open(key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(key)
    for name, value in {
        "WEB_PUSH_KEY_FILE": ".private/web-push-vapid.pem",
        "WEB_PUSH_SUBJECT": values.get("WEB_PUSH_SUBJECT") or "https://fuellytics.robcorp.net/about",
        "WEB_PUSH_ENABLED": "true",
    }.items():
        if values.get(name) != value:
            set_key(env_file, name, value)
    print("Web Push configured for the local Fuellytics origin.")


if __name__ == "__main__":
    main()
