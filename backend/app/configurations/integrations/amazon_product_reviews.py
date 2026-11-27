from app.configurations.schemas import (
    APIIntegrationConfig,
    AuthenticationConfig,
    EntityMappingConfig,
)

# SearchAPI.io has no reviews engine: the product engine returns the reviews with the product.
# Mapped like any result, but not shown as cards: it's about a card the user already sees
AMAZON_PRODUCT_REVIEWS = APIIntegrationConfig(
    code="amazon_product_reviews",
    name="Amazon Product Reviews",
    description="Get what customers say about one Amazon product by ASIN using SearchAPI.io",
    url="https://www.searchapi.io/api/v1/search",
    method="GET",
    static_query_params={
        "engine": "amazon_product",
    },
    query_params={
        "asin": "product_id",
    },
    entity_mapping=EntityMappingConfig(
        entity_code="product_reviews",
        collection_path="",  # one object: the whole response
        field_mapping={
            "product_id": "product.asin",
            "product_name": "product.title",
            "rating": "product.rating",
            "review_count": "product.reviews",
            "rating_breakdown": "product.reviews_histogram",
            # Amazon's own summary of all reviews, when it shows one
            "customers_say": "ai_summary.summary",
            "review_aspects": "ai_summary.aspects",
            # A sample of individual reviews (not always in the response)
            "review_samples": "review_results.local",
        },
        show_as_cards=False,
    ),
    authentication=AuthenticationConfig(
        type="api_key",
        key_name="Authorization",
        key_location="header",
        key_prefix="Bearer ",
        api_key_env="SEARCHAPI_API_KEY",
    ),
)
