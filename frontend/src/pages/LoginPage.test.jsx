import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import LoginPage from './LoginPage.jsx';
import { AuthProvider } from '../context/AuthContext.jsx';
import * as clientModule from '../api/client.js';

function renderLogin() {
  return render(<AuthProvider><LoginPage /></AuthProvider>);
}

describe('LoginPage', () => {
  afterEach(() => vi.restoreAllMocks());

  it('renders email and password fields', () => {
    renderLogin();
    expect(screen.getByLabelText('Email')).toBeInTheDocument();
    expect(screen.getByLabelText('Password')).toBeInTheDocument();
  });

  it('submit button is disabled while loading', async () => {
    let resolveLogin;
    vi.spyOn(clientModule.api, 'login').mockReturnValue(new Promise((res) => { resolveLogin = res; }));

    renderLogin();
    await userEvent.type(screen.getByLabelText('Email'), 'a@b.com');
    await userEvent.type(screen.getByLabelText('Password'), 'pw');
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }));

    expect(screen.getByRole('button')).toBeDisabled();
    resolveLogin({ access_token: 'x' });
  });

  it('displays the backend error message on failed login', async () => {
    vi.spyOn(clientModule.api, 'login').mockRejectedValue(
      Object.assign(new Error('x'), { detail: 'Incorrect email or password' })
    );

    renderLogin();
    await userEvent.type(screen.getByLabelText('Email'), 'a@b.com');
    await userEvent.type(screen.getByLabelText('Password'), 'wrong');
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password');
  });

  it('does not submit with empty fields (native HTML validation)', async () => {
    const loginSpy = vi.spyOn(clientModule.api, 'login');
    renderLogin();
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }));
    expect(loginSpy).not.toHaveBeenCalled();
  });
});