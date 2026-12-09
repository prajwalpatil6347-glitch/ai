import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  FileText,
  FileSearch,
  Lock,
  ShieldAlert,
  UploadCloud,
  Scissors,
  Bot,
  ArrowRight,
  Activity,
} from 'lucide-react';
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Tooltip,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
} from 'recharts';
import api, { extractApiError } from '../services/api';
import { RiskBadge, SkeletonCard, EmptyState } from '../components/CommonUI';

const RISK_COLORS = {
  Low: '#10b981',
  Medium: '#f59e0b',
  High: '#f97316',
  Critical: '#ef4444',
  Unscanned: '#64748b',
};

export default function DashboardPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const load = async () => {
      try {
        const res = await api.get('/dashboard/summary');
        setData(res.data);
      } catch (err) {
        setError(extractApiError(err, 'Failed to load dashboard data.'));
      } finally {
        setLoading(false);
      }
    };
    load();
  }, []);

  if (loading) {
    return (
      <div className="space-y-6">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <SkeletonCard rows={2} />
          <SkeletonCard rows={2} />
          <SkeletonCard rows={2} />
          <SkeletonCard rows={2} />
        </div>
        <SkeletonCard rows={5} />
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 p-6 text-rose-300">
        {error}
      </div>
    );
  }

  const stats = data.stats;
  const nonZeroRisk = (data.risk_chart || []).filter((r) => r.value > 0);

  return (
    <div className="space-y-6">
      {/* Welcome Banner */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-gradient-to-r from-blue-950/90 via-[#0d1933] to-slate-900 p-6 text-white shadow-lg flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Welcome back, {data.welcome_name}</h1>
          <p className="text-sm text-slate-300 mt-1">
            Monitor sensitive document exposure, run permanent redactions, and manage AES-256 encrypted files.
          </p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          <Link
            to="/upload"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-sm font-semibold transition-colors"
          >
            <UploadCloud className="h-4 w-4" /> Upload Document
          </Link>
          <Link
            to="/scanner"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-sm font-semibold transition-colors"
          >
            <FileSearch className="h-4 w-4 text-cyan-400" /> AI Scanner
          </Link>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Total Documents
            </span>
            <FileText className="h-5 w-5 text-blue-500" />
          </div>
          <p className="text-3xl font-bold mt-2">{stats.total_documents}</p>
          <p className="text-xs text-slate-500 mt-1">Stored in private vault</p>
        </div>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Documents Scanned
            </span>
            <FileSearch className="h-5 w-5 text-cyan-500" />
          </div>
          <p className="text-3xl font-bold mt-2">{stats.scanned_documents}</p>
          <p className="text-xs text-slate-500 mt-1">Analyzed by NLP & PII engine</p>
        </div>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Documents Protected
            </span>
            <Lock className="h-5 w-5 text-emerald-500" />
          </div>
          <p className="text-3xl font-bold mt-2">{stats.protected_documents}</p>
          <p className="text-xs text-slate-500 mt-1">Encrypted or permanently redacted</p>
        </div>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              High-Risk Documents
            </span>
            <ShieldAlert className="h-5 w-5 text-rose-500" />
          </div>
          <p className="text-3xl font-bold mt-2 text-rose-500">{stats.high_risk_documents}</p>
          <p className="text-xs text-slate-500 mt-1">High or Critical risk classification</p>
        </div>
      </div>

      {/* Quick Actions */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <Link
          to="/redaction"
          className="flex items-center gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-4 hover:border-blue-500/40 transition-colors"
        >
          <Scissors className="h-5 w-5 text-blue-500" />
          <span className="text-sm font-semibold">Redaction Studio</span>
        </Link>
        <Link
          to="/encryption"
          className="flex items-center gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-4 hover:border-blue-500/40 transition-colors"
        >
          <Lock className="h-5 w-5 text-emerald-500" />
          <span className="text-sm font-semibold">Encrypt Files</span>
        </Link>
        <Link
          to="/assistant"
          className="flex items-center gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-4 hover:border-blue-500/40 transition-colors"
        >
          <Bot className="h-5 w-5 text-cyan-500" />
          <span className="text-sm font-semibold">Privacy Assistant</span>
        </Link>
        <Link
          to="/vault"
          className="flex items-center gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-4 hover:border-blue-500/40 transition-colors"
        >
          <ArrowRight className="h-5 w-5 text-amber-500" />
          <span className="text-sm font-semibold">Open Vault</span>
        </Link>
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <h2 className="text-base font-semibold mb-4">Privacy Risk Distribution</h2>
          {nonZeroRisk.length === 0 ? (
            <EmptyState
              icon={ShieldAlert}
              title="No risk data yet"
              description="Upload and scan documents to see real privacy risk breakdowns."
            />
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={nonZeroRisk} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={85} label>
                    {nonZeroRisk.map((entry) => (
                      <Cell key={entry.name} fill={RISK_COLORS[entry.name] || '#3b82f6'} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <h2 className="text-base font-semibold mb-4">Documents by File Type</h2>
          {data.document_type_chart.length === 0 ? (
            <EmptyState
              icon={FileText}
              title="No documents uploaded"
              description="Upload PDF, DOCX, TXT, or image files to populate type statistics."
            />
          ) : (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={data.document_type_chart}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.25} />
                  <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
                  <YAxis allowDecimals={false} stroke="#94a3b8" fontSize={12} />
                  <Tooltip />
                  <Bar dataKey="value" fill="#06b6d4" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Recent Files & Recent Activities */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-semibold">Recent Uploaded Files</h2>
            <Link to="/vault" className="text-xs text-cyan-500 hover:underline">
              View All
            </Link>
          </div>
          {data.recent_documents.length === 0 ? (
            <p className="text-sm text-slate-500">No documents uploaded yet.</p>
          ) : (
            <div className="space-y-3">
              {data.recent_documents.map((doc) => (
                <div
                  key={doc.id}
                  className="flex items-center justify-between p-3 rounded-xl bg-slate-50 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-800"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-medium truncate">{doc.title}</p>
                    <p className="text-xs text-slate-500">
                      {doc.file_type.toUpperCase()} • {(doc.file_size / 1024).toFixed(1)} KB
                      {doc.is_encrypted ? ' • Encrypted' : ''}
                    </p>
                  </div>
                  <RiskBadge level={doc.risk_level} score={doc.risk_score} />
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-semibold flex items-center gap-2">
              <Activity className="h-4 w-4 text-blue-500" /> Recent Activities
            </h2>
            <Link to="/audit-logs" className="text-xs text-cyan-500 hover:underline">
              Audit Log
            </Link>
          </div>
          {data.recent_activities.length === 0 ? (
            <p className="text-sm text-slate-500">No recorded activity yet.</p>
          ) : (
            <div className="space-y-2.5">
              {data.recent_activities.map((act) => (
                <div
                  key={act.id}
                  className="flex items-center justify-between text-xs p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900/70 border border-slate-200 dark:border-slate-800"
                >
                  <div>
                    <span className="font-semibold text-slate-800 dark:text-slate-200">{act.action}</span>
                    <span className="text-slate-500 ml-2">
                      {new Date(act.created_at).toLocaleString()}
                    </span>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-full font-semibold ${
                      act.status === 'success'
                        ? 'bg-emerald-500/15 text-emerald-400'
                        : 'bg-rose-500/15 text-rose-400'
                    }`}
                  >
                    {act.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
