import React, { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext.jsx';
import { api } from '../api/client.js';
import ChatMessage from '../components/ChatMessage.jsx';

export default function ChatPage() {
  const { user, logout } = useAuth();
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const bottomRef = useRef(null);

  async function handleSend(e) {
    e.preventDefault();
    const query = input.trim();
    if (!query || sending) return;

    setMessages((prev) => [...prev, { role: 'user', text: query }]);
    setInput('');
    setSending(true);

    try {
      const result = await api.chat(query);
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: result.answer,
          status: result.status,
          sources: result.sources,
          model: result.model,
          requestId: result.provenance?.request_id,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', text: err.detail || 'Something went wrong.', status: 'llm_unavailable', sources: [] },
      ]);
    } finally {
      setSending(false);
      setTimeout(() => bottomRef.current?.scrollIntoView({ behavior: 'smooth' }), 50);
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <strong>SecureContext AI</strong>
        <div className="user-info">
          <span>{user.email}</span>
          <span className="badge">{user.role}</span>
          <span className="badge badge-muted">{user.department}</span>
          {user.role === 'admin' && <Link className="link-button" to="/admin">Admin</Link>}
          <button className="link-button" onClick={logout}>Sign out</button>
        </div>
      </header>

      <main className="chat-main">
        <div className="message-list">
          {messages.length === 0 && (
            <div className="empty-state">Ask a question about company documents you're authorized to access.</div>
          )}
          {messages.map((m, i) => (
            <ChatMessage key={i} message={m} />
          ))}
          {sending && <div className="message message-assistant"><div className="message-bubble muted">Thinking…</div></div>}
          <div ref={bottomRef} />
        </div>

        <form className="chat-input-bar" onSubmit={handleSend}>
          <input
            type="text"
            placeholder="Ask a question…"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={sending}
          />
          <button type="submit" disabled={sending || !input.trim()}>Send</button>
        </form>
      </main>
    </div>
  );
}