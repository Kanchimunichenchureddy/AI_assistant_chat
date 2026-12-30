from fastapi import APIRouter, HTTPException
from db import (
    conversation_exists,
    delete_conversation,
    get_messages,
    list_conversations,
)
from schemas import ConversationSummary, StoredMessage

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationSummary])
def get_all_conversations():
    """Return all saved conversations for the sidebar."""
    return list_conversations()


@router.get("/{conversation_id}/messages", response_model=list[StoredMessage])
def get_conversation_history(conversation_id: int):
    """Load every saved message in one conversation."""
    if not conversation_exists(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return get_messages(conversation_id)


@router.delete("/{conversation_id}")
def remove_conversation(conversation_id: int):
    """Delete a conversation and all of its messages."""
    deleted = delete_conversation(conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"deleted": True, "conversation_id": conversation_id}
