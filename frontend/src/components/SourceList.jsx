// Citations for RAG answers: "[n] Document › Section", with the cited passage on demand.
export default function SourceList({ sources, label = 'Sources' }) {
  if (!sources?.length) return null;
  return (
    <div className="sources">
      <span className="sources-label">{label}</span>
      <ol>
        {sources.map((s) => (
          <li key={`${s.n}-${s.doc_id}-${s.section}`}>
            <details>
              <summary>
                <span className="source-n">[{s.n}]</span> {s.title} › {s.section}
              </summary>
              <p>{s.snippet}</p>
            </details>
          </li>
        ))}
      </ol>
    </div>
  );
}
