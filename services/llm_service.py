"""
LLM service wrapper for Groq.

Design rationale:
- Centralizes all LLM interaction behind a single interface.
- Implements retry logic with exponential backoff for transient failures.
- Validates LLM responses against Pydantic models before returning.
- Handles JSON extraction from LLM responses (strips markdown fences, repairs common issues).
- Logs token usage and latency for observability.
"""

import json
import re
import time
from typing import TypeVar

from groq import Groq
from loguru import logger
from pydantic import BaseModel, ValidationError

from config import settings

T = TypeVar("T", bound=BaseModel)


class LLMService:
    """
    Wrapper around Groq for structured JSON output.

    Usage:
        service = LLMService()
        result = service.generate(prompt, InspectionExtractionResult)
    """

    def __init__(self) -> None:
        if not settings.groq_api_key:
            raise ValueError(
                "GROQ_API_KEY is not set. "
                "Get a free key at https://console.groq.com/keys "
                "and add it to your .env file."
            )

        self._client = Groq(api_key=settings.groq_api_key)
        self._model = settings.groq_model
        logger.info("LLM service initialized with model: {}", self._model)

    def health_check(self) -> bool:
        """
        Test the Groq API connection with a minimal prompt.

        Returns True if the API responds successfully, False otherwise.
        Logs the specific error on failure for diagnostics.
        """
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {
                        "role": "user",
                        "content": 'Respond with this exact json: {"status": "ok"}',
                    }
                ],
                temperature=0,
                max_tokens=20,
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content
            if content and "ok" in content:
                logger.info("Health check passed — Groq API is reachable")
                return True
            logger.warning("Health check: unexpected response — {}", content)
            return True  # API responded, just unexpected content
        except Exception as e:
            logger.error("Health check failed — {}", e)
            return False

    def generate(
        self,
        prompt: str,
        response_model: type[T],
        temperature: float | None = None,
    ) -> T:
        """
        Send a prompt to Groq and parse the response into a Pydantic model.

        Args:
            prompt: The fully formatted prompt string.
            response_model: The Pydantic model class to validate against.
            temperature: Override for generation temperature.

        Returns:
            Validated instance of response_model.

        Raises:
            RuntimeError: If all retries are exhausted.
        """
        temp = temperature if temperature is not None else settings.llm_temperature
        last_error: Exception | None = None

        for attempt in range(1, settings.llm_max_retries + 1):
            try:
                logger.info(
                    "LLM call attempt {}/{} for {}",
                    attempt,
                    settings.llm_max_retries,
                    response_model.__name__,
                )

                start_time = time.time()

                response = self._client.chat.completions.create(
                    model=self._model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are a building diagnostics AI. "
                                "Respond ONLY with valid JSON matching the requested schema. "
                                "No markdown fences, no commentary."
                            ),
                        },
                        {"role": "user", "content": prompt},
                    ],
                    temperature=temp,
                    max_tokens=4000,
                    response_format={"type": "json_object"},
                )

                elapsed = time.time() - start_time
                logger.info("LLM responded in {:.1f}s", elapsed)

                # Check for truncation
                finish_reason = response.choices[0].finish_reason
                if finish_reason == "length":
                    logger.warning(
                        "LLM response was truncated (finish_reason=length). "
                        "Output may be incomplete."
                    )

                # Extract and parse JSON
                raw_text = response.choices[0].message.content
                if not raw_text:
                    raise ValueError("LLM returned empty response")

                json_str = _extract_json(raw_text)
                data = json.loads(json_str)
                result = response_model.model_validate(data)

                logger.info("Successfully parsed response into {}", response_model.__name__)
                return result

            except (json.JSONDecodeError, ValidationError) as e:
                last_error = e
                logger.warning(
                    "Attempt {}: Failed to parse LLM response — {}",
                    attempt,
                    str(e)[:200],
                )
                # Log raw response snippet for debugging
                if 'raw_text' in locals() and raw_text:
                    logger.debug(
                        "Raw response (first 500 chars): {}",
                        raw_text[:500],
                    )
                if attempt < settings.llm_max_retries:
                    wait = 2 ** attempt
                    logger.info("Retrying in {}s...", wait)
                    time.sleep(wait)

            except Exception as e:
                last_error = e
                logger.error("Attempt {}: LLM call failed — {}", attempt, e)
                if attempt < settings.llm_max_retries:
                    wait = 2 ** attempt
                    logger.info("Retrying in {}s...", wait)
                    time.sleep(wait)

        raise RuntimeError(
            f"All {settings.llm_max_retries} LLM attempts failed for "
            f"{response_model.__name__}. Last error: {last_error}"
        )

    def generate_raw(self, prompt: str, temperature: float | None = None) -> str:
        """
        Send a prompt and return raw text response (for non-JSON outputs).

        Used for executive summary generation or other free-text outputs.
        """
        temp = temperature if temperature is not None else settings.llm_temperature

        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "user", "content": prompt},
            ],
            temperature=temp,
        )

        return response.choices[0].message.content or ""


def _extract_json(text: str) -> str:
    """
    Extract JSON from LLM response text.

    Handles common issues:
    - Markdown code fences (```json ... ```)
    - Leading/trailing whitespace
    - Text before/after the JSON object
    """
    # Strip markdown code fences
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*\n?", "", text)
    text = re.sub(r"\n?\s*```$", "", text)
    text = text.strip()

    # If the text doesn't start with { or [, try to find the JSON
    if not text.startswith(("{", "[")):
        # Find the first { or [
        match = re.search(r"[\{\[]", text)
        if match:
            text = text[match.start():]

    # If the text doesn't end with } or ], find the last one
    if not text.endswith(("}", "]")):
        # Find the last } or ]
        for i in range(len(text) - 1, -1, -1):
            if text[i] in ("}", "]"):
                text = text[:i + 1]
                break

    return text
