import React, { useCallback, useEffect, useState } from 'react';
import { Ban, Copy, Download, Eye, Link2, Share2 } from 'lucide-react';
import api, { downloadBlobResponse, extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';

export default function SharingPage() {
  const { addToast } = useToast();

  const [docs, setDocs] = useState([]);
  const [shares, setShares] = useState([]);
  const [docId, setDocId] = useState('');
  const [recipientEmail, setRecipientEmail] = useState('');
  const [permission, setPermission] = useState('read');
  const [expiresHours, setExpiresHours] = useState(24);
  const [generatedToken, setGeneratedToken] = useState('');

  // Share token verification/viewer panel
  const [accessToken, setAccessToken] = useState('');
  const [sharedView, setSharedView] = useState(null);

  const loadData = useCallback(async () => {
    try {
      const [dRes, sRes] = await Promise.all([api.get('/documents'), api.get('/sharing')]);
      setDocs(dRes.data);
      setShares(sRes.data);
      if (!docId && dRes.data.length > 0) setDocId(String(dRes.data[0].id));
    } catch (err) {
      addToast(extractApiError(err, 'Failed to load sharing data.'), 'error');
    }
  }, [docId, addToast]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleCreateShare = async (e) => {
    e.preventDefault();
    if (!docId) return;
    try {
      const res = await api.post('/sharing', {
        document_id: Number(docId),
        shared_with_email: recipientEmail.trim() || null,
        permission_level: permission,
        expires_in_hours: Number(expiresHours),
      });
      setGeneratedToken(res.data.share_token);
      setRecipientEmail('');
      addToast('Secure share token created.', 'success');
      loadData();
    } catch (err) {
      addToast(extractApiError(err, 'Failed to create share link.'), 'error');
    }
  };

  const handleRevoke = async (shareId) => {
    try {
      await api.post(`/sharing/${shareId}/revoke`);
      addToast('Share access revoked.', 'info');
      loadData();
    } catch (err) {
      addToast(extractApiError(err, 'Revoke failed.'), 'error');
    }
  };

  const handleVerifyAccess = async (e) => {
    e.preventDefault();
    if (!accessToken.trim()) return;
    try {
      const res = await api.get(`/sharing/access/${accessToken.trim()}`);
      setSharedView(res.data);
      addToast('Share access verified.', 'success');
      loadData();
    } catch (err) {
      setSharedView(null);
      addToast(extractApiError(err, 'Share access denied.'), 'error');
    }
  };

  const handleSharedDownload = async () => {
    try {
      const res = await api.get(`/sharing/access/${accessToken.trim()}/download`, { responseType: 'blob' });
      downloadBlobResponse(res, sharedView?.document?.original_filename || 'shared_document');
    } catch (err) {
      addToast(extractApiError(err, 'Download denied.'), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Secure Document Sharing</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Authenticated, expiring, revocable share tokens with read-only or download permissions. No public static URLs.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Create Share */}
        <form
          onSubmit={handleCreateShare}
          className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-6 space-y-4"
        >
          <h2 className="text-base font-semibold flex items-center gap-2">
            <Share2 className="h-4 w-4 text-cyan-500" /> Create Expiring Share Token
          </h2>
          <div>
            <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">Document</label>
            <select
              value={docId}
              onChange={(e) => setDocId(e.target.value)}
              className="w-full px-3 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
            >
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">
              Recipient Email (Optional — leave blank for any authenticated user with token)
            </label>
            <input
              type="email"
              value={recipientEmail}
              onChange={(e) => setRecipientEmail(e.target.value)}
              placeholder="colleague@company.com"
              className="w-full px-3 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">Permission</label>
              <select
                value={permission}
                onChange={(e) => setPermission(e.target.value)}
                className="w-full px-3 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
              >
                <option value="read">Read-Only Preview</option>
                <option value="download">Read & Download</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">Expires In (Hours)</label>
              <input
                type="number"
                min={1}
                max={720}
                value={expiresHours}
                onChange={(e) => setExpiresHours(e.target.value)}
                className="w-full px-3 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
              />
            </div>
          </div>
          <button
            type="submit"
            disabled={!docId}
            className="w-full py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold text-sm disabled:opacity-50"
          >
            Generate Secure Share Token
          </button>

          {generatedToken && (
            <div className="p-3.5 rounded-xl border border-emerald-500/35 bg-emerald-500/10 space-y-2">
              <div className="text-xs font-semibold text-emerald-400">
                Share Token Generated (shown once — copy now):
              </div>
              <div className="flex items-center gap-2">
                <code className="flex-1 text-xs font-mono bg-slate-950 text-emerald-300 px-3 py-2 rounded-lg truncate">
                  {generatedToken}
                </code>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard?.writeText(generatedToken);
                    setAccessToken(generatedToken);
                    addToast('Token copied & loaded into verifier.', 'info');
                  }}
                  className="p-2 rounded-lg bg-emerald-600 text-white"
                  title="Copy Token"
                >
                  <Copy className="h-4 w-4" />
                </button>
              </div>
            </div>
          )}
        </form>

        {/* Verify & Open Shared Document */}
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-6 space-y-4">
          <h2 className="text-base font-semibold flex items-center gap-2">
            <Link2 className="h-4 w-4 text-blue-500" /> Access Shared Document by Token
          </h2>
          <form onSubmit={handleVerifyAccess} className="flex gap-2">
            <input
              type="text"
              value={accessToken}
              onChange={(e) => setAccessToken(e.target.value)}
              placeholder="Paste secure share token..."
              className="flex-1 px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs font-mono"
            />
            <button
              type="submit"
              className="px-4 py-2.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold flex items-center gap-1.5"
            >
              <Eye className="h-4 w-4" /> Verify
            </button>
          </form>

          {sharedView && (
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="font-bold text-sm">{sharedView.document.title}</h3>
                  <p className="text-xs text-slate-500">
                    Permission: <strong className="uppercase">{sharedView.permission_level}</strong> • Expires:{' '}
                    {new Date(sharedView.expires_at).toLocaleString()}
                  </p>
                </div>
                {sharedView.permission_level === 'download' && (
                  <button
                    onClick={handleSharedDownload}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold"
                  >
                    <Download className="h-3.5 w-3.5" /> Download
                  </button>
                )}
              </div>
              <pre className="max-h-44 overflow-y-auto p-3 rounded-lg bg-slate-950 text-slate-200 text-xs font-mono whitespace-pre-wrap">
                {sharedView.document.preview_text}
              </pre>
            </div>
          )}
        </div>
      </div>

      {/* Share Activity & Revocation Table */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800">
          <h2 className="text-base font-semibold">Active & Historical Shares</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 dark:bg-slate-900 uppercase text-slate-500 border-b border-slate-200 dark:border-slate-800">
              <tr>
                <th className="px-4 py-3">Document</th>
                <th className="px-4 py-3">Recipient</th>
                <th className="px-4 py-3">Permission</th>
                <th className="px-4 py-3">Accesses</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {shares.map((s) => (
                <tr key={s.id}>
                  <td className="px-4 py-3 font-semibold">{s.document_title}</td>
                  <td className="px-4 py-3 text-slate-500">{s.shared_with_email || 'Token Bearer (Authenticated)'}</td>
                  <td className="px-4 py-3 uppercase font-semibold">{s.permission_level}</td>
                  <td className="px-4 py-3">{s.access_count}</td>
                  <td className="px-4 py-3">
                    {s.is_revoked ? (
                      <span className="px-2 py-0.5 rounded-full bg-rose-500/15 text-rose-400 font-semibold">Revoked</span>
                    ) : new Date(s.expires_at) < new Date() ? (
                      <span className="px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-400 font-semibold">Expired</span>
                    ) : (
                      <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-400 font-semibold">Active</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {s.is_owner && !s.is_revoked && (
                      <button
                        onClick={() => handleRevoke(s.id)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-rose-500/15 text-rose-400 hover:bg-rose-500/25 font-semibold"
                      >
                        <Ban className="h-3 w-3" /> Revoke
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
