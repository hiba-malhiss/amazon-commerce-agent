from app.configurations.schemas import EntityConfig

# What customers say about one product: information for the reply, not a card to pick from
PRODUCT_REVIEWS = EntityConfig(
    code="product_reviews",
    name="Product Reviews",
    parameters=[
        "product_id",
        "product_name",
        "rating",
        "review_count",
        "rating_breakdown",
        "customers_say",
        "review_aspects",
        "review_samples",
    ],
    identifier_parameter="product_id",
    label_parameter="product_name",
)
