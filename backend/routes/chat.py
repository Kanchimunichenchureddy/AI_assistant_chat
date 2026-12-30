import json
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from db import (
    conversation_exists,
    create_conversation,
    get_conversation_total_tokens,
    get_messages,
    save_message,
)
from schemas import ChatMessage, ChatRequest
from services.llm_service import SYSTEM_PROMPT, stream_gemini
from services.token_service import (
    estimate_tokens,
    get_max_context_tokens,
    trim_history_to_context_window,
)

router = APIRouter()


def _sse_event(payload: dict) -> str:
    """Format a Python dictionary into one Server-Sent Event (SSE) line."""
    return f"data: {json.dumps(payload)}\n\n"


def _validate_conversation_id(conversation_id: int | None) -> int | None:
    """Validate an existing conversation ID before calling Gemini."""
    if conversation_id is None:
        return None
    if conversation_id <= 0:
        raise HTTPException(
            status_code=400,
            detail="conversation_id must be a positive integer (or null for a new chat).",
        )
    if not conversation_exists(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conversation_id


def _load_trimmed_history(
    conversation_id: int | None, question: str
) -> tuple[list[ChatMessage], int, int]:
    """
    Load saved turns from MySQL (if continuing a chat) and trim oldest turns
    so the prompt stays inside the token context window.
    """
    if conversation_id is None:
        all_history: list[ChatMessage] = []
    else:
        rows = get_messages(conversation_id)
        all_history = [ChatMessage(role=row.role, content=row.content) for row in rows]

    return trim_history_to_context_window(SYSTEM_PROMPT, all_history, question)


async def _stream_and_save_reply(
    conversation_id: int | None,
    history: list[ChatMessage],
    question: str,
    dropped_count: int,
    estimated_prompt_tokens: int,
):
    """
    Stream Gemini chunks to React. Only creates the conversation / saves the
    user message in MySQL once Gemini accepts the request and sends its first chunk,
    then saves the full assistant reply when finished.
    """
    max_context = get_max_context_tokens()
    reply_parts: list[str] = []
    active_conv_id = conversation_id
    user_saved = False
    usage = {
        "prompt_tokens": estimated_prompt_tokens,
        "completion_tokens": 0,
        "total_tokens": estimated_prompt_tokens,
    }

    try:
        async for event in stream_gemini(history, question):
            if event["type"] == "text":
                # Persist conversation + user message only after Gemini responds cleanly
                if not user_saved:
                    if active_conv_id is None:
                        active_conv_id = create_conversation(title=question)
                    save_message(
                        active_conv_id,
                        "user",
                        question,
                        token_count=estimate_tokens(question),
                    )
                    user_saved = True
                    yield _sse_event(
                        {
                            "conversation_id": active_conv_id,
                            "max_context_tokens": max_context,
                            "dropped_messages": dropped_count,
                        }
                    )

                reply_parts.append(event["text"])
                yield _sse_event({"text": event["text"]})

            elif event["type"] == "usage":
                usage = {
                    "prompt_tokens": event["prompt_tokens"],
                    "completion_tokens": event["completion_tokens"],
                    "total_tokens": event["total_tokens"],
                }

        full_reply = "".join(reply_parts).strip()
        if full_reply and active_conv_id is not None:
            reply_tokens = usage["completion_tokens"] or estimate_tokens(full_reply)
            usage["completion_tokens"] = reply_tokens
            if usage["total_tokens"] == estimated_prompt_tokens:
                usage["total_tokens"] = usage["prompt_tokens"] + reply_tokens
            save_message(
                active_conv_id, "assistant", full_reply, token_count=reply_tokens
            )

        total_db_tokens = (
            get_conversation_total_tokens(active_conv_id)
            if active_conv_id is not None
            else 0
        )

        yield _sse_event(
            {
                "done": True,
                "conversation_id": active_conv_id,
                "usage": {
                    **usage,
                    "max_context_tokens": max_context,
                    "dropped_messages": dropped_count,
                    "total_db_tokens": total_db_tokens,
                },
            }
        )
    except Exception as err:
        yield _sse_event({"error": str(err)})


@router.post("/chat/stream")
async def chat_stream_endpoint(request: ChatRequest) -> StreamingResponse:
    """Validate request -> load context -> stream Gemini -> save cleanly in MySQL."""
    question = request.message.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    conversation_id = _validate_conversation_id(request.conversation_id)
    history, dropped_count, estimated_prompt_tokens = _load_trimmed_history(
        conversation_id, question
    )

    return StreamingResponse(
        _stream_and_save_reply(
            conversation_id,
            history,
            question,
            dropped_count,
            estimated_prompt_tokens,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )
