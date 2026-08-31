/**
 * Thin fetch wrapper -- every backend call goes through here so auth
 * headers, error handling, and the base URL are defined once. Token
 * is held in memory only (see AuthContext) -- never localStorage.
 */

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

let currentToken = null;

export function setAuthToken(token) {
  currentToken = token;
}

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail || `Request failed with status ${status}`);
    this.status = status;
    this.detail = detail;
  }
}

async function request(path, { method = 'GET', body, isForm = false } = {}) {
  const headers = {};
  if (currentToken) headers['Authorization'] = `Bearer ${currentToken}`;
  if (body && !isForm) headers['Content-Type'] = 'application/json';

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body ? (isForm ? body : JSON.stringify(body)) : undefined,
    });
  } catch (error) {
    throw new ApiError(
      503,
      `Backend unavailable at ${API_BASE_URL}. Start the API server and confirm the backend is reachable.`
    );
  }

  if (!response.ok) {
    let detail = null;
    try {
      detail = (await response.json()).detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, detail || 'Request failed');
  }

  if (response.status === 204) return null;
  return response.json();
}

export const api = {
  login: (email, password) => request('/auth/login', { method: 'POST', body: { email, password } }),
  me: () => request('/auth/me'),
  chat: (query) => request('/chat', { method: 'POST', body: { query } }),
  explain: (requestId) => request(`/chat/${requestId}/explain`),
  policyMe: () => request('/policy/me'),
  listDocuments: () => request('/documents'),
  uploadDocument: (formData) => request('/documents/upload', { method: 'POST', body: formData, isForm: true }),
  verifyProvenanceChain: () => request('/provenance/verify'),
  auditLog: (params = {}) => {
    const qs = new URLSearchParams(params).toString();
    return request(`/audit/log${qs ? `?${qs}` : ''}`);
  },
};