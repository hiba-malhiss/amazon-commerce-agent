from .product import PRODUCT
from .product_reviews import PRODUCT_REVIEWS

# Registered entity definitions
ENTITIES = [PRODUCT, PRODUCT_REVIEWS]

# Lookup entity definitions by code
ENTITIES_BY_CODE = {entity.code: entity for entity in ENTITIES}
