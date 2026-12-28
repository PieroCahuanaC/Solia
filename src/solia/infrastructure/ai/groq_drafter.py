"""Optional Groq OpenAI-compatible JSON adapter implementing AiDraftingPort via requests."""

import json
from collections.abc import Sequence

import requests

from solia.domain.catalog import Product
from solia.domain.drafting import AiExtractedIntent
from solia.infrastructure.ai.prompts import (
    SYSTEM_PROMPT,
    AiDraftExtractionSchema,
    build_user_prompt,
    extraction_schema_to_domain,
)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


class GroqAiDrafter:
    """Extract structured receipt intent via Groq's OpenAI-compatible REST endpoint."""

    def __init__(
        self,
        api_key: str,
        model: str = "openai/gpt-oss-120b",
        endpoint_url: str = GROQ_CHAT_COMPLETIONS_URL,
        timeout_seconds: float = 20.0,
    ) -> None:
        if not api_key.strip():
            raise ValueError("GROQ_API_KEY must be non-empty.")
        self._api_key = api_key.strip()
        self._model = model.strip() or "openai/gpt-oss-120b"
        self._endpoint_url = endpoint_url
        self._timeout_seconds = timeout_seconds

    def extract_draft(
        self,
        prompt_text: str,
        catalog: Sequence[Product],
    ) -> AiExtractedIntent:
        """Send structured JSON chat completion request to Groq and validate via Pydantic."""
        schema_json = json.dumps(AiDraftExtractionSchema.model_json_schema(), ensure_ascii=False)
        system_msg = (
            f"{SYSTEM_PROMPT}\n\n"
            f"Respond strictly with a valid JSON object conforming to this JSON Schema:\n"
            f"{schema_json}"
        )
        user_msg = build_user_prompt(prompt_text, catalog)

        payload = {
            "model": self._model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
        }
        response = requests.post(
            self._endpoint_url,
            json=payload,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            timeout=self._timeout_seconds,
        )
        response.raise_for_status()
        body = response.json()
        content = body["choices"][0]["message"]["content"]
        validated = AiDraftExtractionSchema.model_validate_json(content)
        return extraction_schema_to_domain(validated)
