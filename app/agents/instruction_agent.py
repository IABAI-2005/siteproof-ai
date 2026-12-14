"""Structured instruction extraction behind the provider-neutral LLM interface."""

from app.domain.enums import InputModality
from app.domain.models import InstructionRecord


class InstructionAgent:
    def __init__(self, llm_client):
        self.llm_client = llm_client

    def extract(self, text: str, modality: InputModality = InputModality.TEXT) -> InstructionRecord:
        prompt = (
            "Extract an English construction instruction from the supplied text. "
            "Preserve quantities and locations, classify verbal versus written form, "
            "and include confidence scores for the six critical fields plus optional deadline.\n"
            f"Input modality: {modality.value}\nText:\n{text}"
        )
        result = self.llm_client.generate_structured(prompt, InstructionRecord)
        return result if isinstance(result, InstructionRecord) else InstructionRecord.model_validate(result)
