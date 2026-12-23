"""Guessing the admin key is slowed down: too many WRONG keys from one address locks it out."""

from app.config import get_settings
from app.ratelimit import admin_failure_limiter
from tests.conftest import ADMIN_HEADERS, create_tenant

URL = "/v1/admin/tenants"
WRONG = {"X-Admin-Key": "not-the-key"}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def test_after_too_many_wrong_keys_even_the_right_key_is_refused(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_auth_failures_per_minute", 3)
    assert [(await client.get(URL, headers=WRONG)).status_code for _ in range(3)] == [401, 401, 401]

    locked = await client.get(URL, headers=ADMIN_HEADERS)  # the CORRECT key, but the address is locked out
    assert locked.status_code == 429
    assert 1 <= int(locked.headers["retry-after"]) <= 60
    assert "Too many wrong admin keys" in locked.json()["detail"]
    assert (await client.get(URL, headers=WRONG)).status_code == 429  # and guessing gets nowhere


async def test_a_missing_key_counts_as_a_failure_too(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_auth_failures_per_minute", 2)
    assert [(await client.get(URL)).status_code for _ in range(3)] == [401, 401, 429]


async def test_correct_requests_never_count_against_you(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_auth_failures_per_minute", 2)
    for _ in range(30):
        assert (await client.get(URL, headers=ADMIN_HEADERS)).status_code == 200
    assert admin_failure_limiter.count("127.0.0.1")[0] == 0


async def test_the_lockout_lifts_after_the_minute(client, monkeypatch) -> None:
    clock = Clock()
    monkeypatch.setattr(admin_failure_limiter, "clock", clock)
    monkeypatch.setattr(get_settings(), "admin_auth_failures_per_minute", 2)
    for _ in range(2):
        await client.get(URL, headers=WRONG)
    assert (await client.get(URL, headers=ADMIN_HEADERS)).status_code == 429
    clock.now += 61
    assert (await client.get(URL, headers=ADMIN_HEADERS)).status_code == 200


async def test_one_visitors_failures_do_not_lock_out_another(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_auth_failures_per_minute", 2)
    monkeypatch.setattr(get_settings(), "trusted_proxy_count", 1)
    attacker = {"X-Forwarded-For": "203.0.113.66"}
    owner = {"X-Forwarded-For": "198.51.100.7", **ADMIN_HEADERS}
    for _ in range(2):
        await client.get(URL, headers={**attacker, **WRONG})
    assert (await client.get(URL, headers={**attacker, **ADMIN_HEADERS})).status_code == 429
    assert (await client.get(URL, headers=owner)).status_code == 200  # you can still get in


async def test_the_dashboard_sees_the_lockout_message(client, monkeypatch) -> None:
    """The login screen shows the server's text for anything other than a plain 401."""
    monkeypatch.setattr(get_settings(), "admin_auth_failures_per_minute", 1)
    await client.get(URL, headers=WRONG)
    resp = await client.get(URL, headers=WRONG)
    assert resp.status_code == 429 and resp.json()["detail"].startswith("Too many")


async def test_normal_admin_work_is_unaffected(client) -> None:
    await create_tenant(client)
    assert (await client.get(URL, headers=ADMIN_HEADERS)).status_code == 200
