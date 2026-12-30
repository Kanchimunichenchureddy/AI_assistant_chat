import asyncio
import json
import os
from collections.abc import AsyncGenerator
import httpx
from dotenv import load_dotenv
from schemas import ChatMessage
from services.token_service import estimate_tokens

load_dotenv()

SYSTEM_PROMPT = "You are a helpful AI assistant. Answer clearly and simply."


def _build_gemini_body(history: list[ChatMessage], new_message: str) -> dict:
    """
    Convert chat history + new question into valid Gemini `contents`.
    Skips blank turns and merges consecutive turns of the same role so Gemini
    never rejects malformed alternating history with 400 INVALID_ARGUMENT.
    """
    contents: list[dict] = []
    all_turns = [*history, ChatMessage(role="user", content=new_message)]

    for msg in all_turns:
        text = msg.content.strip()
        if not text:
            continue
        gemini_role = "model" if msg.role == "assistant" else "user"
        if contents and contents[-1]["role"] == gemini_role:
            contents[-1]["parts"].append({"text": text})
        else:
            contents.append({"role": gemini_role, "parts": [{"text": text}]})

    return {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
    }


async def stream_gemini(
    history: list[ChatMessage], new_message: str
) -> AsyncGenerator[dict, None]:
    """
    Stream Gemini reply chunks and real token usage metadata.
    Yields:
      {"type": "text", "text": "..."}
      {"type": "usage", "prompt_tokens": int, "completion_tokens": int, "total_tokens": int}
    """
    load_dotenv(override=True)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

    # Demo Mode streams word-by-word and estimates tokens when no API key is set
    if not api_key:
        demo_reply = (
            f"[Demo Streaming Mode] You asked: '{new_message}'. "
            "Tokens and context-window trimming are now active in this chat!"
        )
        for word in demo_reply.split(" "):
            yield {"type": "text", "text": word + " "}
            await asyncio.sleep(0.05)

        prompt_tokens = estimate_tokens(SYSTEM_PROMPT) + sum(
            estimate_tokens(m.content) for m in history
        ) + estimate_tokens(new_message)
        completion_tokens = estimate_tokens(demo_reply)
        yield {
            "type": "usage",
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        }
        return

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent"
    body = _build_gemini_body(history, new_message)
    last_usage: dict | None = None

    async with httpx.AsyncClient(timeout=60.0) as client:
        async with client.stream(
            "POST",
            url,
            params={"key": api_key, "alt": "sse"},
            json=body,
        ) as response:
            if response.status_code >= 400:
                error_bytes = await response.aread()
                raise RuntimeError(
                    f"Gemini API error ({response.status_code}): "
                    f"{error_bytes.decode(errors='ignore')}"
                )

            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue

                raw_json = line.removeprefix("data:").strip()
                if not raw_json or raw_json == "[DONE]":
                    continue

                chunk_data = json.loads(raw_json)

                # Gemini attaches real tokenizer counts in usageMetadata
                meta = chunk_data.get("usageMetadata")
                if meta:
                    last_usage = {
                        "type": "usage",
                        "prompt_tokens": meta.get("promptTokenCount", 0),
                        "completion_tokens": meta.get("candidatesTokenCount", 0),
                        "total_tokens": meta.get("totalTokenCount", 0),
                    }

                candidates = chunk_data.get("candidates", [])
                if not candidates:
                    continue

                parts = candidates[0].get("content", {}).get("parts", [])
                text_piece = "".join(part.get("text", "") for part in parts)
                if text_piece:
                    yield {"type": "text", "text": text_piece}

    if last_usage is not None:
        yield last_usage
