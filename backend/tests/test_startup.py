"""The app must refuse unsafe configuration instead of running with it."""

import pytest

from app.config import Settings
from app.main import check_startup_settings

STRONG_KEY = "x" * 40


def settings(**overrides) -> Settings:
    base = {"app_env": "production", "admin_api_key": STRONG_KEY, "embedding_backend": "fake", "debug": False}
    return Settings(**{**base, **overrides})


def test_debug_is_refused_outside_local_and_test() -> None:
    with pytest.raises(RuntimeError, match="DEBUG"):
        check_startup_settings(settings(debug=True))


def test_debug_is_allowed_locally() -> None:
    check_startup_settings(settings(app_env="local", debug=True, admin_api_key="change-me"))
    check_startup_settings(settings(app_env="test", debug=True))


def test_weak_admin_key_is_refused_in_production() -> None:
    with pytest.raises(RuntimeError, match="ADMIN_API_KEY"):
        check_startup_settings(settings(admin_api_key="change-me"))


def test_safe_production_settings_pass() -> None:
    check_startup_settings(settings())


def test_a_weak_previous_key_is_refused_in_production_but_empty_is_fine() -> None:
    check_startup_settings(settings(admin_api_key_previous=""))
    check_startup_settings(settings(admin_api_key_previous="y" * 40))
    with pytest.raises(RuntimeError, match="ADMIN_API_KEY_PREVIOUS"):
        check_startup_settings(settings(admin_api_key_previous="change-me"))


def test_api_docs_are_on_locally_and_off_in_production() -> None:
    from app.main import docs_settings

    assert docs_settings(settings(app_env="local"))["docs_url"] == "/docs"
    assert docs_settings(settings(app_env="test"))["openapi_url"] == "/openapi.json"
    assert docs_settings(settings(app_env="production")) == {"docs_url": None, "redoc_url": None, "openapi_url": None}
    assert docs_settings(settings(app_env="staging"))["docs_url"] is None  # anything that isn't local or test


def test_a_database_url_without_ssl_warns_in_production(caplog) -> None:
    import logging

    with caplog.at_level(logging.WARNING):
        check_startup_settings(settings(database_url="postgresql+asyncpg://u:p@db.example.rds.amazonaws.com:5432/app"))
    assert "ssl=require" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        check_startup_settings(settings(database_url="postgresql+asyncpg://u:p@db.example.rds.amazonaws.com:5432/app?ssl=require"))
    assert "ssl=require" not in caplog.text
