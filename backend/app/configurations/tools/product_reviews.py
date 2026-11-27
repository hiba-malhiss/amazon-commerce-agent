from app.configurations.schemas import ToolConfig

PRODUCT_REVIEWS = ToolConfig(
    code="product_reviews",
    name="Product Reviews",
    description=(
        "Summarize what customers say about one product by its product_id: what they like and "
        "dislike, common complaints, and the rating breakdown. Use it for questions about "
        "reviews, complaints, reliability, or what people think of a product. One request per "
        "product."
    ),
    required_parameters=["product_id"],
    integration_code="amazon_product_reviews",
)
