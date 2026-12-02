import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';

import { endpoints } from '../api/client.js';
import { describeError } from '../api/messages.js';
import { useAuth } from '../auth/AuthContext.jsx';
import { formatINR, titleCase } from '../utils/format.js';
import SourceList from './SourceList.jsx';

const SUGGESTIONS = [
  'Compare health plans for my wife and me, both in our 30s',
  'What term cover do I need on a ₹15 lakh salary?',
  'What is zero depreciation in car insurance?',
  'Show my policies and claims',
];
const HISTORY_LIMIT = 20;

function ModeBadge({ mode }) {
  if (!mode) return null;
  return (
    <span className={`mode-badge ${mode}`} title={mode === 'ai' ? 'Answers by Claude' : 'AI is not configured'}>
      {mode === 'ai' ? 'AI · Claude' : 'Basic mode'}
    </span>
  );
}

function QuoteCards({ quotes }) {
  if (!quotes?.length) return null;
  return (
    <div className="chat-cards">
      {quotes.map((q) => (
        <div key={q.quote_id} className="chat-card">
          <strong>{titleCase(q.category)} quote</strong>
          <span className="muted">
            {q.offer_count} plan{q.offer_count === 1 ? '' : 's'}
            {q.best_premium ? ` · from ${formatINR(q.best_premium)}` : ''}
          </span>
          <Link
            className="btn btn-primary btn-sm"
            to={`/quote/${encodeURIComponent(q.category)}?quote=${encodeURIComponent(q.quote_id)}`}
          >
            View plans
          </Link>
        </div>
      ))}
    </div>
  );
}

export default function ChatWidget() {
  const { isAuthenticated, user } = useAuth();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState(null);
  const endRef = useRef(null);

  useEffect(() => {
    if (!open || mode) return;
    endpoints
      .advisorStatus()
      .then((s) => setMode(s.mode))
      .catch(() => setMode('offline'));
  }, [open, mode]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: 'end' });
  }, [messages, busy]);

  // A new user must never see the previous user's conversation.
  useEffect(() => setMessages([]), [user?.email]);

  const send = async (text) => {
    const message = text.trim();
    if (!message || busy) return;
    const history = messages
      .filter((m) => !m.error)
      .slice(-HISTORY_LIMIT)
      .map(({ role, content }) => ({ role, content }));
    setMessages((m) => [...m, { role: 'user', content: message }]);
    setInput('');
    setBusy(true);
    try {
      const res = await endpoints.chat(message, history);
      setMode(res.mode);
      setMessages((m) => [...m, { role: 'assistant', content: res.reply, quotes: res.quotes, sources: res.sources }]);
    } catch (err) {
      setMessages((m) => [...m, { role: 'assistant', content: describeError(err), error: true }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button
        type="button"
        className="chat-fab"
        aria-expanded={open}
        aria-controls="hub-chat"
        onClick={() => setOpen((o) => !o)}
      >
        {open ? '✕' : '💬 Ask Hub'}
      </button>
      {open && (
        <section id="hub-chat" className="chat-panel" aria-label="Hub insurance assistant">
          <header className="chat-header">
            <div>
              <strong>Hub</strong> <span className="muted">insurance assistant</span>
            </div>
            <ModeBadge mode={mode} />
          </header>

          {!isAuthenticated ? (
            <div className="chat-empty">
              <p>Log in to chat with Hub about plans, prices, your policies and claims.</p>
              <Link to="/login" className="btn btn-primary btn-sm" onClick={() => setOpen(false)}>
                Log in
              </Link>
            </div>
          ) : (
            <>
              <div className="chat-log" role="log" aria-live="polite">
                {messages.length === 0 && (
                  <div className="chat-empty">
                    <p>Hi {user?.full_name?.split(' ')[0]}! Ask me anything about insurance. Try:</p>
                    {SUGGESTIONS.map((s) => (
                      <button key={s} type="button" className="chip" onClick={() => send(s)}>
                        {s}
                      </button>
                    ))}
                  </div>
                )}
                {messages.map((m, i) => (
                  // eslint-disable-next-line react/no-array-index-key
                  <div key={i} className={`bubble ${m.role}${m.error ? ' error' : ''}`}>
                    {/* Plain text only (never HTML): model output cannot inject markup. */}
                    <p>{m.content}</p>
                    <QuoteCards quotes={m.quotes} />
                    <SourceList sources={m.sources} />
                  </div>
                ))}
                {busy && <div className="bubble assistant typing">Hub is thinking…</div>}
                <div ref={endRef} />
              </div>
              <form
                className="chat-input"
                onSubmit={(e) => {
                  e.preventDefault();
                  void send(input);
                }}
              >
                <textarea
                  rows={2}
                  maxLength={2000}
                  value={input}
                  placeholder="Ask about plans, prices or claims…"
                  aria-label="Message Hub"
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      void send(input);
                    }
                  }}
                />
                <button type="submit" className="btn btn-primary" disabled={busy || !input.trim()}>
                  Send
                </button>
              </form>
              <p className="chat-note muted">
                Hub can make mistakes. Prices come from live quotes; check plan details before buying.
              </p>
            </>
          )}
        </section>
      )}
    </>
  );
}
