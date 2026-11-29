"""Configure Gmail SMTP credentials without echoing the app password."""

from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".env"


def read_settings():
    values = {}
    if ENV.exists():
        for line in ENV.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


settings = read_settings()
email = input(
    f"Gmail sender [{settings.get('SHOPSENSE_GMAIL_USER', '')}]: "
).strip() or settings.get("SHOPSENSE_GMAIL_USER", "")
if "@" not in email or len(email) > 254:
    raise SystemExit("Enter a valid Gmail address.")
password = getpass("New Gmail app password (input hidden): ").replace(" ", "")
if len(password) < 16:
    raise SystemExit("App password looks incomplete. Nothing was saved.")
settings["SHOPSENSE_GMAIL_USER"] = email
settings["SHOPSENSE_GMAIL_APP_PASSWORD"] = password
ENV.write_text(
    "# Private Gmail SMTP settings. Keep this file out of Git.\n"
    + "".join(
        f"{k}={settings[k]}\n"
        for k in ("SHOPSENSE_GMAIL_USER", "SHOPSENSE_GMAIL_APP_PASSWORD")
    )
)
try:
    ENV.chmod(0o600)
except OSError:
    pass
print("Gmail settings saved privately. Restart ShopSense to apply them.")
