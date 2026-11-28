from app.configurations.schemas import ToolConfig

SEARCH_POLICIES = ToolConfig(
    code="search_policies",
    name="Search Store Policies",
    description=(
        "Answer questions about the store's policies: returns and refunds, shipping and "
        "delivery (times, international shipping), order cancellation, warranty and "
        "protection plans, payment methods and billing, including for a specific product "
        "or product type (e.g. the return policy for headphones)."
    ),
    required_parameters=["query"],
    integration_code="policies_rag",
)
