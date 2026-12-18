from app.pricing import cost_usd, prices_for


def test_cost_from_list_prices() -> None:
    # Opus: $4 per million input tokens, $20 per million output tokens.
    assert cost_usd("claude-opus-5-5", 1_000_000, 0) == 4.0
    assert cost_usd("claude-opus-5-5", 0, 1_000_000) == 20.0
    assert cost_usd("claude-opus-5-5", 206, 74) == round((206 * 4 + 74 * 20) / 1e6, 6)


def test_unknown_model_has_no_price() -> None:
    assert prices_for("claude-future-9") is None
    assert cost_usd("claude-future-9", 100, 100) is None
