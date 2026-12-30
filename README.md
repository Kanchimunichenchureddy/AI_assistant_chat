# Local AI Chat Assistant

A full-stack local AI chat application built step by step to learn how LLMs, streaming responses (SSE), MySQL ORM persistence, and token/context-window management work end to end.

---

## Features Implemented

- **Live Streaming Responses (SSE):** Streams Google Gemini responses chunk-by-chunk (`:streamGenerateContent?alt=sse`) through FastAPI `StreamingResponse` directly into the React UI using `fetch()` and `response.body.getReader()`.
- **Offline Demo Mode:** Streams simulated word-by-word replies automatically if `GEMINI_API_KEY` is left empty in `backend/.env`.
- **MySQL Persistence with SQLAlchemy ORM:** Automatically initializes the `llm` database and `conversations` / `messages` tables on startup, saving every user prompt and assistant reply.
- **Conversation History Sidebar:** Create new chats (`+ New Chat`), switch between saved conversations, reload past messages after page refresh, and delete conversations (`ON DELETE CASCADE`).
- **Token Counting & Sliding Context Window:**
  - Estimates tokens before sending to Gemini and trims oldest history turns when a conversation approaches `MAX_CONTEXT_TOKENS` (always keeping `SYSTEM_PROMPT` and the current question).
  - Captures real token usage (`usageMetadata`) returned by Gemini, stores `token_count` per message in MySQL, and displays a live **Context Window** meter and per-message token badges in the UI.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | HTML, CSS, JavaScript, React 19, Vite 6, Fetch API (`ReadableStream` / SSE) |
| **Backend** | Python 3.14, FastAPI, Uvicorn, Pydantic, `httpx`, `python-dotenv` |
| **ORM & Database** | SQLAlchemy 2.x ORM, PyMySQL, `cryptography`, MySQL |
| **AI Provider** | Google Gemini REST API (`gemini-3.5-flash-lite` by default) |

---

## Architecture & Request Flow

```text
[React UI (localhost:5173)]
   │  POST /api/chat/stream  { conversation_id, message }
   ▼
[FastAPI Backend (localhost:8000)]
   ├─► 1. Resolve or create `Conversation` in MySQL (SQLAlchemy ORM)
   ├─► 2. Load saved `Message` history & trim to MAX_CONTEXT_TOKENS
   ├─► 3. Save user `Message` to MySQL
   ├─► 4. Stream prompt + history to Google Gemini (`httpx` SSE)
   └─► 5. Forward text chunks live to React & save final AI reply + token_count in MySQL
```

---

## Project Structure

```text
llm/
├── README.md
├── backend/
│   ├── main.py                      # FastAPI app, CORS setup, lifespan DB init, router mounting
│   ├── db.py                        # SQLAlchemy engine, SessionLocal, init_db(), CRUD helpers
│   ├── models.py                    # SQLAlchemy ORM models: Conversation, Message
│   ├── schemas.py                   # Pydantic request/response schemas
│   ├── schema.sql                   # Reference SQL schema for `llm` database
│   ├── requirements.txt             # Python dependencies
│   ├── .env.example                 # Environment variable template
│   ├── routes/
│   │   ├── chat.py                  # POST /api/chat/stream (SSE + context trimming + persistence)
│   │   └── conversations.py         # GET / DELETE endpoints for saved conversations
│   └── services/
│       ├── llm_service.py           # Calls Google Gemini streaming API (or Demo Mode)
│       └── token_service.py         # Token estimation & sliding context-window trimmer
└── frontend/
    ├── index.html                   # App HTML entry
    ├── package.json                 # React & Vite dependencies
    ├── vite.config.js               # Vite dev server config (port 5173)
    └── src/
        ├── main.jsx                 # React root mount
        ├── index.css                # Global base styles
        ├── App.jsx                  # Sidebar + streaming chat UI + context meter
        └── App.css                  # Layout & chat styling
```

---

## Database Schema (`llm`)

1. **`conversations`**
   - `id` (`INT`, Primary Key, Auto Increment)
   - `title` (`VARCHAR(255)`) — first 60 characters of the first prompt
   - `created_at` (`TIMESTAMP`)
   - `updated_at` (`TIMESTAMP`, auto-updated on new messages)

2. **`messages`**
   - `id` (`INT`, Primary Key, Auto Increment)
   - `conversation_id` (`INT`, Foreign Key → `conversations.id` with `ON DELETE CASCADE`)
   - `role` (`ENUM('user', 'assistant')`)
   - `content` (`TEXT`)
   - `token_count` (`INT`, nullable)
   - `created_at` (`TIMESTAMP`)

---

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Returns server status and whether `GEMINI_API_KEY` is configured |
| `POST` | `/api/chat/stream` | Streams AI reply via SSE (`text/event-stream`), trims context, and saves messages |
| `GET` | `/api/conversations` | Lists all saved conversations (newest first) |
| `GET` | `/api/conversations/{id}/messages` | Returns all saved messages for a conversation |
| `DELETE` | `/api/conversations/{id}` | Deletes a conversation and its messages |

Interactive API docs are also available at `http://127.0.0.1:8000/docs` while the backend is running.

---

## Local Setup & Running

### 1. Configure Environment Variables
Copy `backend/.env.example` to `backend/.env` and set your values:

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.5-flash-lite

MAX_CONTEXT_TOKENS=4000

MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=your_mysql_password_here
MYSQL_DATABASE=llm
```

*(Ensure your local MySQL server is running on port `3306`. The `llm` database and tables are created automatically when the backend starts.)*

### 2. Install Dependencies (if setting up fresh)

**Backend:**
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

**Frontend:**
```bash
cd frontend
npm install
```

### 3. Run the Application Locally

Open **two terminals**:

**Terminal 1 — Backend (`http://127.0.0.1:8000`):**
```bash
cd backend
.venv/bin/uvicorn main:app --reload --port 8000
```

**Terminal 2 — Frontend (`http://localhost:5173`):**
```bash
cd frontend
npm run dev
```

Open **`http://localhost:5173/`** in your browser.

---

## Planned Next Steps

- **Voice Assistant:** Microphone speech-to-text input and spoken AI voiceover output.
- **File / Document Upload:** Upload documents, extract text, and inject relevant context into the prompt within the token budget.
# AI_assistant_chat
