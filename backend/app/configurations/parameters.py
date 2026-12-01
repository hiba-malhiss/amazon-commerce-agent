from app.configurations.schemas import ParameterConfig

PARAMETERS = [
    ParameterConfig(
        code="brand",
        name="Brand",
        type="string",
        description="Product brand",
    ),
    ParameterConfig(
        code="category",
        name="Category",
        type="string",
        description=(
            "Broad shopping department, only when the user names one or it is obvious. "
            "Never the product type itself: 'tv' or 'headphones' are not categories "
            "(a TV is in 'electronics')."
        ),
    ),
    ParameterConfig(
        code="min_price",
        name="Minimum Price",
        type="number",
        description="Minimum product price, in US dollars (the only currency supported for now)",
    ),
    ParameterConfig(
        code="max_price",
        name="Maximum Price",
        type="number",
        description="Maximum product price, in US dollars (the only currency supported for now)",
    ),
    ParameterConfig(
        code="product_id",
        name="Product ID",
        type="string",
        description="Unique product identifier from the provider",
        missing_question=(
            "Which product do you mean? If the user named it, offer to search for it by that "
            "name (they can then pick it from the results); otherwise ask for its name, or its "
            "number if it is one of the results shown. Never ask for an id or identifier."
        ),
    ),
    ParameterConfig(
        code="product_name",
        name="Product Name",
        type="string",
        description=(
            "The kind of item to search for, or its name (e.g. 'headphones', 'running shoes'). "
            "Never a need, a person or an occasion: for 'a gift for my dad' or 'something for "
            "running', leave it out, and the user will be asked what kind of item they want"
        ),
    ),
    ParameterConfig(
        code="price",
        name="Price",
        type="number",
        description="Product price",
    ),
    ParameterConfig(
        code="currency",
        name="Currency",
        type="string",
        description="Currency of a product's price: always USD (the only one supported for now)",
    ),
    ParameterConfig(
        code="page",
        name="Page",
        type="number",
        description=(
            "Results page number, starting at 1. When the user asks for more options, "
            "set it to the previous request's page + 1"
        ),
    ),
    ParameterConfig(
        code="rating",
        name="Rating",
        type="number",
        description="Average customer rating, out of 5",
    ),
    ParameterConfig(
        code="review_count",
        name="Review Count",
        type="number",
        description="Number of customer ratings",
    ),
    ParameterConfig(
        code="image",
        name="Image",
        type="string",
        description="URL of the product's image",
    ),
    ParameterConfig(
        code="link",
        name="Link",
        type="string",
        description="URL of the product's page",
    ),
    ParameterConfig(
        code="features",
        name="Features",
        type="list",
        description="Key feature bullet points of a product",
    ),
    ParameterConfig(
        code="rating_breakdown",
        name="Rating Breakdown",
        type="object",
        description="How many ratings a product has at each star level (from its reviews)",
    ),
    ParameterConfig(
        code="customers_say",
        name="Customers Say",
        type="string",
        description="Amazon's summary of what a product's reviews say (from its reviews)",
    ),
    ParameterConfig(
        code="review_aspects",
        name="Review Aspects",
        type="list",
        description=(
            "Topics a product's reviews mention (quality, battery…) with their sentiment and "
            "how many mentions are positive or negative (from its reviews)"
        ),
    ),
    ParameterConfig(
        code="review_samples",
        name="Review Samples",
        type="list",
        description="A sample of a product's individual reviews (from its reviews)",
    ),
    ParameterConfig(
        code="sort",
        name="Sort order",
        type="string",
        description=(
            "How to order a new search's results, only when the user asks for an order "
            "('the cheapest tv', 'best rated headphones'). One of: 'price_low_to_high' "
            "(cheapest first), 'price_high_to_low' (most expensive first), 'average_review' "
            "(best rated), 'newest_arrivals' (newest), 'bestsellers' (best selling). Never for "
            "a question about results already shown ('which one is the cheapest?')."
        ),
    ),
    ParameterConfig(
        code="query",
        name="Query",
        type="string",
        description=(
            "The question to search documents for, in the user's own words. Only when the "
            "message refers back to something earlier (e.g. 'what about returning it?'), add "
            "what it refers to from the conversation so the query stands alone. Never add "
            "details the conversation doesn't contain."
        ),
    ),
]

# Lookup parameters by code
PARAMETERS_BY_CODE = {parameter.code: parameter for parameter in PARAMETERS}
