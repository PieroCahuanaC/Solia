"""HITL AI structured intent extraction adapters (Gemini primary, Groq optional)."""

from solia.infrastructure.ai.gemini_drafter import GeminiAiDrafter
from solia.infrastructure.ai.groq_drafter import GroqAiDrafter

__all__ = ["GeminiAiDrafter", "GroqAiDrafter"]
