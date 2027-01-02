# backend/app/settings.py
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MARATHON_", env_file=".env", extra="ignore")

    # Token typed once per device. Empty = no sign-in at all.
    auth_token: str = ""
    # Fernet key and calendar-feed token. Left empty, each is created once and kept in the data folder.
    encryption_key: str = ""
    ics_token: str = ""
    # Contact given to the push services (a mailto: or https: address), as Web Push asks.
    vapid_subject: str = "mailto:admin@example.com"
    data_dir: Path = Path("/data")
    db_path: Path = Path("/data/marathon.db")
    log_level: str = "INFO"
    tz: str = "Europe/Paris"
    morning_recap_time: str = "17:30"  # format HH:MM local time
    token_dir: Path = Path("/data/garmin_tokens")
    scheduler_enabled: bool = True
    # The built frontend (index.html, _app/…), served by the API itself.
    static_dir: Path = Path("/app/static")
    # Where the home button of the header leads (a start page listing one's apps), read from
    # HOME_URL, without the prefix. Empty = no button.
    home_url: str = Field(default="", validation_alias="HOME_URL")

    @field_validator("home_url")
    @classmethod
    def _http_address(cls, v: str) -> str:
        v = v.strip()
        if v and not v.startswith(("http://", "https://")):
            raise ValueError(f"HOME_URL={v} is not an http(s) address")
        return v

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_token)

settings = Settings()


def ensure_secrets() -> None:
    """Create the secrets nobody set, once, and keep them next to the database
    so they survive restarts. A value given in the environment always wins."""
    import base64
    import os
    import secrets as pysecrets

    for name, make in (
        ("encryption_key", lambda: base64.urlsafe_b64encode(os.urandom(32)).decode()),
        ("ics_token", lambda: pysecrets.token_urlsafe(24)),
    ):
        if getattr(settings, name):
            continue
        path = settings.db_path.parent / f"{name}.secret"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(mode=0o600)
            path.write_text(make())
        setattr(settings, name, path.read_text().strip())
