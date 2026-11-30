"""Regression tests for vague requests ("a gift for my dad", "something for running").

ISSUE: a need instead of a kind of item was called out of scope, or searched as it was written.
Now the request is made without the product name (its description, config, says a need isn't
one), so the user is asked what kind of item they want; the reply sees the missing parameters'
descriptions, not just their codes, and suggests a few kinds that fit the need.
"""

from app.agent.prompts.generate_response import GENERATE_RESPONSE_PROMPT
from app.agent.prompts.understanding import UNDERSTANDING_PROMPT
from app.configurations.parameters import PARAMETERS, PARAMETERS_BY_CODE


def test_a_need_is_not_a_product_name():
    description = PARAMETERS_BY_CODE["product_name"].description.lower()
    assert "never a need" in description
    assert "leave it out" in description


def test_parameters_can_be_looked_up_by_code():
    assert set(PARAMETERS_BY_CODE) == {parameter.code for parameter in PARAMETERS}


def test_understanding_makes_the_request_without_an_unclear_required_value():
    assert "still\n  make the request and leave that parameter out" in UNDERSTANDING_PROMPT
    assert "describes a need instead of a required" in UNDERSTANDING_PROMPT


def test_the_reply_asks_with_suggestions():
    assert "\n  suggest two or three values that fit their need" in GENERATE_RESPONSE_PROMPT
