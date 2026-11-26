from app.configurations.schemas import RAGIntegrationConfig

POLICIES_RAG = RAGIntegrationConfig(
    code="policies_rag",
    name="Store Policies RAG",
    description="Search store policy documents",
    knowledge_base_code="store_policies",
    top_k=5,
    relevance_threshold=0.3,
    # Measured on 6 questions: answerable ones score >= 0.996; "price matching" and "ship to
    # Mars" score 0.000, and "cancel after it ships" 0.817 (a related chunk). 0.9 separates them
    rerank_model="Xenova/ms-marco-MiniLM-L-6-v2",
    rerank_top_k=5,
    rerank_threshold=0.9,
)
