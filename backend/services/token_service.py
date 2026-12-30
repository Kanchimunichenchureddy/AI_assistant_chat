import os
from dotenv import load_dotenv
from schemas import ChatMessage

load_dotenv()

# Default sliding-window limit so long chats don't overflow the model's context
DEFAULT_MAX_CONTEXT_TOKENS = int(os.getenv("MAX_CONTEXT_TOKENS", "4000"))


def get_max_context_tokens() -> int:
    """Read MAX_CONTEXT_TOKENS dynamically from env with a safe fallback."""
    load_dotenv(override=True)
    try:
        return max(100, int(os.getenv("MAX_CONTEXT_TOKENS", "4000")))
    except ValueError:
        return DEFAULT_MAX_CONTEXT_TOKENS


def estimate_tokens(text: str) -> int:
    """
    Rough rule-of-thumb token estimator (~4 characters per token in English).
    Used before calling Gemini to decide which old messages fit in the budget.
    """
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def trim_history_to_context_window(
    system_prompt: str,
    history: list[ChatMessage],
    new_question: str,
    max_tokens: int | None = None,
) -> tuple[list[ChatMessage], int, int]:
    """
    Keep the newest conversation turns that fit inside `max_tokens`.

    Always reserves space for `system_prompt` + `new_question` first,
    then walks backwards from newest -> oldest message until budget is full.

    Returns:
        (kept_history, dropped_count, estimated_input_tokens)
    """
    budget = max_tokens or get_max_context_tokens()

    # 1. Fixed cost: system prompt + current question are never dropped
    used_tokens = estimate_tokens(system_prompt) + estimate_tokens(new_question)

    kept_reversed: list[ChatMessage] = []
    for msg in reversed(history):
        msg_tokens = estimate_tokens(msg.content)
        if used_tokens + msg_tokens > budget:
            break
        used_tokens += msg_tokens
        kept_reversed.append(msg)

    kept_history = list(reversed(kept_reversed))
    dropped_count = len(history) - len(kept_history)
    return kept_history, dropped_count, used_tokens
