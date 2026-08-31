import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { api, setAuthToken, ApiError } from './client.js';

function mockFetchOnce(status, body) {
  global.fetch = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  });
}

describe('apiClient', () => {
  afterEach(() => {
    setAuthToken(null);
    vi.restoreAllMocks();
  });

  it('sends no Authorization header when no token is set', async () => {
    mockFetchOnce(200, { access_token: 'abc' });
    await api.login('a@b.com', 'pw');
    const headersSent = global.fetch.mock.calls[0][1].headers;
    expect(headersSent['Authorization']).toBeUndefined();
  });

  it('includes Authorization header after setAuthToken is called', async () => {
    setAuthToken('my-jwt-token');
    mockFetchOnce(200, { role: 'admin' });
    await api.me();
    const headersSent = global.fetch.mock.calls[0][1].headers;
    expect(headersSent['Authorization']).toBe('Bearer my-jwt-token');
  });

  it('throws ApiError with the backend detail message on failure', async () => {
    mockFetchOnce(401, { detail: 'Incorrect email or password' });
    await expect(api.login('a@b.com', 'wrong')).rejects.toThrow('Incorrect email or password');
  });

  it('ApiError carries the HTTP status code', async () => {
    mockFetchOnce(403, { detail: 'Forbidden' });
    try {
      await api.listDocuments();
      throw new Error('should have thrown');
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect(err.status).toBe(403);
    }
  });

  it('does not crash on a non-JSON error body', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      json: async () => {
        throw new Error('not json');
      },
    });
    await expect(api.me()).rejects.toThrow();
  });

  it('sends JSON content-type for regular requests, not for form uploads', async () => {
    mockFetchOnce(200, {});
    await api.chat('hello');
    expect(global.fetch.mock.calls[0][1].headers['Content-Type']).toBe('application/json');

    mockFetchOnce(201, {});
    const formData = new FormData();
    await api.uploadDocument(formData);
    expect(global.fetch.mock.calls[0][1].headers['Content-Type']).toBeUndefined();
  });

  it('auditLog builds query params correctly', async () => {
    mockFetchOnce(200, []);
    await api.auditLog({ event_type: 'login_success', limit: 10 });
    const urlCalled = global.fetch.mock.calls[0][0];
    expect(urlCalled).toContain('event_type=login_success');
    expect(urlCalled).toContain('limit=10');
  });
});