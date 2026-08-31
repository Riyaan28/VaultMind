import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AuthProvider, useAuth } from './AuthContext.jsx';
import * as clientModule from '../api/client.js';

function Probe() {
  const { user, login, logout, loading, error } = useAuth();
  return (
    <div>
      <div data-testid="user">{user ? user.email : 'none'}</div>
      <div data-testid="loading">{String(loading)}</div>
      <div data-testid="error">{error || 'none'}</div>
      <button onClick={() => login('test@vaultmind.test', 'pw')}>login</button>
      <button onClick={logout}>logout</button>
    </div>
  );
}

describe('AuthContext', () => {
  afterEach(() => vi.restoreAllMocks());

  it('successful login populates user from /auth/me', async () => {
    vi.spyOn(clientModule.api, 'login').mockResolvedValue({ access_token: 'jwt-123' });
    vi.spyOn(clientModule.api, 'me').mockResolvedValue({ email: 'test@vaultmind.test', role: 'engineer', department: 'engineering' });

    render(<AuthProvider><Probe /></AuthProvider>);
    await userEvent.click(screen.getByText('login'));

    await waitFor(() => expect(screen.getByTestId('user').textContent).toBe('test@vaultmind.test'));
    expect(screen.getByTestId('error').textContent).toBe('none');
  });

  it('failed login sets error and leaves user null', async () => {
    vi.spyOn(clientModule.api, 'login').mockRejectedValue(
      Object.assign(new Error('bad'), { detail: 'Incorrect email or password' })
    );

    render(<AuthProvider><Probe /></AuthProvider>);
    await userEvent.click(screen.getByText('login'));

    await waitFor(() => expect(screen.getByTestId('error').textContent).toBe('Incorrect email or password'));
    expect(screen.getByTestId('user').textContent).toBe('none');
  });

  it('logout clears user state', async () => {
    vi.spyOn(clientModule.api, 'login').mockResolvedValue({ access_token: 'jwt-123' });
    vi.spyOn(clientModule.api, 'me').mockResolvedValue({ email: 'test@vaultmind.test', role: 'engineer', department: 'engineering' });

    render(<AuthProvider><Probe /></AuthProvider>);
    await userEvent.click(screen.getByText('login'));
    await waitFor(() => expect(screen.getByTestId('user').textContent).toBe('test@vaultmind.test'));

    await userEvent.click(screen.getByText('logout'));
    expect(screen.getByTestId('user').textContent).toBe('none');
  });

  it('useAuth throws when used outside AuthProvider', () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
    expect(() => render(<Probe />)).toThrow('useAuth must be used within AuthProvider');
    consoleError.mockRestore();
  });
});