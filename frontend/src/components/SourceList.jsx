import React from 'react';

export default function SourceList({ sources }) {
  if (!sources || sources.length === 0) return null;
  const maxScore = Math.max(...sources.map((source) => source.score), 0);

  return (
    <div className="source-list">
      <div className="source-list-title">Sources</div>
      {sources.map((s) => (
        <div key={s.label} className="source-chip">
          <span className="source-label">[{s.label}]</span>
          <span className="source-title">{s.document_title}</span>
          <span className="source-score">
            {maxScore > 0 ? ((s.score / maxScore) * 100).toFixed(0) : 0}% relevance
          </span>
        </div>
      ))}
    </div>
  );
}