"""Google Gemini Structured Outputs adapter implementing AiDraftingPort."""

from collections.abc import Sequence
from typing import Any

from google import genai
from google.genai import types

from solia.domain.catalog import Product
from solia.domain.drafting import AiExtractedIntent
from solia.infrastructure.ai.prompts import (
    SYSTEM_PROMPT,
    AiDraftExtractionSchema,
    build_user_prompt,
    extraction_schema_to_domain,
)


class GeminiAiDrafter:
    """Extract structured receipt intent via Google GenAI SDK native Structured Outputs."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        client: Any | None = None,
    ) -> None:
        if not api_key.strip() and client is None:
            raise ValueError("GEMINI_API_KEY must be non-empty.")
        self._model = model.strip() or "gemini-3.5-flash-lite"
        self._client: Any = client if client is not None else genai.Client(api_key=api_key.strip())

    def extract_draft(
        self,
        prompt_text: str,
        catalog: Sequence[Product],
    ) -> AiExtractedIntent:
        """Call Gemini with response_schema=AiDraftExtractionSchema and map to domain intent."""
        user_prompt = build_user_prompt(prompt_text, catalog)
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.1,
            response_mime_type="application/json",
            response_schema=AiDraftExtractionSchema,
        )
        response = self._client.models.generate_content(
            model=self._model,
            contents=user_prompt,
            config=config,
        )

        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, AiDraftExtractionSchema):
            return extraction_schema_to_domain(parsed)

        raw_text = getattr(response, "text", None)
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise RuntimeError("Gemini returned an empty response for draft extraction.")

        validated = AiDraftExtractionSchema.model_validate_json(raw_text)
        return extraction_schema_to_domain(validated)
