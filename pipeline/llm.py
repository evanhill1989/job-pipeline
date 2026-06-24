"""Anthropic API client wrapper with structured output and retry logic."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import anthropic
from pydantic import BaseModel, ValidationError
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

if TYPE_CHECKING:
    pass


class StructuredOutputError(Exception):
    pass


def _tool_name(cls: type) -> str:
    """Convert CamelCase class name to record_snake_case tool name."""
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", cls.__name__)
    return "record_" + name.lower()


# claude-opus-4-7 uses extended thinking and rejects the temperature param.
_NO_TEMPERATURE_MODELS = frozenset(["claude-opus-4-7"])


def _build_kwargs(
    model: str,
    system: str,
    messages: list,
    max_tokens: int,
    temperature: float,
    extra: dict,
) -> dict:
    kwargs = dict(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=messages,
        **extra,
    )
    if model not in _NO_TEMPERATURE_MODELS:
        kwargs["temperature"] = temperature
    return kwargs


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, anthropic.RateLimitError):
        return True
    if isinstance(exc, anthropic.APIConnectionError):
        return True
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code >= 500:
        return True
    return False


_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        from pipeline import config

        if not config.ANTHROPIC_API_KEY:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Add it to .env or your environment."
            )
        _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _client


@retry(
    retry=retry_if_exception(_is_retryable),
    wait=wait_exponential(multiplier=1, min=4, max=60),
    stop=stop_after_attempt(3),
    reraise=True,
)
def _create_message(client: anthropic.Anthropic, **kwargs) -> anthropic.types.Message:
    return client.messages.create(**kwargs)


def structured_call(
    model: str,
    system: str,
    user: str,
    schema: type[BaseModel],
    *,
    temperature: float = 0.2,
    max_tokens: int = 4096,
    logger: logging.Logger | None = None,
) -> BaseModel:
    """
    Call the Anthropic API with forced tool use to get a validated Pydantic object.

    Retries once with validation error feedback if the model returns an invalid response.
    Retries up to 3 times with exponential backoff on transient API errors.
    """
    client = _get_client()
    tool_name = _tool_name(schema)
    schema_doc = schema.__doc__ or f"Record a {schema.__name__} object."

    tool_def = {
        "name": tool_name,
        "description": schema_doc,
        "input_schema": schema.model_json_schema(),
    }

    last_error: Exception | None = None
    current_user = user

    for attempt in range(2):
        if attempt == 1 and logger:
            logger.warning("Retrying structured call after validation error: %s", last_error)

        response = _create_message(
            client,
            **_build_kwargs(
                model, system,
                [{"role": "user", "content": current_user}],
                max_tokens, temperature,
                {"tools": [tool_def], "tool_choice": {"type": "tool", "name": tool_name}},
            ),
        )

        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens

        if logger:
            logger.info(
                "API call: model=%s in=%d out=%d tool=%s",
                model,
                input_tokens,
                output_tokens,
                tool_name,
            )

        try:
            tool_block = next(
                b for b in response.content if b.type == "tool_use"
            )
        except StopIteration:
            last_error = StructuredOutputError("Model response contained no tool_use block.")
            current_user = (
                user
                + f"\n\nError: Your previous response did not call the {tool_name} tool. "
                "You must call it. Try again."
            )
            continue

        try:
            result = schema.model_validate(tool_block.input)
            return result
        except ValidationError as exc:
            last_error = exc
            current_user = (
                user
                + f"\n\nYour previous tool call failed schema validation:\n{exc}\n"
                "Correct the issues and call the tool again."
            )

    raise StructuredOutputError(
        f"Failed to get a valid {schema.__name__} after 2 attempts. "
        f"Last error: {last_error}"
    )


def text_call(
    model: str,
    system: str,
    user: str,
    *,
    temperature: float = 0.2,
    max_tokens: int = 1024,
    logger: logging.Logger | None = None,
) -> str:
    """Call the Anthropic API and return the plain text response."""
    client = _get_client()

    response = _create_message(
        client,
        **_build_kwargs(
            model, system,
            [{"role": "user", "content": user}],
            max_tokens, temperature,
            {},
        ),
    )

    if logger:
        logger.info(
            "API call (text): model=%s in=%d out=%d",
            model,
            response.usage.input_tokens,
            response.usage.output_tokens,
        )

    for block in response.content:
        if block.type == "text":
            return block.text

    return ""
