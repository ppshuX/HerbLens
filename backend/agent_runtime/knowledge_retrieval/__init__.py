"""Public Runtime interface for unified Knowledge Retrieval."""

from agent_runtime.knowledge_retrieval.service import (
    KnowledgeRetrievalService,
    get_document,
    get_knowledge,
    search_knowledge,
)
from agent_runtime.knowledge_retrieval.types import (
    DocumentDetail,
    KnowledgeDetail,
    KnowledgeHit,
    RetrievalResult,
    SourceRef,
)

__all__ = [
    "DocumentDetail",
    "KnowledgeDetail",
    "KnowledgeHit",
    "KnowledgeRetrievalService",
    "RetrievalResult",
    "SourceRef",
    "get_document",
    "get_knowledge",
    "search_knowledge",
]
