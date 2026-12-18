"""Estimated cost of Claude replies, from list prices.

Prices are USD per million tokens as (input, output), taken from Anthropic's
published list prices (checked Nov 2026; Haiku's rate applies to prompts up to
100K tokens). They're estimates for judging cost per reply and for pricing client
plans; the invoice from Anthropic is the source of truth. Update this table when
prices change or when you switch CHAT_MODEL to a model that isn't listed.
"""

MODEL_PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


def prices_for(model: str) -> tuple[float, float] | None:
    return MODEL_PRICES.get(model)


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """Estimated dollars for one call, or None if we don't know this model's price."""
    prices = prices_for(model)
    if prices is None:
        return None
    input_price, output_price = prices
    return round((input_tokens * input_price + output_tokens * output_price) / 1_000_000, 6)
