import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Eye,
  FileSearch,
  FileUp,
  Scissors,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import api, { downloadBlobResponse, extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';

export default function RedactionPage() {
  const { addToast } = useToast();
  const [searchParams] = useSearchParams();
  const pdfInputRef = useRef(null);

  const [docs, setDocs] = useState([]);
  const [selectedId, setSelectedId] = useState(searchParams.get('doc') || '');
  const [selectedDoc, setSelectedDoc] = useState(null);
  const [entities, setEntities] = useState([]);
  const [selectedEntityIds, setSelectedEntityIds] = useState([]);
  const [selectedCategories, setSelectedCategories] = useState([]);
  const [manualText, setManualText] = useState('');
  const [targetFormat, setTargetFormat] = useState('pdf');
  const [replacementStyle, setReplacementStyle] = useState('black_box');
  const [replacementText, setReplacementText] = useState('[REDACTED]');

  const [textPreview, setTextPreview] = useState(null);
  const [originalPdfUrl, setOriginalPdfUrl] = useState('');
  const [redactedPdfUrl, setRedactedPdfUrl] = useState('');
  const [activePreviewMode, setActivePreviewMode] = useState('none'); // 'none' | 'text' | 'original_pdf' | 'redacted_pdf'
  const [records, setRecords] = useState([]);
  const [protectionSummary, setProtectionSummary] = useState(null);
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState('');

  const revokeUrls = useCallback(() => {
    if (originalPdfUrl) URL.revokeObjectURL(originalPdfUrl);
    if (redactedPdfUrl) URL.revokeObjectURL(redactedPdfUrl);
  }, [originalPdfUrl, redactedPdfUrl]);

  useEffect(() => () => revokeUrls(), [revokeUrls]);

  const loadDocs = useCallback(async (preferredId = null) => {
    const res = await api.get('/documents');
    setDocs(res.data);
    if (preferredId) {
      setSelectedId(String(preferredId));
    } else if (!selectedId && res.data.length > 0) {
      setSelectedId(String(res.data[0].id));
    }
  }, [selectedId]);

  useEffect(() => {
    loadDocs();
  }, [loadDocs]);

  const loadDocData = useCallback(async (docId) => {
    if (!docId) return;
    try {
      const [docRes, scansRes, recRes] = await Promise.all([
        api.get(`/documents/${docId}`),
        api.get(`/documents/${docId}/scans`),
        api.get(`/documents/${docId}/redactions`),
      ]);
      setSelectedDoc(docRes.data);
      const latest = scansRes.data[0];
      const ents = (latest?.entities || []).filter((e) => e.review_status !== 'false_positive');
      setEntities(ents);
      // Default setting: all detected sensitive information selected
      setSelectedEntityIds(ents.map((e) => e.id));
      const cats = Array.from(new Set(ents.map((e) => e.category)));
      setSelectedCategories(cats);
      setRecords(recRes.data);
      if (recRes.data[0]?.verification_details) {
        setProtectionSummary(recRes.data[0].verification_details);
      } else {
        setProtectionSummary(null);
      }
      setTextPreview(null);
      setActivePreviewMode('none');
    } catch (err) {
      addToast(extractApiError(err, 'Failed to load redaction context.'), 'error');
    }
  }, [addToast]);

  useEffect(() => {
    if (selectedId) loadDocData(selectedId);
  }, [selectedId, loadDocData]);

  const availableCategories = useMemo(
    () => Array.from(new Set(entities.map((e) => e.category))),
    [entities]
  );

  const manualTerms = manualText
    .split('\n')
    .map((s) => s.trim())
    .filter(Boolean);

  const toggleEntity = (id) => {
    setSelectedEntityIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const toggleCategory = (cat) => {
    const isCurrentlySelected = selectedCategories.includes(cat);
    const nextCats = isCurrentlySelected
      ? selectedCategories.filter((c) => c !== cat)
      : [...selectedCategories, cat];
    setSelectedCategories(nextCats);

    const catEntityIds = entities.filter((e) => e.category === cat).map((e) => e.id);
    if (isCurrentlySelected) {
      setSelectedEntityIds((prev) => prev.filter((id) => !catEntityIds.includes(id)));
    } else {
      setSelectedEntityIds((prev) => Array.from(new Set([...prev, ...catEntityIds])));
    }
  };

  const handleUploadPdfInStudio = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setBusyLabel('Uploading PDF & Running Automatic AI/OCR Scan...');
    try {
      const formData = new FormData();
      formData.append('file', file);
      const upRes = await api.post('/documents/upload', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      const newDocId = upRes.data.id;
      await api.post(`/documents/${newDocId}/scan`);
      await loadDocs(newDocId);
      await loadDocData(String(newDocId));
      addToast(`Uploaded '${upRes.data.title}' and automatically scanned for sensitive PII.`, 'success');
    } catch (err) {
      addToast(extractApiError(err, 'PDF upload & scan failed.'), 'error');
    } finally {
      setBusy(false);
      setBusyLabel('');
      e.target.value = '';
    }
  };

  const handleRunScanOnly = async () => {
    if (!selectedId) return;
    setBusy(true);
    setBusyLabel('Scanning every page with PyMuPDF, OCR & AI NER...');
    try {
      await api.post(`/documents/${selectedId}/scan`);
      await loadDocData(selectedId);
      addToast('Automatic sensitive information detection complete.', 'success');
    } catch (err) {
      addToast(extractApiError(err, 'Scan failed.'), 'error');
    } finally {
      setBusy(false);
      setBusyLabel('');
    }
  };

  const handleAutoDetectAndHideAll = async () => {
    if (!selectedId) return;
    setBusy(true);
    setBusyLabel('Auto-detecting & permanently redacting all sensitive information...');
    try {
      const res = await api.post(`/documents/${selectedId}/auto-redact`, {
        manual_terms: manualTerms,
        replacement_text: replacementText,
        replacement_style: replacementStyle,
        target_format: targetFormat,
        rescan: entities.length === 0,
      });

      if (res.data.status === 'no_sensitive_data') {
        addToast('No sensitive information detected to redact.', 'info');
      } else {
        setProtectionSummary(res.data.summary);
        addToast(
          `Protected PDF ready! Redacted ${res.data.summary.successfully_redacted}/${res.data.summary.total_detected} items. Verification: ${res.data.summary.verification_status}`,
          res.data.summary.verified_unrecoverable ? 'success' : 'warning'
        );
      }
      await loadDocData(selectedId);
      if (res.data.summary) setProtectionSummary(res.data.summary);
    } catch (err) {
      addToast(extractApiError(err, 'Auto redaction failed.'), 'error');
    } finally {
      setBusy(false);
      setBusyLabel('');
    }
  };

  const handleTextPreview = async () => {
    if (!selectedId) return;
    setBusy(true);
    setBusyLabel('Generating redaction preview...');
    try {
      const res = await api.post(`/documents/${selectedId}/redact/preview`, {
        entity_ids: selectedEntityIds,
        manual_terms: manualTerms,
        target_format: targetFormat,
        replacement_text: replacementText,
        replacement_style: replacementStyle,
      });
      setTextPreview(res.data);
      setActivePreviewMode('text');
    } catch (err) {
      addToast(extractApiError(err, 'Preview failed.'), 'error');
    } finally {
      setBusy(false);
      setBusyLabel('');
    }
  };

  const handleApplySelectedRedaction = async () => {
    if (!selectedId) return;
    setBusy(true);
    setBusyLabel('Applying permanent PDF redactions & verifying output...');
    try {
      const res = await api.post(`/documents/${selectedId}/redact`, {
        entity_ids: selectedEntityIds,
        manual_terms: manualTerms,
        target_format: targetFormat,
        replacement_text: replacementText,
        replacement_style: replacementStyle,
      });
      setProtectionSummary(res.data.verification_details);
      addToast(
        `Permanent redaction applied (${res.data.output_filename}). Verification: ${
          res.data.verified_unrecoverable ? 'PASSED' : 'WARNING'
        }`,
        res.data.verified_unrecoverable ? 'success' : 'warning'
      );
      await loadDocData(selectedId);
    } catch (err) {
      addToast(extractApiError(err, 'Redaction failed.'), 'error');
    } finally {
      setBusy(false);
      setBusyLabel('');
    }
  };

  const handlePreviewOriginalPdf = async () => {
    if (!selectedId) return;
    try {
      const res = await api.get(`/documents/${selectedId}/preview-pdf`, { responseType: 'blob' });
      const blob = new Blob([res.data], { type: 'application/pdf' });
      if (originalPdfUrl) URL.revokeObjectURL(originalPdfUrl);
      const url = URL.createObjectURL(blob);
      setOriginalPdfUrl(url);
      setActivePreviewMode('original_pdf');
    } catch (err) {
      addToast(extractApiError(err, 'Original PDF preview unavailable for this file.'), 'error');
    }
  };

  const handlePreviewRedactedPdf = async (record) => {
    const rec = record || records.find((r) => r.target_format === 'pdf');
    if (!rec) {
      addToast('No redacted PDF generated yet. Click Auto Detect & Hide All first.', 'info');
      return;
    }
    try {
      const res = await api.get(`/documents/${selectedId}/redactions/${rec.id}/preview`, {
        responseType: 'blob',
      });
      const blob = new Blob([res.data], { type: 'application/pdf' });
      if (redactedPdfUrl) URL.revokeObjectURL(redactedPdfUrl);
      const url = URL.createObjectURL(blob);
      setRedactedPdfUrl(url);
      setActivePreviewMode('redacted_pdf');
    } catch (err) {
      addToast(extractApiError(err, 'Unable to preview redacted PDF.'), 'error');
    }
  };

  const handleDownloadRedacted = async (rec) => {
    const target = rec || records[0];
    if (!target) return;
    try {
      const res = await api.get(`/documents/${selectedId}/redactions/${target.id}/download`, {
        responseType: 'blob',
      });
      downloadBlobResponse(res, target.output_filename);
    } catch (err) {
      addToast(extractApiError(err, 'Download failed.'), 'error');
    }
  };

  const latestRecord = records[0] || null;

  return (
    <div className="space-y-6">
      {/* Header & Upload PDF */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Smart Redaction Studio</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            AI + OCR + Regex + Checksum detection with permanent PyMuPDF redaction and unrecoverability verification.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <input
            ref={pdfInputRef}
            type="file"
            accept=".pdf,.docx,.txt,.png,.jpg,.jpeg,.tiff,.bmp,.webp"
            className="hidden"
            onChange={handleUploadPdfInStudio}
          />
          <button
            type="button"
            disabled={busy}
            onClick={() => pdfInputRef.current?.click()}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-sm font-semibold disabled:opacity-50"
          >
            <FileUp className="h-4 w-4" /> Upload PDF
          </button>

          <select
            value={selectedId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="px-3.5 py-2.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-sm max-w-xs"
          >
            <option value="">Select document...</option>
            {docs.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title} ({d.file_type.toUpperCase()})
              </option>
            ))}
          </select>

          <button
            type="button"
            disabled={busy || !selectedId || selectedDoc?.is_encrypted}
            onClick={handleRunScanOnly}
            className="inline-flex items-center gap-2 px-3.5 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-sm font-semibold disabled:opacity-50"
          >
            <FileSearch className="h-4 w-4 text-blue-500" /> Scan PII
          </button>
        </div>
      </div>

      {/* Prominent One-Click Auto Detect & Hide Banner */}
      <div className="rounded-2xl border border-blue-500/35 bg-gradient-to-r from-blue-950/90 via-[#0d1a35] to-slate-900 p-5 text-white flex flex-col md:flex-row md:items-center justify-between gap-4 shadow-lg">
        <div>
          <div className="flex items-center gap-2 text-cyan-400 text-xs font-bold uppercase tracking-wider">
            <Sparkles className="h-4 w-4" /> One-Click AI Privacy Protection
          </div>
          <h2 className="text-lg font-bold mt-1">
            Automatic Detection, Permanent Redaction & Verification
          </h2>
          <p className="text-xs text-slate-300 mt-0.5">
            Finds Aadhaar, PAN, Passport, Voter ID, Driving Licence, GSTIN, Phone, Email, Bank/IFSC/UPI/Cards, Names,
            Addresses & Signatures across all pages and permanently strips underlying PDF text.
          </p>
        </div>
        <button
          type="button"
          disabled={busy || !selectedId || selectedDoc?.is_encrypted}
          onClick={handleAutoDetectAndHideAll}
          className="inline-flex items-center justify-center gap-2 px-5 py-3.5 rounded-xl bg-gradient-to-r from-rose-600 to-orange-600 hover:from-rose-500 hover:to-orange-500 text-white text-sm font-extrabold tracking-wide shadow-lg shadow-rose-600/25 disabled:opacity-50 shrink-0"
        >
          <ShieldCheck className="h-5 w-5" />
          AUTO DETECT & HIDE ALL SENSITIVE INFORMATION
        </button>
      </div>

      {busy && (
        <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-300 flex items-center gap-3">
          <div className="h-4 w-4 rounded-full border-2 border-cyan-400 border-t-transparent animate-spin" />
          <span>{busyLabel || 'Processing...'}</span>
        </div>
      )}

      {/* Protection & Verification Result Card */}
      {protectionSummary && (
        <div
          className={`rounded-2xl border p-5 space-y-3 ${
            protectionSummary.verified_unrecoverable
              ? 'border-emerald-500/35 bg-emerald-500/10'
              : 'border-amber-500/40 bg-amber-500/10'
          }`}
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              {protectionSummary.verified_unrecoverable ? (
                <CheckCircle2 className="h-6 w-6 text-emerald-400 shrink-0" />
              ) : (
                <AlertTriangle className="h-6 w-6 text-amber-400 shrink-0" />
              )}
              <div>
                <h3 className="font-bold text-sm sm:text-base">
                  Document: {protectionSummary.document_name}
                </h3>
                <p className="text-xs text-slate-300">
                  Total detected: <strong>{protectionSummary.total_detected}</strong> • Successfully redacted:{' '}
                  <strong>{protectionSummary.successfully_redacted}</strong> • Pages processed:{' '}
                  <strong>{protectionSummary.pages_processed}</strong> • Verification:{' '}
                  <strong
                    className={
                      protectionSummary.verified_unrecoverable ? 'text-emerald-400' : 'text-amber-300'
                    }
                  >
                    {protectionSummary.verification_status}
                  </strong>
                </p>
              </div>
            </div>
            {latestRecord && (
              <div className="flex flex-wrap gap-2">
                {latestRecord.target_format === 'pdf' && (
                  <button
                    type="button"
                    onClick={() => handlePreviewRedactedPdf(latestRecord)}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-xs font-semibold"
                  >
                    <Eye className="h-3.5 w-3.5" /> Preview Redacted PDF
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => handleDownloadRedacted(latestRecord)}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold"
                >
                  <Download className="h-4 w-4" /> Download Protected PDF
                </button>
              </div>
            )}
          </div>

          {protectionSummary.category_counts && Object.keys(protectionSummary.category_counts).length > 0 && (
            <div className="flex flex-wrap gap-2 pt-1">
              {Object.entries(protectionSummary.category_counts).map(([cat, count]) => (
                <span
                  key={cat}
                  className="px-2.5 py-1 rounded-lg bg-slate-900/80 border border-slate-700 text-xs text-slate-200"
                >
                  {cat}: <strong>{count}</strong>
                </span>
              ))}
            </div>
          )}

          {!protectionSummary.verified_unrecoverable && (
            <p className="text-xs text-amber-300">
              Warning: Some content or scanned page(s) ({(protectionSummary.unscanned_or_failed_pages || []).join(', ') || 'check verification details'}) could not be fully verified. Review the preview before sharing.
            </p>
          )}
        </div>
      )}

      {/* Main Studio Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Left: Detected Table & Controls (7 cols) */}
        <div className="xl:col-span-7 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold">
                Detected Sensitive Information ({selectedEntityIds.length} / {entities.length} selected)
              </h2>
              <p className="text-[11px] text-slate-500">
                Values are masked for security. Checkboxes default to all detected items selected.
              </p>
            </div>
            <div className="flex flex-wrap gap-2 text-xs">
              <button
                type="button"
                onClick={() => {
                  setSelectedEntityIds(entities.map((e) => e.id));
                  setSelectedCategories(availableCategories);
                }}
                className="px-2.5 py-1 rounded-lg bg-cyan-500/15 text-cyan-400 font-semibold hover:bg-cyan-500/25"
              >
                Select All
              </button>
              <button
                type="button"
                onClick={() => {
                  setSelectedEntityIds([]);
                  setSelectedCategories([]);
                }}
                className="px-2.5 py-1 rounded-lg bg-slate-500/15 text-slate-400 font-semibold hover:bg-slate-500/25"
              >
                Clear Selection
              </button>
            </div>
          </div>

          {/* Category Filter Pills */}
          {availableCategories.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {availableCategories.map((cat) => {
                const active = selectedCategories.includes(cat);
                return (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => toggleCategory(cat)}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border transition-colors ${
                      active
                        ? 'bg-blue-600/20 text-cyan-400 border-blue-500/40'
                        : 'bg-slate-100 dark:bg-slate-900 text-slate-500 border-slate-300 dark:border-slate-700'
                    }`}
                  >
                    {cat} ({entities.filter((e) => e.category === cat).length})
                  </button>
                );
              })}
            </div>
          )}

          {/* Masked Detected Entities Table */}
          <div className="max-h-80 overflow-auto border border-slate-200 dark:border-slate-800 rounded-xl">
            {entities.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                <ShieldAlert className="h-8 w-8 mx-auto mb-2 text-slate-500" />
                No scanned entities available yet. Click <strong>Upload PDF</strong>, <strong>Scan PII</strong>, or{' '}
                <strong>AUTO DETECT & HIDE ALL SENSITIVE INFORMATION</strong>.
              </div>
            ) : (
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 dark:bg-slate-900 uppercase text-slate-500 sticky top-0 border-b border-slate-200 dark:border-slate-800">
                  <tr>
                    <th className="px-3 py-2.5 w-8">Sel</th>
                    <th className="px-3 py-2.5">Category</th>
                    <th className="px-3 py-2.5">Detected Value (Masked)</th>
                    <th className="px-3 py-2.5">Page</th>
                    <th className="px-3 py-2.5">Confidence</th>
                    <th className="px-3 py-2.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {entities.map((ent) => {
                    const isChecked = selectedEntityIds.includes(ent.id);
                    return (
                      <tr key={ent.id} className="hover:bg-slate-50 dark:hover:bg-slate-900/50">
                        <td className="px-3 py-2">
                          <input
                            type="checkbox"
                            checked={isChecked}
                            onChange={() => toggleEntity(ent.id)}
                            aria-label={`Select ${ent.category} on page ${ent.page_number}`}
                          />
                        </td>
                        <td className="px-3 py-2 font-semibold text-cyan-500">{ent.category}</td>
                        <td className="px-3 py-2 font-mono">{ent.masked_value}</td>
                        <td className="px-3 py-2">{ent.page_number}</td>
                        <td className="px-3 py-2">
                          {ent.confidence_score !== null && ent.confidence_score !== undefined
                            ? `${Math.round(ent.confidence_score * 100)}%`
                            : 'NER'}
                        </td>
                        <td className="px-3 py-2">
                          <span
                            className={`px-2 py-0.5 rounded-full font-semibold ${
                              ent.review_status === 'redacted'
                                ? 'bg-emerald-500/15 text-emerald-400'
                                : isChecked
                                ? 'bg-blue-500/15 text-blue-400'
                                : 'bg-slate-500/15 text-slate-400'
                            }`}
                          >
                            {ent.review_status === 'redacted'
                              ? 'Redacted'
                              : isChecked
                              ? 'Selected'
                              : 'Skipped'}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>

          {/* Redaction Settings */}
          <div className="space-y-3 pt-1">
            <div>
              <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">
                Custom Sensitive Words / Numbers (one per line)
              </label>
              <textarea
                rows={2}
                value={manualText}
                onChange={(e) => setManualText(e.target.value)}
                placeholder="Add any custom names, numbers, or confidential phrases..."
                className="w-full px-3.5 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs font-mono"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">Replacement Style</label>
                <select
                  value={replacementStyle}
                  onChange={(e) => setReplacementStyle(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs"
                >
                  <option value="black_box">Solid Black Box</option>
                  <option value="redacted_text">[REDACTED] Label</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">Export Format</label>
                <select
                  value={targetFormat}
                  onChange={(e) => setTargetFormat(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs"
                >
                  <option value="pdf">Protected PDF</option>
                  <option value="docx">Protected DOCX</option>
                  <option value="txt">Protected TXT</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold uppercase text-slate-400 mb-1">Custom Label</label>
                <input
                  type="text"
                  disabled={replacementStyle === 'black_box'}
                  value={replacementText}
                  onChange={(e) => setReplacementText(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs disabled:opacity-50"
                />
              </div>
            </div>

            <div className="flex flex-wrap gap-2.5 pt-1">
              <button
                type="button"
                onClick={handleTextPreview}
                disabled={busy || !selectedId}
                className="inline-flex items-center justify-center gap-1.5 py-2.5 px-4 rounded-xl border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 text-xs font-semibold disabled:opacity-50"
              >
                <Eye className="h-4 w-4" /> Preview Text Redaction
              </button>
              <button
                type="button"
                onClick={handleApplySelectedRedaction}
                disabled={busy || !selectedId || (selectedEntityIds.length === 0 && manualTerms.length === 0)}
                className="flex-1 inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-bold disabled:opacity-50"
              >
                <Scissors className="h-4 w-4" /> Redact Selected ({selectedEntityIds.length + manualTerms.length})
              </button>
            </div>
          </div>
        </div>

        {/* Right: PDF Preview & Exports (5 cols) */}
        <div className="xl:col-span-5 space-y-6">
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold">Document Preview</h2>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={!selectedId || selectedDoc?.file_type !== 'pdf'}
                  onClick={handlePreviewOriginalPdf}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-40"
                >
                  Preview Original PDF
                </button>
                <button
                  type="button"
                  disabled={!records.some((r) => r.target_format === 'pdf')}
                  onClick={() => handlePreviewRedactedPdf()}
                  className="px-3 py-1.5 rounded-lg bg-emerald-600/20 text-emerald-400 border border-emerald-500/30 text-xs font-semibold hover:bg-emerald-600/30 disabled:opacity-40"
                >
                  Preview Redacted PDF
                </button>
              </div>
            </div>

            {activePreviewMode === 'original_pdf' && originalPdfUrl ? (
              <iframe
                title="Original PDF Preview"
                src={originalPdfUrl}
                className="w-full h-80 rounded-xl border border-slate-700 bg-slate-950"
              />
            ) : activePreviewMode === 'redacted_pdf' && redactedPdfUrl ? (
              <iframe
                title="Redacted PDF Preview"
                src={redactedPdfUrl}
                className="w-full h-80 rounded-xl border border-emerald-500/40 bg-slate-950"
              />
            ) : activePreviewMode === 'text' && textPreview ? (
              <>
                <p className="text-xs text-cyan-400">
                  {textPreview.terms_count} unique item(s) • ~{textPreview.estimated_replacements} replacement(s)
                </p>
                <pre className="max-h-72 overflow-y-auto p-3.5 rounded-xl bg-slate-950 text-slate-200 border border-slate-800 text-xs font-mono whitespace-pre-wrap">
                  {textPreview.preview_text}
                </pre>
              </>
            ) : (
              <div className="h-52 rounded-xl border border-dashed border-slate-300 dark:border-slate-700 flex items-center justify-center text-xs text-slate-500 text-center p-4">
                Use "Preview Original PDF", "Preview Redacted PDF", or "Preview Text Redaction" to inspect the document safely.
              </div>
            )}
          </div>

          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-3">
            <h2 className="text-base font-semibold flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-500" /> Protected Exports ({records.length})
            </h2>
            {records.length === 0 ? (
              <p className="text-xs text-slate-500">No protected exports created for this document yet.</p>
            ) : (
              <div className="space-y-2.5 max-h-60 overflow-y-auto">
                {records.map((rec) => (
                  <div
                    key={rec.id}
                    className="flex items-center justify-between p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 gap-2"
                  >
                    <div className="min-w-0">
                      <p className="text-xs font-semibold truncate">{rec.output_filename}</p>
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500 mt-0.5">
                        <span>{rec.target_format.toUpperCase()}</span>
                        <span>• {rec.pages_processed || 1} page(s)</span>
                        <span>• {rec.redacted_items_count} hit(s)</span>
                        {rec.verified_unrecoverable ? (
                          <span className="inline-flex items-center gap-1 text-emerald-400 font-semibold">
                            <CheckCircle2 className="h-3 w-3" /> PASSED
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-amber-400 font-semibold">
                            <AlertTriangle className="h-3 w-3" /> WARNING
                          </span>
                        )}
                      </div>
                    </div>
                    <button
                      type="button"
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
