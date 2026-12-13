from app.settings import Settings


def test_morning_recap_time_defaults_to_1730():
    s = Settings(_env_file=None)
    assert s.morning_recap_time == "17:30"


def test_morning_recap_time_overridable_via_env(monkeypatch):
    monkeypatch.setenv("MARATHON_MORNING_RECAP_TIME", "07:00")
    s = Settings(_env_file=None)
    assert s.morning_recap_time == "07:00"


def test_missing_secrets_are_created_once_and_kept(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet

    from app import settings as settings_module

    s = settings_module.settings
    monkeypatch.setattr(s, "db_path", tmp_path / "marathon.db")
    monkeypatch.setattr(s, "encryption_key", "")
    monkeypatch.setattr(s, "ics_token", "given-in-env")
    settings_module.ensure_secrets()
    first = s.encryption_key
    Fernet(first.encode())  # a valid key
    assert s.ics_token == "given-in-env" and not (tmp_path / "ics_token.secret").exists()

    monkeypatch.setattr(s, "encryption_key", "")
    settings_module.ensure_secrets()
    assert s.encryption_key == first
