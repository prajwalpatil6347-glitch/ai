import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Download, KeyRound, Lock, ShieldCheck, Unlock } from 'lucide-react';
import api, { downloadBlobResponse, extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';

export default function EncryptionPage() {
  const { addToast } = useToast();
  const [searchParams] = useSearchParams();

  const [docs, setDocs] = useState([]);
  const [selectedId, setSelectedId] = useState(searchParams.get('doc') || '');
  const [selectedDoc, setSelectedDoc] = useState(null);
  const [encHistory, setEncHistory] = useState([]);
  const [password, setPassword] = useState('');
  const [persistDecrypted, setPersistDecrypted] = useState(false);
  const [busy, setBusy] = useState(false);

  const loadDocs = useCallback(async () => {
    const res = await api.get('/documents');
    setDocs(res.data);
    if (!selectedId && res.data.length > 0) {
      setSelectedId(String(res.data[0].id));
    }
  }, [selectedId]);

  useEffect(() => {
    loadDocs();
  }, [loadDocs]);

  const loadEncryptionState = useCallback(async (docId) => {
    if (!docId) return;
    try {
      const [docRes, statusRes] = await Promise.all([
        api.get(`/documents/${docId}`),
        api.get(`/encryption/${docId}/status`),
      ]);
      setSelectedDoc(docRes.data);
      setEncHistory(statusRes.data);
    } catch (err) {
      addToast(extractApiError(err, 'Failed to fetch encryption status.'), 'error');
    }
  }, [addToast]);

  useEffect(() => {
    if (selectedId) loadEncryptionState(selectedId);
  }, [selectedId, loadEncryptionState]);

  const handleEncrypt = async (e) => {
    e.preventDefault();
    if (!selectedId) return;
    setBusy(true);
    try {
      await api.post(`/encryption/${selectedId}/encrypt`, {
        password: password.trim() || null,
      });
      setPassword('');
      addToast('Document encrypted with AES-256-GCM.', 'success');
      await loadDocs();
      await loadEncryptionState(selectedId);
    } catch (err) {
      addToast(extractApiError(err, 'Encryption failed.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleDecrypt = async (e) => {
    e.preventDefault();
    if (!selectedId) return;
    setBusy(true);
    try {
      if (persistDecrypted) {
        const res = await api.post(`/encryption/${selectedId}/decrypt`, {
          password: password.trim() || null,
          persist_decrypted: true,
        });
        addToast(res.data.message, 'success');
        setPassword('');
        await loadDocs();
        await loadEncryptionState(selectedId);
      } else {
        const res = await api.post(
          `/encryption/${selectedId}/decrypt`,
          { password: password.trim() || null, persist_decrypted: false },
          { responseType: 'blob' }
        );
        downloadBlobResponse(res, selectedDoc?.original_filename || 'decrypted_document');
        addToast('Authorized decryption succeeded. Download started.', 'success');
        setPassword('');
      }
    } catch (err) {
      addToast(extractApiError(err, 'Decryption failed. Verify password.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadEncrypted = async () => {
    try {
      const res = await api.get(`/encryption/${selectedId}/download-encrypted`, { responseType: 'blob' });
      downloadBlobResponse(res, `${selectedDoc?.original_filename || 'document'}.enc`);
    } catch (err) {
      addToast(extractApiError(err, 'Unable to download encrypted file.'), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">AES-256 Encryption Center</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Authenticated AES-256-GCM encryption with per-document 256-bit DEKs and PBKDF2-HMAC-SHA256 key wrapping.
          </p>
        </div>
        <select
          value={selectedId}
          onChange={(e) => setSelectedId(e.target.value)}
          className="px-3.5 py-2.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
        >
          <option value="">Select document...</option>
          {docs.map((d) => (
            <option key={d.id} value={d.id}>
              {d.title} {d.is_encrypted ? '🔒 Encrypted' : '🔓 Plaintext'}
            </option>
          ))}
        </select>
      </div>

      {selectedDoc && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-6 space-y-5">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-lg font-bold">{selectedDoc.title}</h2>
                <p className="text-xs text-slate-500">{selectedDoc.original_filename}</p>
              </div>
              <span
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold border ${
                  selectedDoc.is_encrypted
                    ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
                    : 'bg-amber-500/15 text-amber-400 border-amber-500/30'
                }`}
              >
                {selectedDoc.is_encrypted ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
                {selectedDoc.is_encrypted ? 'Encrypted (AES-256-GCM)' : 'Unencrypted'}
              </span>
            </div>

            {!selectedDoc.is_encrypted ? (
              <form onSubmit={handleEncrypt} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold uppercase text-slate-400 mb-1.5">
                    Document Access Password (Recommended, min 6 chars)
                  </label>
                  <div className="relative">
                    <KeyRound className="h-4 w-4 text-slate-400 absolute left-3.5 top-3" />
                    <input
                      type="password"
                      minLength={6}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Leave blank for master-wrapped vault key"
                      className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
                    />
                  </div>
                </div>
                <button
                  type="submit"
                  disabled={busy}
                  className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-sm flex items-center justify-center gap-2 disabled:opacity-50"
                >
                  <Lock className="h-4 w-4" />
                  {busy ? 'Encrypting...' : 'Encrypt Document with AES-256-GCM'}
                </button>
              </form>
            ) : (
              <form onSubmit={handleDecrypt} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold uppercase text-slate-400 mb-1.5">
                    Decryption Password
                  </label>
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Enter document password (if password-protected)"
                    className="w-full px-4 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
                  />
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={persistDecrypted}
                    onChange={(e) => setPersistDecrypted(e.target.checked)}
                  />
                  Restore decrypted file back into vault (enables AI scanning & redaction)
                </label>
                <div className="flex flex-wrap gap-3">
                  <button
                    type="submit"
                    disabled={busy}
                    className="flex-1 py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold text-sm flex items-center justify-center gap-2 disabled:opacity-50"
                  >
                    <Unlock className="h-4 w-4" />
                    {persistDecrypted ? 'Decrypt & Restore' : 'Decrypt & Download'}
                  </button>
                  <button
                    type="button"
                    onClick={handleDownloadEncrypted}
                    className="py-2.5 px-4 rounded-xl border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-sm font-semibold flex items-center gap-2"
                  >
                    <Download className="h-4 w-4" /> Download .enc
                  </button>
                </div>
              </form>
            )}
          </div>

          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-6 space-y-4">
            <h2 className="text-base font-semibold flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-cyan-500" /> Cryptographic Audit Trail
            </h2>
            {encHistory.length === 0 ? (
              <p className="text-xs text-slate-500">No encryption operations recorded for this document yet.</p>
            ) : (
              <div className="space-y-3">
                {encHistory.map((rec) => (
                  <div
                    key={rec.id}
                    className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-cyan-500">{rec.algorithm}</span>
                      <span
                        className={`px-2 py-0.5 rounded-full font-semibold ${
                          rec.is_active ? 'bg-emerald-500/15 text-emerald-400' : 'bg-slate-500/15 text-slate-400'
                        }`}
                      >
                        {rec.is_active ? 'Active' : 'Decrypted'}
                      </span>
                    </div>
                    <p className="text-slate-500">Key Wrap: {rec.key_wrap_method}</p>
                    <p className="text-slate-500">
                      Password Protected: {rec.password_protected ? 'Yes (PBKDF2)' : 'No (Vault Key)'}
                    </p>
                    <p className="text-slate-400">Encrypted: {new Date(rec.created_at).toLocaleString()}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
