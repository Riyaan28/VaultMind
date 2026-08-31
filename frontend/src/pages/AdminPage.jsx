import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext.jsx';
import { api } from '../api/client.js';

export default function AdminPage() {
  const { user, logout } = useAuth();
  const [documents, setDocuments] = useState([]);
  const [auditEntries, setAuditEntries] = useState([]);
  const [chainStatus, setChainStatus] = useState(null);
  const [uploadState, setUploadState] = useState({ title: '', department: 'hr', sensitivity: 'internal', file: null });
  const [uploadResult, setUploadResult] = useState(null);
  const [error, setError] = useState(null);

  async function refresh() {
    try {
      const [docs, audit, chain] = await Promise.all([
        api.listDocuments(),
        api.auditLog({ limit: 20 }),
        api.verifyProvenanceChain(),
      ]);
      setDocuments(docs);
      setAuditEntries(audit);
      setChainStatus(chain);
    } catch (err) {
      setError(err.detail || 'Failed to load admin data');
    }
  }

  useEffect(() => { refresh(); }, []);

  async function handleUpload(e) {
    e.preventDefault();
    if (!uploadState.file) return;
    const formData = new FormData();
    formData.append('file', uploadState.file);
    formData.append('title', uploadState.title);
    formData.append('department', uploadState.department);
    formData.append('sensitivity', uploadState.sensitivity);
    formData.append('allowed_user_ids', '');

    try {
      const result = await api.uploadDocument(formData);
      setUploadResult(result);
      setUploadState({ title: '', department: 'hr', sensitivity: 'internal', file: null });
      refresh();
    } catch (err) {
      setError(err.detail || 'Upload failed');
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <strong>SecureContext AI — Admin</strong>
        <div className="user-info">
          <span>{user.email}</span>
          <Link className="link-button" to="/">Back to chat</Link>
          <button className="link-button" onClick={logout}>Sign out</button>
        </div>
      </header>

      <main className="admin-main">
        {error && <div className="error-banner">{error}</div>}

        <section className="admin-section">
          <h2>Provenance chain integrity</h2>
          {chainStatus && (
            <div className={chainStatus.valid ? 'status-ok' : 'status-bad'}>
              {chainStatus.valid ? '✓ Chain valid' : '✗ Chain broken'} — {chainStatus.total_records} record(s)
              {!chainStatus.valid && chainStatus.first_broken_request_id && (
                <span> (first broken: {chainStatus.first_broken_request_id})</span>
              )}
            </div>
          )}
        </section>

        <section className="admin-section">
          <h2>Upload document</h2>
          <form className="upload-form" onSubmit={handleUpload}>
            <input
              type="text" placeholder="Title" required
              value={uploadState.title}
              onChange={(e) => setUploadState((s) => ({ ...s, title: e.target.value }))}
            />
            <select value={uploadState.department} onChange={(e) => setUploadState((s) => ({ ...s, department: e.target.value }))}>
              <option value="hr">HR</option>
              <option value="finance">Finance</option>
              <option value="engineering">Engineering</option>
              <option value="legal">Legal</option>
              <option value="admin">Admin</option>
            </select>
            <select value={uploadState.sensitivity} onChange={(e) => setUploadState((s) => ({ ...s, sensitivity: e.target.value }))}>
              <option value="public">Public</option>
              <option value="internal">Internal</option>
              <option value="confidential">Confidential</option>
              <option value="restricted">Restricted</option>
            </select>
            <input
              type="file" required accept=".txt,.md,.pdf"
              onChange={(e) => setUploadState((s) => ({ ...s, file: e.target.files[0] }))}
            />
            <button type="submit">Upload</button>
          </form>
          {uploadResult && (
            <div className="status-ok">
              Uploaded "{uploadResult.title}" — {uploadResult.chunk_count} chunk(s), hash {uploadResult.content_hash.slice(0, 12)}…
            </div>
          )}
        </section>

        <section className="admin-section">
          <h2>Documents ({documents.length})</h2>
          <table className="data-table">
            <thead><tr><th>Title</th><th>Department</th><th>Sensitivity</th><th>Chunks</th></tr></thead>
            <tbody>
              {documents.map((d) => (
                <tr key={d.id}>
                  <td>{d.title}</td>
                  <td>{d.department}</td>
                  <td>{d.sensitivity}</td>
                  <td>{d.chunk_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="admin-section">
          <h2>Recent audit log</h2>
          <table className="data-table">
            <thead><tr><th>Event</th><th>User</th><th>When</th></tr></thead>
            <tbody>
              {auditEntries.map((e) => (
                <tr key={e.id}>
                  <td>{e.event_type}</td>
                  <td>{e.user_email_snapshot || '—'}</td>
                  <td>{new Date(e.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </main>
    </div>
  );
}