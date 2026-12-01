"""Regression tests for prices in a currency other than USD.

ISSUE: "bluetooth speaker under €60" searched under $60 and the reply showed the dollar prices
with € signs. SearchAPI.io's amazon.com search can't do better: `currency` is rejected unless the
delivery country is outside the US, and then most results come back without a price, while
`price_min`/`price_max` stay in dollars anyway. So only USD is supported for now: the currency is
never sent, and the config (objective, price limits) says prices are in USD, so the reply says
so instead of relabelling them.
"""

from app.configurations.agent import AGENT_OBJECTIVE
from app.configurations.integrations.registry import INTEGRATIONS
from app.configurations.parameters import PARAMETERS_BY_CODE
from app.configurations.tools.registry import TOOLS


def test_the_currency_is_never_sent():
    for tool in TOOLS:
        assert "currency" not in tool.optional_parameters + tool.required_parameters, tool.code
    for integration in INTEGRATIONS:
        mapped = {
            *getattr(integration, "query_params", {}).values(),
            *getattr(integration, "payload", {}).values(),
        }
        assert "currency" not in mapped, integration.code


def test_the_config_says_prices_are_in_usd():
    assert "USD" in AGENT_OBJECTIVE
    for code in ("min_price", "max_price", "currency"):
        description = PARAMETERS_BY_CODE[code].description
        assert "US dollars" in description or "USD" in description, code
