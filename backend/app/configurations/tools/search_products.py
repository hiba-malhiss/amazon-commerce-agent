from app.configurations.schemas import ToolConfig

SEARCH_PRODUCTS = ToolConfig(
    code="search_products",
    name="Search Products",
    description=(
        "Find Amazon products to buy, by the kind of item or its name (e.g. 'TV'). A need "
        "(a gift for someone, something for an activity) is a search too, made without "
        "product_name: the need is not a product name, and the user is asked what kind of item"
    ),
    required_parameters=["product_name"],
    optional_parameters=[
        #         "brand",
        #         "category",
        "min_price",
        "max_price",
        # A sorted search's results are checked (the integration's results_check): sorting a
        # broad keyword by price returns cheap accessories (a $3 "TV sticker" for "cheapest tv")
        "sort",
        "currency",
        "page",
    ],
    integration_code="amazon_product_search",
)
