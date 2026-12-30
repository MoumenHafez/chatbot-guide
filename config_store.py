"""Read and write the local, git-ignored .env configuration file."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"

SETTING_NAMES = (
    "AI_PROVIDER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "MODEL", "OPENAI_MODEL", "WHATSAPP_ENABLED", "WA_TOKEN", "WA_PHONE_ID",
    "WA_VERIFY_TOKEN", "WA_APP_SECRET", "STAFF_NUMBER", "GRAPH_VERSION",
    "WEB_ALLOWED_ORIGINS", "EMAIL_ENABLED", "EMAIL_IMAP_HOST", "EMAIL_IMAP_PORT",
    "EMAIL_SMTP_HOST", "EMAIL_SMTP_PORT", "EMAIL_SMTP_SECURITY", "EMAIL_USER",
    "EMAIL_PASSWORD", "EMAIL_FROM", "EMAIL_STAFF_EMAIL", "EMAIL_POLL_SECONDS",
)
SECRET_NAMES = {
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "WA_TOKEN", "WA_VERIFY_TOKEN", "WA_APP_SECRET", "EMAIL_PASSWORD",
}
DEFAULTS = {
    "AI_PROVIDER": "anthropic", "MODEL": "claude-haiku-5-5", "OPENAI_MODEL": "gpt-6-luna",
    "WHATSAPP_ENABLED": "0", "EMAIL_ENABLED": "0",
    "EMAIL_IMAP_PORT": "993", "EMAIL_SMTP_PORT": "465", "EMAIL_SMTP_SECURITY": "ssl",
    "EMAIL_POLL_SECONDS": "30",
}


def _decode(value):
    value = value.strip()
    if value.startswith('"'):
        try:
            return str(json.loads(value))
        except (ValueError, TypeError):
            pass
    return value


def read_settings():
    values = dict(DEFAULTS)
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name.strip() in SETTING_NAMES:
                values[name.strip()] = _decode(value)
    return values


def load_local_env(override=False):
    for name, value in read_settings().items():
        if override or name not in os.environ:
            os.environ[name] = value


def save_settings(submitted):
    values = read_settings()
    for name in SETTING_NAMES:
        if name not in submitted or submitted[name] is None:
            continue
        value = str(submitted[name]).strip()
        if name in SECRET_NAMES and not value:
            continue  # Blank secret fields mean “keep the saved value”.
        values[name] = value
    lines = ["# Local bot settings. This file is excluded from Git."]
    for name in SETTING_NAMES:
        if name in values:
            lines.append(f"{name}={json.dumps(values[name], ensure_ascii=False)}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return values


def company_file_path(name):
    if name not in {"info.txt", "instructions.txt"}:
        raise ValueError("Unknown company settings file")
    local = ROOT / name.replace(".txt", ".local.txt")
    return local if local.exists() else ROOT / name


def read_company_file(name):
    env_name = "COMPANY_INFO" if name == "info.txt" else "BOT_INSTRUCTIONS"
    if os.environ.get(env_name):
        return os.environ[env_name]
    return company_file_path(name).read_text(encoding="utf-8")


def write_company_file(name, content):
    if name not in {"info.txt", "instructions.txt"}:
        raise ValueError("Unknown company settings file")
    local = ROOT / name.replace(".txt", ".local.txt")
    local.write_text(content, encoding="utf-8")
