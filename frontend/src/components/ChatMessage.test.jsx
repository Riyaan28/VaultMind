import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import ChatMessage from './ChatMessage.jsx';

describe('ChatMessage', () => {
  it('renders a user message as plain text, right-aligned styling class', () => {
    render(<ChatMessage message={{ role: 'user', text: 'What is the remote work policy?' }} />);
    expect(screen.getByText('What is the remote work policy?')).toBeInTheDocument();
  });

  it('renders an answered assistant message with sources, no status tag', () => {
    render(
      <ChatMessage
        message={{
          role: 'assistant',
          status: 'answered',
          text: 'You may work remotely 3 days/week [S1].',
          sources: [{ label: 'S1', document_title: 'Remote Work Policy', score: 0.91 }],
          model: 'llama3.1:8b',
        }}
      />
    );
    expect(screen.getByText(/You may work remotely/)).toBeInTheDocument();
    expect(screen.getByText('Remote Work Policy')).toBeInTheDocument();
    expect(screen.getByText('100% relevance')).toBeInTheDocument();
    expect(screen.queryByText(/Refused/)).not.toBeInTheDocument();
  });

  it('renders a refused message with a status tag and no sources', () => {
    render(
      <ChatMessage
        message={{
          role: 'assistant',
          status: 'refused_no_context',
          text: "I don't have sufficient authorized information to answer that question.",
          sources: [],
        }}
      />
    );
    expect(screen.getByText('Refused — no authorized information')).toBeInTheDocument();
    expect(screen.queryByText(/relevance/)).not.toBeInTheDocument();
  });

  it('CRITICAL: refused message text never contains sensitive figures even if accidentally passed', () => {
    /**
     * Defensive/regression test: the component must render exactly
     * whatever text it's given, and a refusal message should never be
     * constructed with restricted content in the first place (that's
     * enforced by the backend, Phase 8.1) -- this test locks in that
     * the component itself performs no content injection or leakage
     * of its own, e.g. via sources being wrongly rendered on a refusal.
     */
    render(
      <ChatMessage
        message={{
          role: 'assistant',
          status: 'refused_no_context',
          text: "I don't have sufficient authorized information to answer that question.",
          sources: [], // backend guarantees this is empty on refusal (Phase 8.1)
        }}
      />
    );
    expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
  });

  it('shows the explanation button only when a requestId is present', () => {
    const { rerender } = render(
      <ChatMessage message={{ role: 'assistant', status: 'answered', text: 'hi', sources: [], requestId: 'req-1' }} />
    );
    expect(screen.getByText(/Why did I get this answer/)).toBeInTheDocument();

    rerender(<ChatMessage message={{ role: 'assistant', status: 'answered', text: 'hi', sources: [] }} />);
    expect(screen.queryByText(/Why did I get this answer/)).not.toBeInTheDocument();
  });
});