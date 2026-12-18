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
