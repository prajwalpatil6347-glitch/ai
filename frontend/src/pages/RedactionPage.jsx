import React, { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { CheckCircle2, Download, Eye, Scissors, ShieldCheck } from 'lucide-react';
import api, { downloadBlobResponse, extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';

export default function RedactionPage() {
  const { addToast } = useToast();
  const [searchParams] = useSearchParams();

  const [docs, setDocs] = useState([]);
  const [selectedId, setSelectedId] = useState(searchParams.get('doc') || '');
  const [entities, setEntities] = useState([]);
  const [selectedEntityIds, setSelectedEntityIds] = useState([]);
  const [manualText, setManualText] = useState('');
  const [targetFormat, setTargetFormat] = useState('pdf');
  const [replacementText, setReplacementText] = useState('[REDACTED]');

  const [preview, setPreview] = useState(null);
  const [records, setRecords] = useState([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get('/documents').then((res) => {
      setDocs(res.data);
      if (!selectedId && res.data.length > 0) {
        setSelectedId(String(res.data[0].id));
      }
    });
  }, [selectedId]);

  const loadDocData = useCallback(async (docId) => {
    if (!docId) return;
    try {
      const [scansRes, recRes] = await Promise.all([
        api.get(`/documents/${docId}/scans`),
        api.get(`/documents/${docId}/redactions`),
      ]);
      const latest = scansRes.data[0];
      const ents = (latest?.entities || []).filter((e) => e.review_status !== 'false_positive');
      setEntities(ents);
      setSelectedEntityIds(ents.filter((e) => e.is_selected_for_redaction).map((e) => e.id));
      setRecords(recRes.data);
      setPreview(null);
    } catch (err) {
      addToast(extractApiError(err, 'Failed to load redaction context.'), 'error');
    }
  }, [addToast]);

  useEffect(() => {
    if (selectedId) loadDocData(selectedId);
  }, [selectedId, loadDocData]);

  const manualTerms = manualText
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean);

  const toggleEntity = (id) => {
    setSelectedEntityIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handlePreview = async () => {
    if (!selectedId) return;
    setBusy(true);
    try {
      const res = await api.post(`/documents/${selectedId}/redact/preview`, {
        entity_ids: selectedEntityIds,
        manual_terms: manualTerms,
        target_format: targetFormat,
        replacement_text: replacementText,
      });
      setPreview(res.data);
    } catch (err) {
      addToast(extractApiError(err, 'Preview failed.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleApplyRedaction = async () => {
    if (!selectedId) return;
    setBusy(true);
    try {
      const res = await api.post(`/documents/${selectedId}/redact`, {
        entity_ids: selectedEntityIds,
        manual_terms: manualTerms,
        target_format: targetFormat,
        replacement_text: replacementText,
      });
      addToast(
        `Permanent redaction applied (${res.data.target_format.toUpperCase()}). Unrecoverable check: ${
          res.data.verified_unrecoverable ? 'PASSED' : 'CHECK'
        }`,
        'success'
      );
      await loadDocData(selectedId);
    } catch (err) {
      addToast(extractApiError(err, 'Redaction failed.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleDownloadRedacted = async (rec) => {
    try {
      const res = await api.get(`/documents/${selectedId}/redactions/${rec.id}/download`, {
        responseType: 'blob',
      });
      downloadBlobResponse(res, rec.output_filename);
    } catch (err) {
      addToast(extractApiError(err, 'Download failed.'), 'error');
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Smart Redaction Studio</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Permanently strips sensitive text glyphs and XML runs so redacted values cannot be recovered.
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
              {d.title} ({d.file_type.toUpperCase()})
            </option>
          ))}
        </select>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Selection Controls */}
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">1. Select AI-Detected Entities ({selectedEntityIds.length})</h2>
            <div className="flex gap-2 text-xs">
              <button
                type="button"
                onClick={() => setSelectedEntityIds(entities.map((e) => e.id))}
                className="text-cyan-500 hover:underline"
              >
                Select All
              </button>
              <button
                type="button"
                onClick={() => setSelectedEntityIds([])}
                className="text-slate-400 hover:underline"
              >
                Clear
              </button>
            </div>
          </div>

          <div className="max-h-60 overflow-y-auto space-y-2 border border-slate-200 dark:border-slate-800 rounded-xl p-3">
            {entities.length === 0 ? (
              <p className="text-xs text-slate-500">
                No scanned entities available. Run AI Scan first or add manual terms below.
              </p>
            ) : (
              entities.map((ent) => (
                <label
                  key={ent.id}
                  className="flex items-center justify-between gap-2 p-2 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-900 cursor-pointer text-xs"
                >
                  <span className="flex items-center gap-2.5 min-w-0">
                    <input
                      type="checkbox"
                      checked={selectedEntityIds.includes(ent.id)}
                      onChange={() => toggleEntity(ent.id)}
                      className="rounded border-slate-600"
                    />
                    <span className="font-semibold text-cyan-500">{ent.category}</span>
                    <span className="font-mono truncate">{ent.original_value}</span>
                  </span>
                  <span className="text-slate-500 shrink-0">P{ent.page_number}</span>
                </label>
              ))
            )}
          </div>

          <div>
            <label className="block text-xs font-semibold uppercase text-slate-400 mb-1.5">
              2. Manual Text / Phrases to Redact (one per line)
            </label>
            <textarea
              rows={3}
              value={manualText}
              onChange={(e) => setManualText(e.target.value)}
              placeholder="Enter any exact names, numbers, or confidential phrases..."
              className="w-full px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs font-mono"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">Export Format</label>
              <select
                value={targetFormat}
                onChange={(e) => setTargetFormat(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
              >
                <option value="pdf">Redacted PDF</option>
                <option value="docx">Redacted DOCX</option>
                <option value="txt">Redacted TXT</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">Replacement Marker</label>
              <input
                type="text"
                value={replacementText}
                onChange={(e) => setReplacementText(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm"
              />
            </div>
          </div>

          <div className="flex flex-wrap gap-3 pt-1">
            <button
              type="button"
              onClick={handlePreview}
              disabled={busy || !selectedId}
              className="flex-1 inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-sm font-semibold disabled:opacity-50"
            >
              <Eye className="h-4 w-4" /> Preview Redaction
            </button>
            <button
              type="button"
              onClick={handleApplyRedaction}
              disabled={busy || !selectedId || (selectedEntityIds.length === 0 && manualTerms.length === 0)}
              className="flex-1 inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold disabled:opacity-50"
            >
              <Scissors className="h-4 w-4" /> Apply Permanent Redaction
            </button>
          </div>
        </div>

        {/* Preview & Redacted Exports */}
        <div className="space-y-6">
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-3">
            <h2 className="text-base font-semibold">Redaction Preview</h2>
            {preview ? (
              <>
                <p className="text-xs text-cyan-400">
                  {preview.terms_count} unique sensitive term(s) • ~{preview.estimated_replacements} occurrence(s) will
                  be permanently removed.
                </p>
                <pre className="max-h-72 overflow-y-auto p-3.5 rounded-xl bg-slate-950 text-slate-200 border border-slate-800 text-xs font-mono whitespace-pre-wrap">
                  {preview.preview_text}
                </pre>
              </>
            ) : (
              <p className="text-xs text-slate-500">
                Click "Preview Redaction" to inspect the exact text replacements before generating the sanitized export.
              </p>
            )}
          </div>

          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-3">
            <h2 className="text-base font-semibold flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-500" /> Exported Redacted Files
            </h2>
            {records.length === 0 ? (
              <p className="text-xs text-slate-500">No redacted exports created for this document yet.</p>
            ) : (
              <div className="space-y-2.5">
                {records.map((rec) => (
                  <div
                    key={rec.id}
                    className="flex items-center justify-between p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800"
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-semibold truncate">{rec.output_filename}</p>
                      <div className="flex items-center gap-2 text-[11px] text-slate-500 mt-0.5">
                        <span>{rec.target_format.toUpperCase()}</span>
                        <span>• {rec.redacted_items_count} item(s)</span>
                        {rec.verified_unrecoverable && (
                          <span className="inline-flex items-center gap-1 text-emerald-400 font-semibold">
                            <CheckCircle2 className="h-3 w-3" /> Unrecoverable Verified
                          </span>
                        )}
                      </div>
                    </div>
                    <button
                      onClick={() => handleDownloadRedacted(rec)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold shrink-0"
                    >
                      <Download className="h-3.5 w-3.5" /> Download
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
