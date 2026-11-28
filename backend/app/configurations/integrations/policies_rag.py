from app.configurations.schemas import RAGIntegrationConfig

POLICIES_RAG = RAGIntegrationConfig(
    code="policies_rag",
    name="Store Policies RAG",
    description="Search store policy documents",
    knowledge_base_code="store_policies",
    top_k=5,
    relevance_threshold=0.3,
    # A label, not a cut (like AUI, default 0.5): no threshold separated answerable questions
    # from related-only ones (headphones → "electronics" scored 0.31; "cancel before it ships"
    # 0.96), so the reply sees "high"/"low" and decides, with the citation check behind it
    rerank_model="Xenova/ms-marco-MiniLM-L-6-v2",
    rerank_top_k=5,
    rerank_threshold=0.5,
)
