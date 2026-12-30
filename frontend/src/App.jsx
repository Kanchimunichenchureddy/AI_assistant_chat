import { useState, useRef, useEffect } from "react";
import "./App.css";

const API_BASE = "http://localhost:8000/api";
const DEFAULT_MAX_CONTEXT = 4000;

function roughTokens(text) {
  return text ? Math.max(1, Math.ceil(text.length / 4)) : 0;
}

function estimateWindowPreview(loadedMessages, maxTokens = DEFAULT_MAX_CONTEXT) {
  let windowTokens = 0;
  let kept = 0;
  for (let i = loadedMessages.length - 1; i >= 0; i--) {
    const t = loadedMessages[i].tokens || 0;
    if (windowTokens + t > maxTokens) break;
    windowTokens += t;
    kept++;
  }
  const totalDbTokens = loadedMessages.reduce((sum, m) => sum + (m.tokens || 0), 0);
  return {
    promptTokens: windowTokens,
    totalDbTokens,
    droppedMessages: loadedMessages.length - kept,
  };
}

const INITIAL_STATS = {
  promptTokens: 0,
  completionTokens: 0,
  totalDbTokens: 0,
  maxContextTokens: DEFAULT_MAX_CONTEXT,
  droppedMessages: 0,
};

export default function App() {
  const [conversations, setConversations] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [contextStats, setContextStats] = useState(INITIAL_STATS);

  const bottomRef = useRef(null);

  useEffect(() => {
    fetchConversations();
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function fetchConversations() {
    try {
      const res = await fetch(`${API_BASE}/conversations`);
      if (!res.ok) return;
      const data = await res.json();
      setConversations(data);
    } catch {
      // Ignore sidebar fetch error until user interacts
    }
  }

  async function handleSelectConversation(id) {
    if (loading) return;
    setError("");
    setActiveId(id);

    try {
      const res = await fetch(`${API_BASE}/conversations/${id}/messages`);
      if (!res.ok) throw new Error("Failed to load conversation history");
      const data = await res.json();

      const loaded = data.map((m) => ({
        role: m.role,
        content: m.content,
        tokens: m.token_count ?? roughTokens(m.content),
      }));
      setMessages(loaded);

      const preview = estimateWindowPreview(loaded, contextStats.maxContextTokens);
      setContextStats((prev) => ({
        ...prev,
        promptTokens: preview.promptTokens,
        completionTokens: 0,
        totalDbTokens: preview.totalDbTokens,
        droppedMessages: preview.droppedMessages,
      }));
    } catch (err) {
      setError(err.message);
    }
  }

  function handleNewChat() {
    if (loading) return;
    setActiveId(null);
    setMessages([]);
    setError("");
    setContextStats(INITIAL_STATS);
  }

  async function handleDeleteConversation(e, id) {
    e.stopPropagation();
    if (loading) return;

    try {
      const res = await fetch(`${API_BASE}/conversations/${id}`, {
        method: "DELETE",
      });
      if (!res.ok) throw new Error("Failed to delete conversation");

      if (activeId === id) {
        handleNewChat();
      }
      await fetchConversations();
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleSend(e) {
    e.preventDefault();
    const question = input.trim();
    if (!question || loading) return;

    setMessages((prev) => [
      ...prev,
      { role: "user", content: question, tokens: roughTokens(question) },
      { role: "assistant", content: "", tokens: null },
    ]);
    setInput("");
    setError("");
    setLoading(true);

    try {
      const response = await fetch(`${API_BASE}/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversation_id: activeId,
          message: question,
        }),
      });

      if (!response.ok || !response.body) {
        const errData = await response.json().catch(() => ({}));
        const detail = Array.isArray(errData.detail)
          ? errData.detail.map((item) => item.msg || JSON.stringify(item)).join(", ")
          : errData.detail;
        throw new Error(detail || "Streaming request failed");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let sseBuffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        sseBuffer += decoder.decode(value, { stream: true });
        const events = sseBuffer.split("\n\n");
        sseBuffer = events.pop() || "";

        for (const eventText of events) {
          for (const line of eventText.split("\n")) {
            if (!line.startsWith("data:")) continue;

            const payload = JSON.parse(line.slice(5).trim());
            if (payload.error) {
              throw new Error(payload.error);
            }

            if (payload.conversation_id) {
              setActiveId(payload.conversation_id);
            }

            if (payload.max_context_tokens !== undefined) {
              setContextStats((prev) => ({
                ...prev,
                maxContextTokens: payload.max_context_tokens,
                droppedMessages: payload.dropped_messages || 0,
              }));
            }

            if (payload.text) {
              setMessages((prev) => {
                const updated = [...prev];
                const lastIndex = updated.length - 1;
                const nextContent = updated[lastIndex].content + payload.text;
                updated[lastIndex] = {
                  ...updated[lastIndex],
                  content: nextContent,
                  tokens: roughTokens(nextContent),
                };
                return updated;
              });
            }

            if (payload.usage) {
              setContextStats({
                promptTokens: payload.usage.prompt_tokens,
                completionTokens: payload.usage.completion_tokens,
                totalDbTokens: payload.usage.total_db_tokens ?? 0,
                maxContextTokens: payload.usage.max_context_tokens,
                droppedMessages: payload.usage.dropped_messages || 0,
              });
              setMessages((prev) => {
                const updated = [...prev];
                const lastIndex = updated.length - 1;
                if (updated[lastIndex]?.role === "assistant") {
                  updated[lastIndex] = {
                    ...updated[lastIndex],
                    tokens: payload.usage.completion_tokens,
                  };
                }
                return updated;
              });
            }
          }
        }
      }

      await fetchConversations();
    } catch (err) {
      setError(err.message);
      setMessages((prev) => {
        const last = prev[prev.length - 1];
        if (last && last.role === "assistant" && !last.content) {
          return prev.slice(0, -1);
        }
        return prev;
      });
    } finally {
      setLoading(false);
    }
  }

  const contextPct = Math.min(
    100,
    Math.round((contextStats.promptTokens / contextStats.maxContextTokens) * 100)
  );

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <button className="new-chat-btn" onClick={handleNewChat} disabled={loading}>
          + New Chat
        </button>

        <div className="history-list">
          {conversations.length === 0 ? (
            <p className="history-empty">No saved chats yet.</p>
          ) : (
            conversations.map((conv) => (
              <div
                key={conv.id}
                className={`history-item ${activeId === conv.id ? "active" : ""}`}
                onClick={() => handleSelectConversation(conv.id)}
              >
                <span className="history-title">{conv.title}</span>
                <button
                  className="delete-btn"
                  title="Delete chat"
                  onClick={(e) => handleDeleteConversation(e, conv.id)}
                >
                  ×
                </button>
              </div>
            ))
          )}
        </div>
      </aside>

      <main className="chat-container">
        <header className="chat-header">
          <div>
            <h1>AI Chat (Streaming + MySQL + Sliding Context Window)</h1>
            <div className="context-meter">
              <span>
                Sent to Gemini:{" "}
                <strong>{contextStats.promptTokens.toLocaleString()}</strong> /{" "}
                {contextStats.maxContextTokens.toLocaleString()} tokens (
                {contextPct}%)
              </span>
              <div className="meter-track">
                <div className="meter-fill" style={{ width: `${contextPct}%` }} />
              </div>
              {contextStats.completionTokens > 0 && (
                <span className="stat-pill">
                  Last Reply: {contextStats.completionTokens.toLocaleString()} tokens
                </span>
              )}
              <span className="stat-pill">
                Saved in MySQL: {contextStats.totalDbTokens.toLocaleString()} tokens
              </span>
              {contextStats.droppedMessages > 0 && (
                <span className="trimmed-badge">
                  Trimmed {contextStats.droppedMessages} old msg(s)
                </span>
              )}
            </div>
          </div>
        </header>

        <div className="chat-messages">
          {messages.length === 0 && (
            <p className="empty-text">
              Ask a question below — Gemini receives up to{" "}
              {contextStats.maxContextTokens.toLocaleString()} input tokens while
              MySQL saves the entire conversation history.
            </p>
          )}

          {messages.map((msg, index) => {
            const isStreamingThisBubble =
              loading && index === messages.length - 1 && msg.role === "assistant";
            return (
              <div key={index} className={`message ${msg.role}`}>
                <strong>{msg.role === "user" ? "You" : "AI"}:</strong>
                <p>
                  {msg.content || (isStreamingThisBubble ? "..." : "")}
                  {isStreamingThisBubble && msg.content && (
                    <span className="cursor">|</span>
                  )}
                </p>
                {msg.tokens !== null && msg.tokens > 0 && (
                  <span className="token-tag">{msg.tokens} tokens</span>
                )}
              </div>
            );
          })}

          {error && <div className="error-box">Error: {error}</div>}
          <div ref={bottomRef} />
        </div>

        <form className="chat-form" onSubmit={handleSend}>
          <input
            type="text"
            placeholder="Type your question..."
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={loading}
          />
          <button type="submit" disabled={loading || !input.trim()}>
            {loading ? "Streaming..." : "Send"}
          </button>
        </form>
      </main>
    </div>
  );
}
