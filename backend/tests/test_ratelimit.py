"""Per-visitor rate limits: the limiter, IP detection, and the real endpoints."""

from types import SimpleNamespace

import pytest

from app.config import get_settings
from app.ratelimit import SlidingWindowLimiter, client_ip
from tests.conftest import create_tenant
from tests.fakes import FakeClient, make_response, text_block

ORIGIN = "https://acme-dental.example"


class Clock:
    """A clock the test controls, so 'a minute later' takes no real time."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# --- The limiter -------------------------------------------------------------------


def test_allows_up_to_the_limit_then_blocks() -> None:
    limiter = SlidingWindowLimiter(clock=Clock())
    assert [limiter.check("1.2.3.4", 3)[0] for _ in range(5)] == [True, True, True, False, False]


def test_the_window_slides_and_reports_when_to_retry() -> None:
    clock = Clock()
    limiter = SlidingWindowLimiter(window=60, clock=clock)
    for _ in range(2):
        limiter.check("ip", 2)
    clock.now += 45
    allowed, retry_after = limiter.check("ip", 2)
    assert allowed is False and retry_after == 15  # the oldest request ages out in 15s

    clock.now += 15
    assert limiter.check("ip", 2)[0] is True


def test_blocked_attempts_do_not_extend_the_block() -> None:
    clock = Clock()
    limiter = SlidingWindowLimiter(window=60, clock=clock)
    limiter.check("ip", 1)
    for _ in range(100):  # hammering while blocked...
        clock.now += 0.5
        assert limiter.check("ip", 1)[0] is False
    clock.now = 1000.0 + 60  # ...is released on schedule, not punished further
    assert limiter.check("ip", 1)[0] is True


def test_visitors_are_counted_separately() -> None:
    limiter = SlidingWindowLimiter(clock=Clock())
    assert limiter.check("1.1.1.1", 1)[0] and not limiter.check("1.1.1.1", 1)[0]
    assert limiter.check("2.2.2.2", 1)[0]


def test_memory_stays_bounded_under_a_flood_of_addresses() -> None:
    limiter = SlidingWindowLimiter(max_keys=100, clock=Clock())
    for i in range(10_000):
        limiter.check(f"10.0.{i // 256}.{i % 256}", 5)
    assert len(limiter._events) <= 100


def test_idle_visitors_are_forgotten_before_active_ones_are_evicted() -> None:
    clock = Clock()
    limiter = SlidingWindowLimiter(window=60, max_keys=3, clock=clock)
    limiter.check("old-1", 5)
    limiter.check("old-2", 5)
    clock.now += 120  # both are now idle
    limiter.check("busy", 5)
    limiter.check("new-1", 5)  # table is full of stale entries: they are dropped, not "busy"
    assert "busy" in limiter._events and "new-1" in limiter._events


# --- Finding the visitor's IP ---------------------------------------------------------


def fake_request(peer: str | None, forwarded: str | None = None):
    headers = {"x-forwarded-for": forwarded} if forwarded is not None else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer) if peer else None, headers=headers)


def test_without_a_trusted_proxy_forwarded_headers_are_ignored() -> None:
    # A visitor can write anything in X-Forwarded-For, so we must not believe it.
    assert client_ip(fake_request("9.9.9.9", "1.2.3.4"), trusted_proxies=0) == "9.9.9.9"


def test_behind_one_proxy_the_visitor_is_the_last_entry() -> None:
    # The load balancer appends the real visitor IP at the END. Anything before it is
    # whatever the visitor claimed.
    spoofed = "6.6.6.6, 7.7.7.7, 203.0.113.9"
    assert client_ip(fake_request("10.0.0.5", spoofed), trusted_proxies=1) == "203.0.113.9"


def test_behind_two_proxies_the_visitor_is_second_from_the_right() -> None:
    assert client_ip(fake_request("10.0.0.5", "6.6.6.6, 203.0.113.9, 10.1.1.1"), trusted_proxies=2) == "203.0.113.9"


@pytest.mark.parametrize("forwarded", [None, "", "not-an-ip", "<script>", "1.2.3.4, garbage"])
def test_missing_or_junk_headers_fall_back_to_the_connection_address(forwarded) -> None:
    assert client_ip(fake_request("10.0.0.5", forwarded), trusted_proxies=1) == "10.0.0.5"


def test_header_shorter_than_the_proxy_count_is_not_guessed_at() -> None:
    assert client_ip(fake_request("10.0.0.5", "1.2.3.4"), trusted_proxies=2) == "10.0.0.5"


def test_ipv6_addresses_are_normalized() -> None:
    assert client_ip(fake_request("10.0.0.5", "2001:DB8::1"), trusted_proxies=1) == "2001:db8::1"


def test_no_peer_at_all_does_not_crash() -> None:
    assert client_ip(fake_request(None), trusted_proxies=0) == "unknown"


# --- The real endpoints -----------------------------------------------------------------


@pytest.fixture
def fake_claude(monkeypatch) -> FakeClient:
    fake = FakeClient(make_response([text_block("Hello!")]))
    monkeypatch.setattr("app.api.chat.get_anthropic_client", lambda: fake)
    return fake


async def send(client, slug="acme-dental", origin=ORIGIN, **headers):
    return await client.post(
        "/v1/chat",
        json={"tenant_slug": slug, "messages": [{"role": "user", "content": "Hi"}]},
        headers={"Origin": origin, **headers},
    )


async def test_chat_is_limited_per_visitor_and_claude_is_not_called_once_blocked(client, fake_claude, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "chat_rate_limit_per_minute", 3)
    await create_tenant(client)
    statuses = [(await send(client)).status_code for _ in range(5)]
    assert statuses == [200, 200, 200, 429, 429]
    assert len(fake_claude.messages.calls) == 3  # blocked requests cost nothing


async def test_the_429_is_polite_and_says_when_to_retry(client, fake_claude, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "chat_rate_limit_per_minute", 1)
    await create_tenant(client)
    await send(client)
    blocked = await send(client)
    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["retry-after"]) <= 60
    assert blocked.json()["detail"] == "Too many messages. Please wait a moment and try again."
    # The widget (a browser on the client's site) must be able to READ this response.
    assert blocked.headers["access-control-allow-origin"] == ORIGIN


async def test_rotating_fake_client_names_does_not_evade_the_limit(client, fake_claude, monkeypatch) -> None:
    """The key is the visitor's IP only, so an attacker can't dodge it by inventing slugs."""
    monkeypatch.setattr(get_settings(), "chat_rate_limit_per_minute", 2)
    await create_tenant(client)
    codes = [(await send(client, slug=f"made-up-{i}")).status_code for i in range(4)]
    assert codes == [404, 404, 429, 429]  # unknown clients still use up the visitor's allowance


async def test_different_visitors_behind_the_load_balancer_have_separate_allowances(client, fake_claude, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "chat_rate_limit_per_minute", 1)
    monkeypatch.setattr(get_settings(), "trusted_proxy_count", 1)
    await create_tenant(client)
    assert (await send(client, **{"X-Forwarded-For": "203.0.113.1"})).status_code == 200
    assert (await send(client, **{"X-Forwarded-For": "203.0.113.2"})).status_code == 200  # someone else
    assert (await send(client, **{"X-Forwarded-For": "203.0.113.1"})).status_code == 429


async def test_a_visitor_cannot_escape_by_faking_the_forwarded_header(client, fake_claude, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "chat_rate_limit_per_minute", 1)
    monkeypatch.setattr(get_settings(), "trusted_proxy_count", 1)
    await create_tenant(client)
    # Same real visitor (the last entry, added by the load balancer) with a different fake prefix each time.
    codes = [(await send(client, **{"X-Forwarded-For": f"10.9.9.{i}, 203.0.113.50"})).status_code for i in range(3)]
    assert codes == [200, 429, 429]


async def test_without_a_trusted_proxy_the_forwarded_header_is_ignored(client, fake_claude, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "chat_rate_limit_per_minute", 1)
    await create_tenant(client)  # trusted_proxy_count is 0 (the default)
    codes = [(await send(client, **{"X-Forwarded-For": f"198.51.100.{i}"})).status_code for i in range(3)]
    assert codes == [200, 429, 429]


async def test_widget_config_has_its_own_limit(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "widget_config_rate_limit_per_minute", 2)
    await create_tenant(client)
    codes = [(await client.get("/v1/widget/config/acme-dental", headers={"Origin": ORIGIN})).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


async def test_health_checks_are_never_limited(client, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "chat_rate_limit_per_minute", 1)
    for _ in range(10):  # the load balancer polls this constantly
        assert (await client.get("/health")).status_code == 200


def test_limits_must_be_at_least_one() -> None:
    from app.config import Settings

    with pytest.raises(ValueError):
        Settings(chat_rate_limit_per_minute=0)
