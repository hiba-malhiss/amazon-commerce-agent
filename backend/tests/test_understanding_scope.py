"""Regression test for policy questions called out of scope.

ISSUE: Understanding (gpt-4.1-mini) called policy questions out of scope ("can I cancel an order
after it ships?"), though `search_policies` answers them. The schema's example for
`out_of_scope_reason` was "return policy question: no tool for store policies", written before
that tool existed, so it taught the model to refuse them; the eval dataset expected the same.
"""

from app.agent.schemas.understanding import UnderstandingResult
from app.configurations.tools.registry import TOOLS
from evals.understanding.dataset import EXAMPLES


def test_the_out_of_scope_example_is_not_a_supported_task():
    description = UnderstandingResult.model_fields["out_of_scope_reason"].description.lower()
    assert "polic" not in description
    for tool in TOOLS:
        assert tool.name.lower() not in description


def test_the_eval_expects_policy_questions_to_search_the_policies():
    policy_cases = [case for case in EXAMPLES if case["metadata"]["category"] == "policy"]
    assert len(policy_cases) >= 3
    for case in policy_cases:
        assert not case["outputs"]["out_of_scope"]
        assert [r["tool"] for r in case["outputs"]["requests"]] == ["search_policies"]
