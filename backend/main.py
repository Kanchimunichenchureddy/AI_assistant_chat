from contextlib import asynccontextmanager
import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from db import init_db
from routes.chat import router as chat_router
from routes.conversations import router as conversations_router

load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure MySQL database `llm` and tables exist when server boots
    init_db()
    yield


app = FastAPI(title="Simple Chat Backend", lifespan=lifespan)

# Allow React dev server (ports 5173/5174) to talk to FastAPI (port 8000)
allowed_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]
extra_origin = os.getenv("FRONTEND_ORIGIN", "").strip()
if extra_origin and extra_origin not in allowed_origins:
    allowed_origins.append(extra_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register chat + conversation history routes under /api
app.include_router(chat_router, prefix="/api")
app.include_router(conversations_router, prefix="/api")


@app.get("/health")
def health_check():
    has_key = bool(os.getenv("GEMINI_API_KEY", "").strip())
    return {"status": "ok", "gemini_key_configured": has_key}
