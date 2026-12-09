import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Download,
  Edit3,
  Eye,
  FileSearch,
  FolderLock,
  History,
  Lock,
  Scissors,
  Search,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import api, { downloadBlobResponse, extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';
import { ConfirmModal, EmptyState, RiskBadge, SkeletonCard } from '../components/CommonUI';

export default function VaultPage() {
  const { addToast } = useToast();
  const navigate = useNavigate();

  const [docs, setDocs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState('');
  const [fileType, setFileType] = useState('all');
  const [sortBy, setSortBy] = useState('created_at');
  const [sortDir, setSortDir] = useState('desc');

  const [selectedDoc, setSelectedDoc] = useState(null);
  const [renameTarget, setRenameTarget] = useState(null);
  const [newTitle, setNewTitle] = useState('');
  const [deleteTarget, setDeleteTarget] = useState(null);

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.get('/documents', {
        params: { q: q || undefined, file_type: fileType, sort_by: sortBy, sort_dir: sortDir },
      });
      setDocs(res.data);
    } catch (err) {
      addToast(extractApiError(err, 'Failed to fetch vault documents.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [q, fileType, sortBy, sortDir, addToast]);

  useEffect(() => {
    loadDocuments();
  }, [loadDocuments]);

  const openDetails = async (docId) => {
    try {
      const res = await api.get(`/documents/${docId}`);
      setSelectedDoc(res.data);
    } catch (err) {
      addToast(extractApiError(err, 'Unable to load document details.'), 'error');
    }
  };

  const handleRename = async (e) => {
    e.preventDefault();
    if (!renameTarget || !newTitle.trim()) return;
    try {
      await api.patch(`/documents/${renameTarget.id}/rename`, { title: newTitle.trim() });
      addToast('Document renamed successfully.', 'success');
      setRenameTarget(null);
      loadDocuments();
    } catch (err) {
      addToast(extractApiError(err, 'Rename failed.'), 'error');
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    try {
      await api.delete(`/documents/${deleteTarget.id}`);
      addToast(`Deleted '${deleteTarget.title}'.`, 'success');
      if (selectedDoc?.id === deleteTarget.id) setSelectedDoc(null);
      setDeleteTarget(null);
      loadDocuments();
    } catch (err) {
      addToast(extractApiError(err, 'Delete failed.'), 'error');
    }
  };

  const handleDownload = async (doc) => {
    if (doc.is_encrypted) {
      addToast('Document is encrypted. Decrypt it in Encryption Center to download plaintext.', 'warning');
      navigate(`/encryption?doc=${doc.id}`);
      return;
    }
    try {
      const res = await api.get(`/documents/${doc.id}/download`, { responseType: 'blob' });
      downloadBlobResponse(res, doc.original_filename);
    } catch (err) {
      addToast(extractApiError(err, 'Download failed.'), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Secure Document Vault</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Files are stored outside the public web root with version history and AES-256 support.
          </p>
        </div>
        <button
          onClick={() => navigate('/upload')}
          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold"
        >
          <UploadCloud className="h-4 w-4" /> Upload Document
        </button>
      </div>

      {/* Filters */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-4 grid grid-cols-1 sm:grid-cols-4 gap-3">
        <div className="relative sm:col-span-2">
          <Search className="h-4 w-4 text-slate-400 absolute left-3.5 top-3" />
          <input
            type="text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search documents by title or filename..."
            className="w-full pl-10 pr-4 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
          />
        </div>
        <select
          value={fileType}
          onChange={(e) => setFileType(e.target.value)}
          className="px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
        >
          <option value="all">All File Types</option>
          <option value="pdf">PDF</option>
          <option value="docx">DOCX</option>
          <option value="txt">TXT</option>
          <option value="png">PNG</option>
          <option value="jpg">JPG</option>
        </select>
        <div className="flex gap-2">
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="flex-1 px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
          >
            <option value="created_at">Sort: Date</option>
            <option value="title">Sort: Name</option>
            <option value="risk_score">Sort: Risk</option>
            <option value="file_size">Sort: Size</option>
          </select>
          <button
            onClick={() => setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'))}
            className="px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            {sortDir.toUpperCase()}
          </button>
        </div>
      </div>

      {/* Document Table */}
      {loading ? (
        <SkeletonCard rows={5} />
      ) : docs.length === 0 ? (
        <EmptyState
          icon={FolderLock}
          title="No documents found"
          description="Upload your first PDF, DOCX, TXT, or image file to protect it with AI analysis and encryption."
          action={
            <button
              onClick={() => navigate('/upload')}
              className="px-4 py-2 rounded-xl bg-blue-600 text-white text-sm font-semibold"
            >
              Upload Now
            </button>
          }
        />
      ) : (
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 dark:bg-slate-900/90 text-xs uppercase text-slate-500 border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="px-4 py-3.5">Document</th>
                  <th className="px-4 py-3.5">Type / Size</th>
                  <th className="px-4 py-3.5">Protection</th>
                  <th className="px-4 py-3.5">Risk</th>
                  <th className="px-4 py-3.5">Version</th>
                  <th className="px-4 py-3.5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {docs.map((doc) => (
                  <tr key={doc.id} className="hover:bg-slate-50 dark:hover:bg-slate-900/50 transition-colors">
                    <td className="px-4 py-3.5">
                      <div className="font-semibold text-slate-900 dark:text-white">{doc.title}</div>
                      <div className="text-xs text-slate-500">{doc.original_filename}</div>
                    </td>
                    <td className="px-4 py-3.5 text-xs text-slate-500">
                      {doc.file_type.toUpperCase()} • {(doc.file_size / 1024).toFixed(1)} KB
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="flex flex-wrap gap-1.5">
                        {doc.is_encrypted && (
                          <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                            AES-256
                          </span>
                        )}
                        {doc.is_redacted && (
                          <span className="px-2 py-0.5 rounded-full text-[11px] font-semibold bg-blue-500/15 text-blue-400 border border-blue-500/30">
                            Redacted
                          </span>
                        )}
                        {!doc.is_encrypted && !doc.is_redacted && (
                          <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-500/15 text-slate-400">
                            Plaintext
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3.5">
                      <RiskBadge level={doc.risk_level} score={doc.risk_score} />
                    </td>
                    <td className="px-4 py-3.5 text-xs">v{doc.current_version}</td>
                    <td className="px-4 py-3.5">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          onClick={() => openDetails(doc.id)}
                          className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-500 hover:text-cyan-400"
                          title="Details & Version History"
                        >
                          <Eye className="h-4 w-4" />
                        </button>
                        <button
                          onClick={() => navigate(`/scanner?doc=${doc.id}`)}
                          className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-500 hover:text-blue-400"
                          title="AI Privacy Scan"
                        >
                          <FileSearch className="h-4 w-4" />
                        </button>
                        <button
                          onClick={() => navigate(`/redaction?doc=${doc.id}`)}
                          className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-500 hover:text-amber-400"
                          title="Redact"
                        >
                          <Scissors className="h-4 w-4" />
                        </button>
                        <button
                          onClick={() => navigate(`/encryption?doc=${doc.id}`)}
                          className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-500 hover:text-emerald-400"
                          title="Encrypt / Decrypt"
                        >
                          <Lock className="h-4 w-4" />
                        </button>
                        <button
                          onClick={() => handleDownload(doc)}
                          className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-500 hover:text-white"
                          title="Download"
                        >
                          <Download className="h-4 w-4" />
                        </button>
                        <button
                          onClick={() => {
                            setRenameTarget(doc);
                            setNewTitle(doc.title);
                          }}
                          className="p-2 rounded-lg hover:bg-slate-200 dark:hover:bg-slate-800 text-slate-500 hover:text-white"
                          title="Rename"
                        >
                          <Edit3 className="h-4 w-4" />
                        </button>
                        <button
                          onClick={() => setDeleteTarget(doc)}
                          className="p-2 rounded-lg hover:bg-rose-500/15 text-slate-500 hover:text-rose-400"
                          title="Delete"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Details & Version History Modal */}
      {selectedDoc && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 backdrop-blur-sm p-4">
          <div className="w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-2xl border border-slate-700 bg-white dark:bg-[#0c1528] p-6 shadow-2xl space-y-4">
            <div className="flex items-start justify-between">
              <div>
                <h2 className="text-lg font-bold">{selectedDoc.title}</h2>
                <p className="text-xs text-slate-500 font-mono mt-0.5">SHA-256: {selectedDoc.sha256_hash}</p>
              </div>
              <button
                onClick={() => setSelectedDoc(null)}
                className="px-3 py-1 rounded-lg bg-slate-200 dark:bg-slate-800 text-xs font-semibold"
              >
                Close
              </button>
            </div>

            <div>
              <h3 className="text-xs font-semibold uppercase text-slate-400 mb-2 flex items-center gap-1.5">
                <History className="h-3.5 w-3.5" /> Version History
              </h3>
              <div className="space-y-2">
                {selectedDoc.versions?.map((v) => (
                  <div
                    key={v.id}
                    className="flex items-center justify-between text-xs p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800"
                  >
                    <div>
                      <span className="font-bold">v{v.version_number}</span> •{' '}
                      <span className="uppercase font-semibold text-cyan-500">{v.action_type}</span>
                      <p className="text-slate-500 mt-0.5">{v.notes}</p>
                    </div>
                    <span className="text-slate-500">{new Date(v.created_at).toLocaleString()}</span>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <h3 className="text-xs font-semibold uppercase text-slate-400 mb-2">Extracted Text Preview</h3>
              <pre className="p-3 rounded-xl bg-slate-100 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs whitespace-pre-wrap max-h-56 overflow-y-auto">
                {selectedDoc.extracted_text || '(No text extracted)'}
              </pre>
            </div>
          </div>
        </div>
      )}

      {/* Rename Modal */}
      {renameTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4">
          <form
            onSubmit={handleRename}
            className="w-full max-w-md rounded-2xl border border-slate-700 bg-white dark:bg-slate-900 p-6 space-y-4"
          >
            <h3 className="text-lg font-bold">Rename Document</h3>
            <input
              type="text"
              required
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-sm"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRenameTarget(null)}
                className="px-4 py-2 rounded-xl border border-slate-600 text-sm"
              >
                Cancel
              </button>
              <button type="submit" className="px-4 py-2 rounded-xl bg-blue-600 text-white text-sm font-semibold">
                Save Name
              </button>
            </div>
          </form>
        </div>
      )}

      <ConfirmModal
        open={Boolean(deleteTarget)}
        title="Delete Document Permanently"
        message={`Are you sure you want to permanently delete "${deleteTarget?.title}" and all its encrypted/redacted versions?`}
        confirmText="Delete Permanently"
        danger
        onConfirm={handleDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
