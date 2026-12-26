"""Deterministic test double for the text generation adapter."""

from ai.bedrock_client import GenerationResult


class MockClient:
    """Return a configured response without credentials or network access."""

    def __init__(self, response_text: str = '{"topic_id":"T02"}'):
        self.response_text = response_text

    def generate(
        self, prompt: str, *, system_prompt: str | None = None, max_tokens: int = 64
    ) -> GenerationResult:
        if not prompt.strip():
            raise ValueError("Prompt must not be empty.")
        if not 1 <= max_tokens <= 512:
            raise ValueError("max_tokens must be between 1 and 512.")
        return GenerationResult(
            text=self.response_text,
            model_id="mock",
            is_mock=True,
            stop_reason="end_turn",
        )
