from app.configurations.schemas import (
    APIIntegrationConfig,
    AuthenticationConfig,
    EntityMappingConfig,
    ResultsCheckConfig,
)

AMAZON_PRODUCT_SEARCH = APIIntegrationConfig(
    code="amazon_product_search",
    name="Amazon Product Search",
    description="Search Amazon products using SearchAPI.io",
    url="https://www.searchapi.io/api/v1/search",
    method="GET",
    static_query_params={
        "engine": "amazon_search",
    },
    query_params={
        "q": "product_name",
        "currency": "currency",
        "price_min": "min_price",
        "price_max": "max_price",
        "sort_by": "sort",
        "page": "page",
    },
    entity_mapping=EntityMappingConfig(
        entity_code="product",
        collection_path="organic_results",
        field_mapping={
            "product_id": "asin",
            "product_name": "title",
            "brand": "brand",
            "price": "extracted_price",
            "rating": "rating",
            "review_count": "reviews",
            "image": "thumbnail",
            "link": "link",
        },
    ),
    # Sorting a broad keyword by price returns cheap accessories (a $3 sticker for "cheapest
    # tv"): a sorted search whose results are mostly other items runs again without the sort
    results_check=ResultsCheckConfig(
        drop_on_retry=["sort"],
        match_parameter="product_name",
    ),
    authentication=AuthenticationConfig(
        type="api_key",
        key_name="Authorization",
        key_location="header",
        key_prefix="Bearer ",
        api_key_env="SEARCHAPI_API_KEY",
    ),
)
