"""Pluggable backend interface for Agent Runtime Knowledge Retrieval.

MVP uses MvpKeywordBackend (Curated Markdown keyword + metadata filtering).
Future RAG implementations (chunking + embedding + vector index + hybrid + reranker)
implement this exact interface without changing Skills or Runtime callers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Sequence

from agent_runtime.knowledge_retrieval.types import RetrievalResult


class RetrievalBackend(ABC):
    """Abstract retrieval backend behind KnowledgeRetrievalService."""

    name: str = "abstract"

    @abstractmethod
    def search(
        self,
        query: str,
        *,
        topics: Sequence[str] | None = None,
        filters: dict[str, Any] | None = None,
        limit: int = 5,
    ) -> RetrievalResult:
        """Search verified Knowledge assets and return structured, traceable hits."""
