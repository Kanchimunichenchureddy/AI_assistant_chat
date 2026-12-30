import os
from urllib.parse import quote_plus
import pymysql
from dotenv import load_dotenv
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from models import Base, Conversation, Message

load_dotenv()

MYSQL_HOST = os.getenv("MYSQL_HOST", "127.0.0.1")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_USER = os.getenv("MYSQL_USER", "root")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "llm")

DATABASE_URL = (
    f"mysql+pymysql://{quote_plus(MYSQL_USER)}:{quote_plus(MYSQL_PASSWORD)}"
    f"@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}?charset=utf8mb4"
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    """Ensure the `llm` database, ORM tables, and token_count column exist."""
    with pymysql.connect(
        host=MYSQL_HOST,
        port=MYSQL_PORT,
        user=MYSQL_USER,
        password=MYSQL_PASSWORD,
        charset="utf8mb4",
        autocommit=True,
    ) as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{MYSQL_DATABASE}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )

    Base.metadata.create_all(bind=engine)

    # Safely add `token_count` if upgrading an existing Step 3 `messages` table
    with engine.begin() as conn:
        exists = conn.execute(
            text(
                """
                SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = :db
                  AND TABLE_NAME = 'messages'
                  AND COLUMN_NAME = 'token_count'
                """
            ),
            {"db": MYSQL_DATABASE},
        ).scalar()
        if not exists:
            conn.execute(text("ALTER TABLE messages ADD COLUMN token_count INT NULL"))


def create_conversation(title: str = "New Chat") -> int:
    """Insert a new Conversation ORM object and return its generated ID."""
    clean_title = (title.strip() or "New Chat")[:60]
    with SessionLocal() as session:
        conv = Conversation(title=clean_title)
        session.add(conv)
        session.commit()
        session.refresh(conv)
        return conv.id


def conversation_exists(conversation_id: int) -> bool:
    """Check whether a Conversation exists by primary key."""
    with SessionLocal() as session:
        return session.get(Conversation, conversation_id) is not None


def list_conversations() -> list[Conversation]:
    """Return all saved conversations, newest first."""
    with SessionLocal() as session:
        stmt = select(Conversation).order_by(
            Conversation.updated_at.desc(), Conversation.id.desc()
        )
        return list(session.scalars(stmt).all())


def get_messages(conversation_id: int, limit: int | None = None) -> list[Message]:
    """Load Message ORM objects for a conversation in chronological order."""
    with SessionLocal() as session:
        if limit is not None:
            stmt = (
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.id.desc())
                .limit(limit)
            )
            recent = list(session.scalars(stmt).all())
            recent.reverse()
            return recent

        stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.id.asc())
        )
        return list(session.scalars(stmt).all())


def save_message(
    conversation_id: int,
    role: str,
    content: str,
    token_count: int | None = None,
) -> int:
    """Insert a Message ORM row (with optional token count) and bump conversation."""
    with SessionLocal() as session:
        msg = Message(
            conversation_id=conversation_id,
            role=role,
            content=content,
            token_count=token_count,
        )
        session.add(msg)

        conv = session.get(Conversation, conversation_id)
        if conv is not None:
            conv.updated_at = func.current_timestamp()

        session.commit()
        session.refresh(msg)
        return msg.id


def get_conversation_total_tokens(conversation_id: int) -> int:
    """Return total stored tokens across all messages in one conversation."""
    with SessionLocal() as session:
        stmt = select(func.coalesce(func.sum(Message.token_count), 0)).where(
            Message.conversation_id == conversation_id
        )
        return int(session.scalar(stmt) or 0)


def delete_conversation(conversation_id: int) -> bool:
    """Delete a Conversation ORM object (cascades to messages)."""
    with SessionLocal() as session:
        conv = session.get(Conversation, conversation_id)
        if conv is None:
            return False
        session.delete(conv)
        session.commit()
        return True
