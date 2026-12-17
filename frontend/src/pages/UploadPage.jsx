import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CheckCircle2, FileSearch, FileUp, Scissors, ShieldCheck, UploadCloud } from 'lucide-react';
import api, { extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';

const ACCEPTED = '.pdf,.docx,.txt,.png,.jpg,.jpeg,.tiff,.bmp,.webp';

export default function UploadPage() {
  const { addToast } = useToast();
  const navigate = useNavigate();

  const [file, setFile] = useState(null);
  const [title, setTitle] = useState('');
  const [autoProtect, setAutoProtect] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadedDoc, setUploadedDoc] = useState(null);
  const [error, setError] = useState('');

  const handleFileChange = (f) => {
    setError('');
    setUploadedDoc(null);
    if (!f) return;
    if (f.size > 25 * 1024 * 1024) {
      setError('File exceeds maximum 25 MB limit.');
      return;
    }
    setFile(f);
    if (!title) {
      setTitle(f.name.replace(/\.[^/.]+$/, ''));
    }
  };

  const handleUpload = async (e) => {
    e.preventDefault();
    if (!file) {
      setError('Please select a file to upload.');
      return;
    }
    setUploading(true);
    setError('');
    try {
      const formData = new FormData();
      formData.append('file', file);
      if (title.trim()) formData.append('title', title.trim());
      const res = await api.post('/documents/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      const doc = res.data;
      setUploadedDoc(doc);

      if (autoProtect) {
        addToast('Uploaded! Running automatic AI PII detection & permanent redaction...', 'info');
        await api.post(`/documents/${doc.id}/auto-redact`, {
          replacement_style: 'black_box',
          target_format: 'pdf',
          rescan: true,
        });
        navigate(`/redaction?doc=${doc.id}`);
        return;
      }

      addToast('Document uploaded and validated successfully.', 'success');
    } catch (err) {
      setError(extractApiError(err, 'Upload failed.'));
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Upload Document</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Supported formats: PDF, DOCX, TXT, PNG, JPG, TIFF, BMP, WEBP (max 25 MB). Magic-byte validation enforced.
        </p>
      </div>

      <form
        onSubmit={handleUpload}
        className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-6 space-y-5"
      >
        {error && (
          <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-4 py-3 text-sm text-rose-400">
            {error}
          </div>
        )}

        <label
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            handleFileChange(e.dataTransfer.files?.[0]);
          }}
          className="flex flex-col items-center justify-center border-2 border-dashed border-slate-300 dark:border-slate-700 hover:border-cyan-500 rounded-2xl p-10 cursor-pointer transition-colors bg-slate-50/50 dark:bg-slate-900/40"
        >
          <UploadCloud className="h-12 w-12 text-cyan-500 mb-3" />
          <p className="text-sm font-semibold">
            {file ? file.name : 'Drag & drop a document here, or click to browse'}
          </p>
          <p className="text-xs text-slate-500 mt-1">
            {file ? `${(file.size / 1024).toFixed(1)} KB selected` : 'PDF, DOCX, TXT, and OCR-supported images'}
          </p>
          <input
            type="file"
            accept={ACCEPTED}
            className="hidden"
            onChange={(e) => handleFileChange(e.target.files?.[0])}
          />
        </label>

        <div>
          <label className="block text-xs font-semibold uppercase text-slate-500 mb-1.5">
            Document Title (Optional)
          </label>
          <input
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g., Q4 Employee Onboarding Packet"
            className="w-full px-4 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
          />
        </div>

        <label className="flex items-center gap-2.5 text-xs text-slate-600 dark:text-slate-300 cursor-pointer">
          <input
            type="checkbox"
            checked={autoProtect}
            onChange={(e) => setAutoProtect(e.target.checked)}
          />
          Automatically detect & hide all sensitive information immediately after upload
        </label>

        <button
          type="submit"
          disabled={uploading || !file}
          className="w-full py-3 rounded-xl bg-gradient-to-r from-blue-600 to-cyan-600 hover:from-blue-500 hover:to-cyan-500 text-white font-semibold text-sm flex items-center justify-center gap-2 disabled:opacity-50"
        >
          <FileUp className="h-4 w-4" />
          {uploading
            ? autoProtect
              ? 'Uploading & Auto-Redacting...'
              : 'Validating & Uploading...'
            : autoProtect
            ? 'Upload & Auto-Protect PDF'
            : 'Upload to Secure Vault'}
        </button>
      </form>

      {uploadedDoc && (
        <div className="rounded-2xl border border-emerald-500/35 bg-emerald-500/10 p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <CheckCircle2 className="h-6 w-6 text-emerald-400 shrink-0 mt-0.5" />
            <div>
              <h3 className="font-semibold text-emerald-300">Uploaded: {uploadedDoc.title}</h3>
              <p className="text-xs text-slate-300 mt-0.5">
                SHA-256 verified • {uploadedDoc.page_count} page(s) • Stored securely outside web root
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => navigate(`/redaction?doc=${uploadedDoc.id}`)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-xs font-semibold"
            >
              <Scissors className="h-4 w-4" /> Auto-Redact Studio
            </button>
            <button
              onClick={() => navigate(`/scanner?doc=${uploadedDoc.id}`)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold"
            >
              <FileSearch className="h-4 w-4" /> Scan PII & Risk
            </button>
            <button
              onClick={() => navigate(`/encryption?doc=${uploadedDoc.id}`)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-xs font-semibold"
            >
              <ShieldCheck className="h-4 w-4" /> Encrypt
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
