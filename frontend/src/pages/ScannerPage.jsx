import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  Check,
  FileSearch,
  Info,
  Plus,
  Scissors,
  ShieldAlert,
  X,
} from 'lucide-react';
import api, { extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';
import { EmptyState, RiskBadge, SkeletonCard } from '../components/CommonUI';

const CAT_HIGHLIGHT = {
  AADHAAR: 'bg-rose-500/25 text-rose-200 border-b-2 border-rose-500',
  PAN: 'bg-orange-500/25 text-orange-200 border-b-2 border-orange-500',
  SSN: 'bg-rose-500/25 text-rose-200 border-b-2 border-rose-500',
  CARD_NUMBER: 'bg-rose-500/25 text-rose-200 border-b-2 border-rose-500',
  BANK_ACCOUNT: 'bg-rose-500/25 text-rose-200 border-b-2 border-rose-500',
  EMAIL: 'bg-amber-500/25 text-amber-200 border-b-2 border-amber-500',
  PHONE: 'bg-amber-500/25 text-amber-200 border-b-2 border-amber-500',
  PERSON: 'bg-cyan-500/25 text-cyan-200 border-b-2 border-cyan-500',
  ADDRESS: 'bg-purple-500/25 text-purple-200 border-b-2 border-purple-500',
  CONFIDENTIAL_KEYWORD: 'bg-fuchsia-500/25 text-fuchsia-200 border-b-2 border-fuchsia-500',
};

function HighlightedDocumentText({ text, entities }) {
  if (!text) return <p className="text-sm text-slate-500">No text extracted.</p>;
  const active = (entities || []).filter((e) => e.review_status !== 'false_positive' && e.original_value);
  if (active.length === 0) {
    return <pre className="whitespace-pre-wrap text-xs leading-relaxed font-mono">{text}</pre>;
  }

  // Highlight matched strings safely
  const terms = Array.from(new Set(active.map((e) => e.original_value))).sort((a, b) => b.length - a.length);
  const categoryByTerm = {};
  active.forEach((e) => {
    categoryByTerm[e.original_value] = e.category;
  });
  const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const regex = new RegExp(`(${escaped.join('|')})`, 'g');
  const parts = text.split(regex);

  return (
    <pre className="whitespace-pre-wrap text-xs leading-relaxed font-mono">
      {parts.map((part, idx) => {
        const cat = categoryByTerm[part];
        if (!cat) return <React.Fragment key={idx}>{part}</React.Fragment>;
        const cls = CAT_HIGHLIGHT[cat] || 'bg-blue-500/25 text-blue-200 border-b-2 border-blue-500';
        return (
          <mark key={idx} className={`px-1 rounded ${cls}`} title={`Category: ${cat}`}>
            {part}
          </mark>
        );
      })}
    </pre>
  );
}

export default function ScannerPage() {
  const { addToast } = useToast();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [docs, setDocs] = useState([]);
  const [selectedId, setSelectedId] = useState(searchParams.get('doc') || '');
  const [docDetail, setDocDetail] = useState(null);
  const [latestScan, setLatestScan] = useState(null);
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);

  const [manualCategory, setManualCategory] = useState('CUSTOM_PII');
  const [manualValue, setManualValue] = useState('');

  const loadDocs = useCallback(async () => {
    try {
      const res = await api.get('/documents');
      setDocs(res.data);
      if (!selectedId && res.data.length > 0) {
        setSelectedId(String(res.data[0].id));
      }
    } catch (err) {
      addToast(extractApiError(err, 'Failed to load documents.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [selectedId, addToast]);

  useEffect(() => {
    loadDocs();
  }, [loadDocs]);

  const loadScanData = useCallback(async (docId) => {
    if (!docId) return;
    try {
      const [detailRes, scansRes] = await Promise.all([
        api.get(`/documents/${docId}`),
        api.get(`/documents/${docId}/scans`),
      ]);
      setDocDetail(detailRes.data);
      setLatestScan(scansRes.data[0] || null);
    } catch (err) {
      addToast(extractApiError(err, 'Failed to load scan details.'), 'error');
    }
  }, [addToast]);

  useEffect(() => {
    if (selectedId) loadScanData(selectedId);
  }, [selectedId, loadScanData]);

  const handleRunScan = async () => {
    if (!selectedId) return;
    setScanning(true);
    try {
      const res = await api.post(`/documents/${selectedId}/scan`);
      setLatestScan(res.data);
      await loadScanData(selectedId);
      addToast(`AI Scan complete: Risk ${res.data.risk_level} (${res.data.risk_score}/100)`, 'success');
    } catch (err) {
      addToast(extractApiError(err, 'Scan failed.'), 'error');
    } finally {
      setScanning(false);
    }
  };

  const handleEntityReview = async (entityId, review_status, is_selected_for_redaction) => {
    try {
      await api.patch(`/documents/${selectedId}/entities/${entityId}`, {
        review_status,
        is_selected_for_redaction,
      });
      await loadScanData(selectedId);
      addToast('Entity review updated & risk score recalculated.', 'info');
    } catch (err) {
      addToast(extractApiError(err, 'Failed to update entity.'), 'error');
    }
  };

  const handleAddManualEntity = async (e) => {
    e.preventDefault();
    if (!manualValue.trim() || !selectedId) return;
    try {
      await api.post(`/documents/${selectedId}/entities`, {
        category: manualCategory,
        original_value: manualValue.trim(),
      });
      setManualValue('');
      await loadScanData(selectedId);
      addToast('Manual sensitive entity added.', 'success');
    } catch (err) {
      addToast(extractApiError(err, 'Failed to add manual entity.'), 'error');
    }
  };

  if (loading) return <SkeletonCard rows={6} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">AI Document Scanner & Privacy Risk Engine</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            NLP + pattern detection for PII, confidential sections, and explainable 0–100 risk scoring.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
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
          <button
            onClick={handleRunScan}
            disabled={!selectedId || scanning || docDetail?.is_encrypted}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-sm font-semibold disabled:opacity-50"
          >
            <FileSearch className="h-4 w-4" />
            {scanning ? 'Scanning Document...' : 'Run AI Privacy Scan'}
          </button>
          {latestScan && (
            <button
              onClick={() => navigate(`/redaction?doc=${selectedId}`)}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-amber-600 hover:bg-amber-500 text-white text-sm font-semibold"
            >
              <Scissors className="h-4 w-4" /> Proceed to Redaction
            </button>
          )}
        </div>
      </div>

      {/* Honest Accuracy Disclaimer */}
      <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 flex items-start gap-3 text-xs text-amber-700 dark:text-amber-300">
        <Info className="h-4 w-4 shrink-0 mt-0.5" />
        <span>
          <strong>Accuracy Notice:</strong> Automated NLP & pattern detection assists privacy review and is{' '}
          <strong>not 100% accurate</strong>. Always review highlighted items below, mark false positives, or add missed
          sensitive values manually before redacting.
        </span>
      </div>

      {docDetail?.is_encrypted && (
        <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-4 py-3 text-sm text-rose-400">
          This document is AES-256 encrypted at rest. Decrypt it in Encryption Center before running AI analysis.
        </div>
      )}

      {!latestScan ? (
        <EmptyState
          icon={ShieldAlert}
          title="No scan results yet"
          description="Select an unencrypted document above and click 'Run AI Privacy Scan' to detect PII and compute a risk report."
        />
      ) : (
        <>
          {/* Risk Overview & Explainable Formula */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase text-slate-400">Privacy Risk Score</span>
                <RiskBadge level={latestScan.risk_level} />
              </div>
              <div className="flex items-baseline gap-2">
                <span className="text-4xl font-extrabold">{latestScan.risk_score}</span>
                <span className="text-sm text-slate-500">/ 100</span>
              </div>
              <div className="w-full h-2.5 rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                <div
                  className={`h-full transition-all ${
                    latestScan.risk_score >= 75
                      ? 'bg-rose-500'
                      : latestScan.risk_score >= 50
                      ? 'bg-orange-500'
                      : latestScan.risk_score >= 25
                      ? 'bg-amber-500'
                      : 'bg-emerald-500'
                  }`}
                  style={{ width: `${latestScan.risk_score}%` }}
                />
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400">{latestScan.report_summary}</p>
              <p className="text-[11px] text-slate-400">Engine: {latestScan.scan_engine}</p>
            </div>

            <div className="lg:col-span-2 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-3">
              <h2 className="text-sm font-bold uppercase tracking-wider text-slate-400">
                Transparent Score Calculation & Recommendations
              </h2>
              <p className="text-xs font-mono bg-slate-100 dark:bg-slate-900 p-2.5 rounded-xl border border-slate-200 dark:border-slate-800">
                {latestScan.score_breakdown?.formula}
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900">
                  <div className="text-slate-500">Category Points</div>
                  <div className="font-bold text-sm">+{latestScan.score_breakdown?.base_category_points ?? 0}</div>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900">
                  <div className="text-slate-500">Multi-PII Combo</div>
                  <div className="font-bold text-sm">+{latestScan.score_breakdown?.combination_exposure_points ?? 0}</div>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900">
                  <div className="text-slate-500">Confidential Sec.</div>
                  <div className="font-bold text-sm">+{latestScan.score_breakdown?.confidential_sections_points ?? 0}</div>
                </div>
                <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900">
                  <div className="text-slate-500">Unencrypted Risk</div>
                  <div className="font-bold text-sm">+{latestScan.score_breakdown?.unencrypted_exposure_points ?? 0}</div>
                </div>
              </div>
              <div className="space-y-1">
                {latestScan.recommendations?.map((rec, i) => (
                  <div key={i} className="flex items-start gap-2 text-xs text-slate-600 dark:text-slate-300">
                    <AlertTriangle className="h-3.5 w-3.5 text-amber-400 shrink-0 mt-0.5" />
                    <span>{rec}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Highlighted Document Preview + Manual Annotation */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-3">
              <h2 className="text-base font-semibold">Highlighted Document Content</h2>
              <div className="max-h-96 overflow-y-auto rounded-xl bg-slate-950 text-slate-200 p-4 border border-slate-800">
                <HighlightedDocumentText text={docDetail?.extracted_text} entities={latestScan.entities} />
              </div>
            </div>

            {/* Manual Entity Addition & Confidential Sections */}
            <div className="space-y-6">
              <form
                onSubmit={handleAddManualEntity}
                className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-3"
              >
                <h2 className="text-base font-semibold">Add Missed Sensitive Item Manually</h2>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <input
                    type="text"
                    value={manualCategory}
                    onChange={(e) => setManualCategory(e.target.value)}
                    placeholder="Category"
                    className="px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs"
                  />
                  <input
                    type="text"
                    required
                    value={manualValue}
                    onChange={(e) => setManualValue(e.target.value)}
                    placeholder="Exact sensitive text to flag"
                    className="sm:col-span-2 px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs"
                  />
                </div>
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold"
                >
                  <Plus className="h-3.5 w-3.5" /> Add Manual Detection
                </button>
              </form>

              <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5 space-y-2.5">
                <h2 className="text-base font-semibold">
                  Confidential Sections ({latestScan.confidential_sections?.length || 0})
                </h2>
                {latestScan.confidential_sections?.length === 0 ? (
                  <p className="text-xs text-slate-500">No confidential section keywords triggered.</p>
                ) : (
                  <div className="space-y-2 max-h-52 overflow-y-auto">
                    {latestScan.confidential_sections.map((sec, idx) => (
                      <div key={idx} className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 text-xs border border-slate-200 dark:border-slate-800">
                        <div className="font-semibold text-fuchsia-400">
                          Page {sec.page_number}, Line {sec.line_number} • Keywords: {sec.matched_keywords.join(', ')}
                        </div>
                        <div className="text-slate-500 mt-0.5 truncate">{sec.excerpt}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Detected Entities Review Table */}
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <h2 className="text-base font-semibold">
                Detected Sensitive Entities ({latestScan.entities?.length || 0})
              </h2>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 dark:bg-slate-900 uppercase text-slate-500 border-b border-slate-200 dark:border-slate-800">
                  <tr>
                    <th className="px-4 py-3">Category</th>
                    <th className="px-4 py-3">Detected Value (Masked)</th>
                    <th className="px-4 py-3">Location</th>
                    <th className="px-4 py-3">Confidence</th>
                    <th className="px-4 py-3">Source</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Manual Review</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {latestScan.entities?.map((ent) => (
                    <tr key={ent.id} className="hover:bg-slate-50 dark:hover:bg-slate-900/50">
                      <td className="px-4 py-3 font-semibold text-cyan-500">{ent.category}</td>
                      <td className="px-4 py-3 font-mono">{ent.masked_value}</td>
                      <td className="px-4 py-3 text-slate-500">
                        Page {ent.page_number}, Line {ent.line_number}
                      </td>
                      <td className="px-4 py-3">
                        {ent.confidence_score !== null && ent.confidence_score !== undefined
                          ? `${Math.round(ent.confidence_score * 100)}%`
                          : 'N/A (NER)'}
                      </td>
                      <td className="px-4 py-3 uppercase text-slate-500">{ent.detection_source}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`px-2 py-0.5 rounded-full font-semibold ${
                            ent.review_status === 'confirmed' || ent.review_status === 'redacted'
                              ? 'bg-emerald-500/15 text-emerald-400'
                              : ent.review_status === 'false_positive'
                              ? 'bg-slate-500/15 text-slate-400 line-through'
                              : 'bg-amber-500/15 text-amber-400'
                          }`}
                        >
                          {ent.review_status}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex gap-1.5">
                          <button
                            onClick={() => handleEntityReview(ent.id, 'confirmed', true)}
                            className="p-1.5 rounded-lg bg-emerald-500/15 text-emerald-400 hover:bg-emerald-500/25"
                            title="Confirm as sensitive"
                          >
                            <Check className="h-3.5 w-3.5" />
                          </button>
                          <button
                            onClick={() => handleEntityReview(ent.id, 'false_positive', false)}
                            className="p-1.5 rounded-lg bg-slate-500/15 text-slate-400 hover:bg-rose-500/20 hover:text-rose-400"
                            title="Mark as false positive"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
