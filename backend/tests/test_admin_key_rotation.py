"""Changing the admin key without locking yourself out: old and new both work during the switch."""

from app.config import get_settings
from app.security import is_valid_admin_key
from tests.conftest import ADMIN_HEADERS


async def test_only_the_current_key_works_by_default(client) -> None:
    assert (await client.get("/v1/admin/tenants", headers=ADMIN_HEADERS)).status_code == 200
    assert (await client.get("/v1/admin/tenants", headers={"X-Admin-Key": "an-older-key"})).status_code == 401


async def test_during_a_rotation_both_the_new_and_the_previous_key_work(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_api_key", "the-new-key-xxxxxxxxxxxxxxxxxxxxxxxx")
    monkeypatch.setattr(get_settings(), "admin_api_key_previous", "test-admin-key")
    assert (await client.get("/v1/admin/tenants", headers={"X-Admin-Key": "the-new-key-xxxxxxxxxxxxxxxxxxxxxxxx"})).status_code == 200
    assert (await client.get("/v1/admin/tenants", headers=ADMIN_HEADERS)).status_code == 200  # the old one still works
    assert (await client.get("/v1/admin/tenants", headers={"X-Admin-Key": "something-else"})).status_code == 401


async def test_once_the_previous_key_is_cleared_it_stops_working(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_api_key", "the-new-key-xxxxxxxxxxxxxxxxxxxxxxxx")
    monkeypatch.setattr(get_settings(), "admin_api_key_previous", "")
    assert (await client.get("/v1/admin/tenants", headers=ADMIN_HEADERS)).status_code == 401


def test_an_unset_previous_key_never_matches_an_empty_or_missing_key(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_api_key_previous", "")
    assert is_valid_admin_key("") is False and is_valid_admin_key(None) is False


async def test_wrong_keys_still_count_towards_the_lockout_during_a_rotation(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_api_key_previous", "old-key-xxxxxxxxxxxxxxxxxxxxxxxxxxxx")
    monkeypatch.setattr(get_settings(), "admin_auth_failures_per_minute", 3)
    for _ in range(3):
        assert (await client.get("/v1/admin/tenants", headers={"X-Admin-Key": "guess"})).status_code == 401
    assert (await client.get("/v1/admin/tenants", headers={"X-Admin-Key": "guess"})).status_code == 429
