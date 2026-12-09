import React, { useCallback, useEffect, useState } from 'react';
import { BarChart, Bar, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ShieldAlert, UserCheck, UserX } from 'lucide-react';
import api, { extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';
import { SkeletonCard } from '../components/CommonUI';

export default function AdminDashboardPage() {
  const { addToast } = useToast();
  const [overview, setOverview] = useState(null);
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadAdmin = useCallback(async () => {
    try {
      const [ovRes, usrRes] = await Promise.all([api.get('/admin/overview'), api.get('/admin/users')]);
      setOverview(ovRes.data);
      setUsers(usrRes.data);
    } catch (err) {
      setError(extractApiError(err, 'Admin access required or failed to load metrics.'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAdmin();
  }, [loadAdmin]);

  const toggleUserActive = async (u) => {
    try {
      await api.patch(`/admin/users/${u.id}`, { is_active: !u.is_active });
      addToast(`User ${u.email} ${!u.is_active ? 'activated' : 'deactivated'}.`, 'info');
      loadAdmin();
    } catch (err) {
      addToast(extractApiError(err, 'Failed to update user status.'), 'error');
    }
  };

  const toggleUserRole = async (u) => {
    const nextRole = u.role === 'admin' ? 'user' : 'admin';
    try {
      await api.patch(`/admin/users/${u.id}`, { is_active: u.is_active, role: nextRole });
      addToast(`Updated ${u.email} role to ${nextRole}.`, 'info');
      loadAdmin();
    } catch (err) {
      addToast(extractApiError(err, 'Failed to change user role.'), 'error');
    }
  };

  if (loading) return <SkeletonCard rows={6} />;
  if (error) {
    return (
      <div className="rounded-2xl border border-rose-500/35 bg-rose-500/10 p-6 text-rose-400">{error}</div>
    );
  }

  const m = overview.metrics;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <ShieldAlert className="h-6 w-6 text-rose-500" /> Administrator Security Console
        </h1>
        <p className="text-sm text-slate-500">System-wide privacy telemetry, user governance, and global audit trail.</p>
      </div>

      {/* Admin Metrics */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4">
        {[
          { label: 'Registered Users', val: m.total_users },
          { label: 'Total Documents', val: m.total_documents },
          { label: 'Encrypted Docs', val: m.total_encrypted },
          { label: 'Scanned Docs', val: m.total_scanned },
          { label: 'Redacted Docs', val: m.total_redacted },
        ].map((card) => (
          <div
            key={card.label}
            className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-4"
          >
            <div className="text-xs text-slate-500 uppercase font-semibold">{card.label}</div>
            <div className="text-2xl font-bold mt-1">{card.val}</div>
          </div>
        ))}
      </div>

      {/* Risk Chart & Recent Global Activities */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <h2 className="text-base font-semibold mb-4">Platform Security Risk Statistics</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={overview.risk_statistics}>
                <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.25} />
                <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
                <YAxis allowDecimals={false} stroke="#94a3b8" fontSize={12} />
                <Tooltip />
                <Bar dataKey="value" fill="#3b82f6" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-5">
          <h2 className="text-base font-semibold mb-3">Recent Global Audit Events</h2>
          <div className="max-h-64 overflow-y-auto space-y-2">
            {overview.recent_activities.map((a) => (
              <div
                key={a.id}
                className="flex items-center justify-between text-xs p-2.5 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800"
              >
                <div className="min-w-0">
                  <span className="font-mono font-semibold text-cyan-500">{a.action}</span>
                  <span className="text-slate-500 ml-2">{a.user_email || 'System'}</span>
                </div>
                <span className="text-slate-400 shrink-0">{new Date(a.created_at).toLocaleTimeString()}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* User Management */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800">
          <h2 className="text-base font-semibold">User Management ({users.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 dark:bg-slate-900 uppercase text-slate-500 border-b border-slate-200 dark:border-slate-800">
              <tr>
                <th className="px-4 py-3">User</th>
                <th className="px-4 py-3">Email</th>
                <th className="px-4 py-3">Role</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Governance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="px-4 py-3 font-semibold">{u.full_name} (@{u.username})</td>
                  <td className="px-4 py-3 text-slate-500">{u.email}</td>
                  <td className="px-4 py-3 uppercase font-bold">{u.role}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`px-2 py-0.5 rounded-full font-semibold ${
                        u.is_active ? 'bg-emerald-500/15 text-emerald-400' : 'bg-rose-500/15 text-rose-400'
                      }`}
                    >
                      {u.is_active ? 'Active' : 'Deactivated'}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right space-x-2">
                    <button
                      onClick={() => toggleUserRole(u)}
                      className="px-2.5 py-1 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 font-semibold"
                    >
                      Switch Role
                    </button>
                    <button
                      onClick={() => toggleUserActive(u)}
                      className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg font-semibold ${
                        u.is_active
                          ? 'bg-rose-500/15 text-rose-400 hover:bg-rose-500/25'
                          : 'bg-emerald-500/15 text-emerald-400 hover:bg-emerald-500/25'
                      }`}
                    >
                      {u.is_active ? <UserX className="h-3 w-3" /> : <UserCheck className="h-3 w-3" />}
                      {u.is_active ? 'Deactivate' : 'Activate'}
                    </button>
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
