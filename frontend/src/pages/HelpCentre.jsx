import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';

import { endpoints } from '../api/client.js';
import { useAuth } from '../auth/AuthContext.jsx';
import SourceList from '../components/SourceList.jsx';
import { Alert, Spinner } from '../components/ui.jsx';

const POPULAR = [
  'When are pre-existing diseases covered on Lotus Complete Care?',
  'How much tax can I save on health insurance for my parents?',
  'Is engine damage from a flooded road covered?',
  'What travel cover do I need for a Schengen visa?',
  'Can I cancel a policy after buying it?',
  'What documents do I need for a hospital claim?',
];
const CATEGORIES = [
  ['', 'All topics'],
  ['health', 'Health'],
  ['life', 'Term life'],
  ['motor', 'Car'],
  ['travel', 'Travel'],
];

export default function HelpCentre() {
  const { isAuthenticated } = useAuth();
  const [question, setQuestion] = useState('');
  const [category, setCategory] = useState('');
  const [answer, setAnswer] = useState(null);
  const [passages, setPassages] = useState(null);
  const [stats, setStats] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    endpoints
      .kbStats()
      .then(setStats)
      .catch(() => {});
  }, []);

  const search = async (text) => {
    const q = text.trim();
    if (q.length < 3 || busy) return;
    setQuestion(q);
    setBusy(true);
    setError(null);
    setAnswer(null);
    try {
      const [found, ai] = await Promise.all([
        endpoints.kbSearch(q, category),
        isAuthenticated ? endpoints.ask(q, category) : Promise.resolve(null),
      ]);
      setPassages(found.results);
      setAnswer(ai);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="help">
      <h1>Help centre</h1>
      <p className="lead muted">
        Ask anything about cover, waiting periods, exclusions, claims, tax benefits or how InsureHub
        works. Answers come from our policy wordings and guides, with sources.
      </p>
      {stats && (
        <p className="muted help-stats">
          {stats.documents} documents · {stats.chunks} passages ·{' '}
          {stats.retrieval === 'hybrid' ? 'hybrid keyword + semantic search' : 'keyword search'}
        </p>
      )}

      <form
        className="card help-form"
        onSubmit={(e) => {
          e.preventDefault();
          void search(question);
        }}
      >
        <input
          aria-label="Your question"
          placeholder="e.g. Is AYUSH treatment covered?"
          value={question}
          maxLength={500}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <select aria-label="Topic" value={category} onChange={(e) => setCategory(e.target.value)}>
          {CATEGORIES.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <button type="submit" className="btn btn-primary" disabled={busy || question.trim().length < 3}>
          {busy ? 'Searching…' : 'Ask'}
        </button>
      </form>

      <div className="chips-row">
        {POPULAR.map((p) => (
          <button key={p} type="button" className="chip" onClick={() => search(p)}>
            {p}
          </button>
        ))}
      </div>

      <Alert error={error} />
      {busy && <Spinner label="Searching InsureHub's documents…" />}

      {answer && (
        <section className="card help-answer" aria-label="Answer">
          <div className="help-answer-head">
            <h2>Answer</h2>
            <span className={`mode-badge ${answer.mode}`}>
              {answer.mode === 'ai' ? 'AI · Claude, from our documents' : 'Quoted from our documents'}
            </span>
          </div>
          {/* Plain text only: model output is never rendered as HTML. */}
          <p className="help-answer-text">{answer.answer}</p>
          <SourceList sources={answer.sources} />
        </section>
      )}

      {!isAuthenticated && passages && (
        <p className="muted">
          <Link to="/login?next=%2Fhelp">Log in</Link> to get a written answer with citations. Matching
          passages are shown below.
        </p>
      )}

      {passages && (
        <section aria-label="Matching passages">
          <h2 className="help-subhead">Matching passages</h2>
          {passages.length === 0 ? (
            <p className="muted">Nothing in our documents matches that. Try other words or another topic.</p>
          ) : (
            passages.map((p) => (
              <article key={`${p.doc_id}-${p.n}`} className="card passage">
                <h3>
                  {p.title} › {p.section}
                </h3>
                <p>{p.snippet}</p>
                <small className="muted">matched by {p.matched_by.join(' + ')}</small>
              </article>
            ))
          )}
        </section>
      )}
    </div>
  );
}
