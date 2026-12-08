from typing import ClassVar

import pytest
from pydantic import ValidationError
from pydantic_settings import SettingsConfigDict
from sqlalchemy.engine import URL

from app.core.config import CookieSameSite, Environment, LogLevel, Settings


class IsolatedSettings(Settings):
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_file=None,
        extra="ignore",
        frozen=True,
    )


def _valid_db_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "postgres_host": "127.0.0.1",
        "postgres_port": 5432,
        "postgres_user": "test_user",
        "postgres_password": "test-only-password",
        "postgres_db": "test_db",
    }
    payload.update(overrides)
    return payload


def test_settings_loads_from_environment_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_values: dict[str, str] = {
        "APP_NAME": "AMVENOR Test API",
        "APP_ENV": "test",
        "LOG_LEVEL": "DEBUG",
        "API_V1_PREFIX": "/api/v1/",
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": "5433",
        "POSTGRES_USER": "env_user",
        "POSTGRES_PASSWORD": "env-secret-password",
        "POSTGRES_DB": "env_db",
        "DB_ECHO": "true",
        "SESSION_COOKIE_NAME": "custom_session",
        "CSRF_COOKIE_NAME": "custom_csrf",
        "SESSION_TTL_HOURS": "24",
        "SESSION_COOKIE_SECURE": "false",
        "SESSION_COOKIE_SAME_SITE": "strict",
    }
    for key, value in env_values.items():
        monkeypatch.setenv(key, value)

    settings: IsolatedSettings = IsolatedSettings.from_env()

    assert settings.app_name == "AMVENOR Test API"
    assert settings.app_env is Environment.TEST
    assert settings.log_level is LogLevel.DEBUG
    assert settings.api_v1_prefix == "/api/v1"
    assert settings.postgres_host == "127.0.0.1"
    assert settings.postgres_port == 5433
    assert settings.postgres_user == "env_user"
    assert settings.postgres_password.get_secret_value() == "env-secret-password"
    assert settings.postgres_db == "env_db"
    assert settings.db_echo is True
    assert settings.session_cookie_name == "custom_session"
    assert settings.csrf_cookie_name == "custom_csrf"
    assert settings.session_ttl_hours == 24
    assert settings.session_ttl_seconds == 86400
    assert settings.session_cookie_secure is False
    assert settings.session_cookie_same_site is CookieSameSite.STRICT
    assert settings.is_production is False


def test_settings_requires_database_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_env_keys: tuple[str, ...] = (
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
    )
    for key in db_env_keys:
        monkeypatch.delenv(key, raising=False)

    with pytest.raises(ValidationError):
        IsolatedSettings.from_env()


def test_is_production_flag() -> None:
    dev_settings: Settings = IsolatedSettings.model_validate(
        _valid_db_payload(app_env=Environment.DEVELOPMENT),
    )
    test_settings: Settings = IsolatedSettings.model_validate(
        _valid_db_payload(app_env=Environment.TEST),
    )
    prod_settings: Settings = IsolatedSettings.model_validate(
        _valid_db_payload(app_env=Environment.PRODUCTION),
    )

    assert dev_settings.is_production is False
    assert test_settings.is_production is False
    assert prod_settings.is_production is True
    assert prod_settings.session_cookie_secure is True


def test_database_url_masks_and_encodes_credentials() -> None:
    raw_password: str = "s3cr3t@value/1"
    settings: Settings = IsolatedSettings.model_validate(
        _valid_db_payload(
            postgres_host="localhost",
            postgres_port=5433,
            postgres_user="amv_user",
            postgres_password=raw_password,
            postgres_db="amvenor_test",
        ),
    )
    url: URL = settings.database_url
    masked_url: str = str(url)
    full_url: str = url.render_as_string(hide_password=False)

    assert url.drivername == "postgresql+psycopg"
    assert url.username == "amv_user"
    assert url.password == raw_password
    assert url.host == "localhost"
    assert url.port == 5433
    assert url.database == "amvenor_test"
    assert raw_password not in repr(settings)
    assert raw_password not in masked_url
    assert masked_url == (
        "postgresql+psycopg://amv_user:***@localhost:5433/amvenor_test"
    )
    assert full_url == (
        "postgresql+psycopg://amv_user:s3cr3t%40value%2F1@localhost:5433/amvenor_test"
    )


def test_settings_are_immutable() -> None:
    settings: Settings = IsolatedSettings.model_validate(_valid_db_payload())
    attr_name: str = "app_env"

    with pytest.raises(ValidationError):
        setattr(settings, attr_name, Environment.PRODUCTION)


def test_settings_reject_invalid_values() -> None:
    invalid_payloads: list[dict[str, object]] = [
        _valid_db_payload(app_env="staging"),
        _valid_db_payload(log_level="VERBOSE"),
        _valid_db_payload(postgres_port=70000),
        _valid_db_payload(postgres_host="   "),
        _valid_db_payload(postgres_password="   "),
        _valid_db_payload(api_v1_prefix="api/v1"),
        _valid_db_payload(api_v1_prefix="/"),
        _valid_db_payload(app_env=Environment.PRODUCTION, db_echo=True),
        _valid_db_payload(
            app_env=Environment.PRODUCTION,
            session_cookie_secure=False,
        ),
        _valid_db_payload(
            session_cookie_name="amvenor_auth",
            csrf_cookie_name="amvenor_auth",
        ),
        _valid_db_payload(session_cookie_name="bad cookie"),
        _valid_db_payload(csrf_cookie_name="   "),
        _valid_db_payload(session_ttl_hours=0),
        _valid_db_payload(session_ttl_hours=721),
        _valid_db_payload(session_cookie_same_site="none"),
    ]
    for payload in invalid_payloads:
        with pytest.raises(ValidationError):
            IsolatedSettings.model_validate(payload)
