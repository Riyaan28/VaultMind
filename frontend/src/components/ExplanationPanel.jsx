import React, { useState } from 'react';
import { api } from '../api/client.js';

/**
 * The "why?" button + on-demand explanation panel, calling
 * GET /chat/{request_id}/explain (Phase 11.2). Fetched lazily, only
 * when clicked -- not on every message, to avoid unnecessary calls.
 */
export default function ExplanationPanel({ requestId }) {
  const [open, setOpen] = useState(false);
  const [explanation, setExplanation] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  async function handleToggle() {
    if (open) {
      setOpen(false);
      return;
    }
    setOpen(true);
    if (explanation) return; // already fetched
    setLoading(true);
    setError(null);
    try {
      const data = await api.explain(requestId);
      setExplanation(data);
    } catch (err) {
      setError(err.detail || 'Could not load explanation');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="explanation-block">
      <button className="link-button explain-button" onClick={handleToggle}>
        {open ? 'Hide explanation' : 'Why did I get this answer?'}
      </button>

      {open && (
        <div className="explanation-panel">
          {loading && <div className="muted">Loading explanation…</div>}
          {error && <div className="error-banner">{error}</div>}
          {explanation && (
            <>
              <p className="explanation-summary">{explanation.overall_summary}</p>

              {explanation.used_sources.length > 0 && (
                <div className="explanation-section">
                  <div className="explanation-section-title">Used</div>
                  {explanation.used_sources.map((s, i) => (
                    <div key={i} className="explanation-entry">
                      <div className="explanation-entry-summary">{s.summary}</div>
                      <div className="explanation-entry-detail">{s.detail}</div>
                    </div>
                  ))}
                </div>
              )}

              {explanation.denied_sources.length > 0 && (
                <div className="explanation-section">
                  <div className="explanation-section-title">Excluded (not authorized)</div>
                  {explanation.denied_sources.map((s, i) => (
                    <div key={i} className="explanation-entry explanation-entry-denied">
                      <div className="explanation-entry-summary">{s.summary}</div>
                      <div className="explanation-entry-detail">{s.detail}</div>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}