import pytest
from pydantic import ValidationError

from app.core.config import Environment, LogLevel, Settings


def test_settings_defaults() -> None:
    settings: Settings = Settings.model_validate({})

    assert settings.app_name == "AMVENOR API"
    assert settings.app_env is Environment.DEVELOPMENT
    assert settings.log_level is LogLevel.INFO
    assert settings.api_v1_prefix == "/api/v1"
    assert settings.is_production is False


def test_is_production_flag() -> None:
    dev_settings: Settings = Settings.model_validate(
        {"app_env": Environment.DEVELOPMENT},
    )
    test_settings: Settings = Settings.model_validate(
        {"app_env": Environment.TEST},
    )
    prod_settings: Settings = Settings.model_validate(
        {"app_env": Environment.PRODUCTION},
    )

    assert dev_settings.is_production is False
    assert test_settings.is_production is False
    assert prod_settings.is_production is True


def test_settings_are_immutable() -> None:
    settings: Settings = Settings.model_validate({})
    attr_name: str = "app_env"

    with pytest.raises(ValidationError):
        setattr(settings, attr_name, Environment.PRODUCTION)


def test_settings_reject_invalid_values() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"app_env": "staging"})

    with pytest.raises(ValidationError):
        Settings.model_validate({"log_level": "VERBOSE"})
