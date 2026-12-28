"""Hexagonal port for HITL AI structured receipt intent extraction."""

from collections.abc import Sequence
from typing import Protocol

from solia.domain.catalog import Product
from solia.domain.drafting import AiExtractedIntent


class AiDraftingPort(Protocol):
    """Port for extracting structured receipt intent JSON from natural language."""

    def extract_draft(
        self,
        prompt_text: str,
        catalog: Sequence[Product],
    ) -> AiExtractedIntent:
        """Extract structured intent fields only (NEVER compute IGV or totals)."""
        ...
