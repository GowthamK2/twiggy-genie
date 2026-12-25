
import re

from backend.app.schemas.conversation import StoredMessage

MAX_STORED_TEXT_LENGTH = 24000

REDACTED = "[REDACTED]"

JWT_PATTERN = re.compile(
    r"\beyJ[A-Za-z0-9_-]+\."
    r"[A-Za-z0-9_-]+\."
    r"[A-Za-z0-9_-]+\b"
)

BEARER_PATTERN = re.compile(
    r"\bBearer\s+[A-Za-z0-9._~+/=-]+",
    re.IGNORECASE,
)

API_KEY_PATTERN = re.compile(
    r"\b(?:gsk_[A-Za-z0-9_-]+"
    r"|AIza[A-Za-z0-9_-]{30,}"
    r"|sk-[A-Za-z0-9_-]{20,})\b"
)

CREDENTIAL_PATTERN = re.compile(
    r"(\b(?:password|access_token|refresh_token|"
    r"api_key|jwt_secret_key|authorization)\b"
    r"""["']?\s*[:=]\s*)"""
    r"""(?:"[^"]*"|'[^']*'|[^\s,;}]+)""",
    re.IGNORECASE,
)


def sanitize_text(
    value: str,
    *,
    secrets: tuple[str, ...] = (),
) -> str:
    """Remove known secrets and common credential patterns."""

    text = value

    for secret in sorted(
        secrets,
        key=len,
        reverse=True,
    ):
        if secret:
            text = text.replace(
                secret,
                REDACTED,
            )

    text = JWT_PATTERN.sub(REDACTED, text)

    text = BEARER_PATTERN.sub(
        f"Bearer {REDACTED}",
        text,
    )

    text = API_KEY_PATTERN.sub(
        REDACTED,
        text,
    )

    text = CREDENTIAL_PATTERN.sub(
        lambda match: (
            f"{match.group(1)}{REDACTED}"
        ),
        text,
    )

    return text.strip()


def extract_public_text(
    content: object,
) -> str:
    """Extract visible text without private reasoning."""

    if isinstance(content, str):
        return content.strip()

    if not isinstance(content, list):
        return ""

    parts: list[str] = []

    for block in content:
        if isinstance(block, str):
            parts.append(block)

        elif (
            isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ):
            parts.append(block["text"])

    return "\n".join(parts).strip()


def read_public_message(
    role: str,
    payload: dict,
    *,
    secrets: tuple[str, ...] = (),
) -> str | None:
    """Read only visible human or final AI messages."""

    if role not in {"human", "ai"}:
        return None

    data = payload.get("data", payload)

    if not isinstance(data, dict):
        return None

    if role == "ai":
        if (
            data.get("tool_calls")
            or data.get("invalid_tool_calls")
        ):
            return None

        additional = data.get(
            "additional_kwargs",
            {},
        )

        if isinstance(additional, dict) and (
            additional.get("tool_calls")
            or additional.get("function_call")
        ):
            return None

    text = extract_public_text(
        data.get("content")
    )

    text = sanitize_text(
        text,
        secrets=secrets,
    )

    if not text:
        return None

    return text[:MAX_STORED_TEXT_LENGTH]


def encode_completed_turn(
    user_message: str,
    final_response: str,
    *,
    secrets: tuple[str, ...] = (),
) -> list[StoredMessage]:
    """Serialize one completed conversational turn."""

    human_text = sanitize_text(
        user_message,
        secrets=secrets,
    )

    ai_text = sanitize_text(
        final_response,
        secrets=secrets,
    )

    if not human_text:
        raise ValueError(
            "Human message cannot be empty"
        )

    if not ai_text:
        raise ValueError(
            "Assistant response cannot be empty"
        )

    return [
        StoredMessage(
            role="human",
            payload={
                "type": "human",
                "data": {
                    "content": human_text[
                        :MAX_STORED_TEXT_LENGTH
                    ],
                },
            },
        ),
        StoredMessage(
            role="ai",
            payload={
                "type": "ai",
                "data": {
                    "content": ai_text[
                        :MAX_STORED_TEXT_LENGTH
                    ],
                },
            },
        ),
    ]
