"""What a `prompts.yaml` run might cost, from the dated list prices in prices.yaml. Always an estimate, never a guess."""

from __future__ import annotations

from pathlib import Path

import yaml

PRICES = Path(__file__).parent / "prices.yaml"
UNKNOWN = "cost unknown, check provider pricing"


def load_prices() -> dict:
    return yaml.safe_load(PRICES.read_text(encoding="utf-8"))


def estimate(models: dict[str, str], calls_each: int, prices: dict | None = None) -> dict:
    """`models` maps each provider to its model. A low or high of None means the cost is unknown."""
    prices = prices or load_prices()
    engines = {}
    for provider, model in models.items():
        rates = (prices.get("models") or {}).get(model) or {}
        usage = (prices.get("per_answer") or {}).get(provider) or {}
        engines[provider] = {"model": model, "calls": calls_each,
                             **{size: _cost(rates, usage.get(size), calls_each) for size in ("low", "high")},
                             "assumed_per_answer": usage, "prices": rates}
    totals = {size: None if any(e[size] is None for e in engines.values()) else round(sum(e[size] for e in engines.values()), 2)
              for size in ("low", "high")}
    return {"is_estimate": True, "currency": "USD", "prices_checked": str(prices.get("checked")), **totals, "engines": engines}


def _cost(rates: dict, usage: dict | None, calls: int) -> float | None:
    if not usage:
        return None
    total = 0.0
    for price, amount, per in (("input_per_million", "input_tokens", 1_000_000),
                               ("output_per_million", "output_tokens", 1_000_000),
                               ("search_per_thousand", "searches", 1_000)):
        usd = (rates.get(price) or {}).get("usd")
        if usd is None or usage.get(amount) is None:
            return None
        total += usd * usage[amount] / per
    return round(total * calls, 2)


def estimate_text(cost: dict) -> str:
    lines = [f"Estimated cost: {_span(cost)}" + ("" if cost["low"] is None else " (an estimate, not a bill)")]
    for provider, engine in cost["engines"].items():
        lines.append(f"  {provider}, {engine['model']}: {_span(engine)}")
        if engine["low"] is not None:
            low, high = engine["assumed_per_answer"]["low"], engine["assumed_per_answer"]["high"]
            lines.append(f"    assumes per answer {_usage(low)} (low) to {_usage(high)} (high)")
    lines.append(f"  List prices checked {cost['prices_checked']}, web search fees included. Sources: prices.yaml.")
    lines.append("  Retries after errors and long Claude answers that resume can add requests beyond the planned calls.")
    return "\n".join(lines)


def _span(item: dict) -> str:
    return UNKNOWN if item["low"] is None or item["high"] is None else f"${item['low']:,.2f} to ${item['high']:,.2f}"


def _usage(usage: dict) -> str:
    return f"{usage['searches']} search{'' if usage['searches'] == 1 else 'es'}, " \
           f"{usage['input_tokens']:,} tokens in, {usage['output_tokens']:,} out"
