import React from 'react';
import SourceList from './SourceList.jsx';
import ExplanationPanel from './ExplanationPanel.jsx';

const STATUS_LABELS = {
  answered: null,
  refused_no_context: 'Refused — no authorized information',
  refused_by_model: 'Refused — insufficient information',
  llm_unavailable: 'AI model unavailable',
};

export default function ChatMessage({ message }) {
  if (message.role === 'user') {
    return (
      <div className="message message-user">
        <div className="message-bubble">{message.text}</div>
      </div>
    );
  }

  const statusLabel = STATUS_LABELS[message.status];

  return (
    <div className="message message-assistant">
      <div className="message-bubble">
        {statusLabel && <div className="status-tag">{statusLabel}</div>}
        <div className="message-text">{message.text}</div>
        <SourceList sources={message.sources} />
        {message.requestId && <ExplanationPanel requestId={message.requestId} />}
        {message.model && <div className="model-tag">model: {message.model}</div>}
      </div>
    </div>
  );
}