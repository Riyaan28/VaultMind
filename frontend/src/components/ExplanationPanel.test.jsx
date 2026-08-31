import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import ExplanationPanel from './ExplanationPanel.jsx';
import * as clientModule from '../api/client.js';

describe('ExplanationPanel', () => {
  afterEach(() => vi.restoreAllMocks());

  it('does not call the API until the button is clicked (lazy fetch)', () => {
    const explainSpy = vi.spyOn(clientModule.api, 'explain');
    render(<ExplanationPanel requestId="req-abc" />);
    expect(explainSpy).not.toHaveBeenCalled();
  });

  it('fetches and displays the explanation on click', async () => {
    vi.spyOn(clientModule.api, 'explain').mockResolvedValue({
      overall_summary: 'Answered using 1 authorized document(s).',
      used_sources: [{ summary: 'Used "Remote Work Policy"', detail: 'Relevant and authorized.' }],
      denied_sources: [],
    });

    render(<ExplanationPanel requestId="req-abc" />);
    await userEvent.click(screen.getByText(/Why did I get this answer/));

    expect(await screen.findByText('Answered using 1 authorized document(s).')).toBeInTheDocument();
    expect(screen.getByText('Used "Remote Work Policy"')).toBeInTheDocument();
  });

  it('does not refetch on a second open (caches the first result)', async () => {
    const explainSpy = vi.spyOn(clientModule.api, 'explain').mockResolvedValue({
      overall_summary: 'summary', used_sources: [], denied_sources: [],
    });

    render(<ExplanationPanel requestId="req-abc" />);
    const button = screen.getByText(/Why did I get this answer/);

    await userEvent.click(button); // open (fetch #1)
    await waitFor(() => expect(explainSpy).toHaveBeenCalledTimes(1));
    await userEvent.click(button); // close
    await userEvent.click(button); // reopen -- should NOT refetch

    expect(explainSpy).toHaveBeenCalledTimes(1);
  });

  it('shows an error message if the explain call fails', async () => {
    vi.spyOn(clientModule.api, 'explain').mockRejectedValue(
      Object.assign(new Error('x'), { detail: 'No chat record found for this request_id' })
    );

    render(<ExplanationPanel requestId="req-unknown" />);
    await userEvent.click(screen.getByText(/Why did I get this answer/));

    expect(await screen.findByText('No chat record found for this request_id')).toBeInTheDocument();
  });

  it('displays denied_sources under an "Excluded" section when present', async () => {
    vi.spyOn(clientModule.api, 'explain').mockResolvedValue({
      overall_summary: 'Refused: no authorized documents were found.',
      used_sources: [],
      denied_sources: [{ summary: 'A relevant document was found but excluded', detail: "Role 'intern' is limited to 'public' in department 'hr'; document is 'restricted'" }],
    });

    render(<ExplanationPanel requestId="req-denied" />);
    await userEvent.click(screen.getByText(/Why did I get this answer/));

    expect(await screen.findByText('Excluded (not authorized)')).toBeInTheDocument();
    expect(screen.getByText(/intern.*limited to.*public/)).toBeInTheDocument();
  });
});