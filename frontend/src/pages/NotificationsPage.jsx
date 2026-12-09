import React, { useEffect, useState } from 'react';
import { Bell, CheckCheck } from 'lucide-react';
import api, { extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';
import { EmptyState } from '../components/CommonUI';

export default function NotificationsPage() {
  const { addToast } = useToast();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    try {
      const res = await api.get('/notifications');
      setItems(res.data);
    } catch (err) {
      addToast(extractApiError(err, 'Failed to load notifications.'), 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const markRead = async (id) => {
    try {
      await api.post(`/notifications/${id}/read`);
      setItems((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
    } catch (err) {
      addToast(extractApiError(err), 'error');
    }
  };

  const markAllRead = async () => {
    try {
      await api.post('/notifications/read-all');
      setItems((prev) => prev.map((n) => ({ ...n, is_read: true })));
      addToast('All notifications marked as read.', 'success');
    } catch (err) {
      addToast(extractApiError(err), 'error');
    }
  };

  return (
    <div className="space-y-6 max-w-4xl mx-auto">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Notifications</h1>
          <p className="text-sm text-slate-500">Security alerts, scan completions, encryption events, and sharing activity.</p>
        </div>
        {items.some((n) => !n.is_read) && (
          <button
            onClick={markAllRead}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold"
          >
            <CheckCheck className="h-4 w-4" /> Mark All Read
          </button>
        )}
      </div>

      {!loading && items.length === 0 ? (
        <EmptyState
          icon={Bell}
          title="No notifications yet"
          description="Events such as document uploads, high-risk alerts, and encryption confirmations will appear here."
        />
      ) : (
        <div className="space-y-3">
          {items.map((n) => (
            <div
              key={n.id}
              className={`rounded-2xl border p-4 flex items-start justify-between gap-4 transition-colors ${
                n.is_read
                  ? 'border-slate-200 dark:border-slate-800 bg-white/60 dark:bg-[#0c1528]/60 opacity-75'
                  : 'border-blue-500/35 bg-white dark:bg-[#0c1528] shadow-sm'
              }`}
            >
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-bold">{n.title}</span>
                  <span className="text-[10px] uppercase px-2 py-0.5 rounded-full bg-slate-200 dark:bg-slate-800 text-slate-500">
                    {n.category}
                  </span>
                  {!n.is_read && <span className="h-2 w-2 rounded-full bg-blue-500" />}
                </div>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-1">{n.message}</p>
                <p className="text-[11px] text-slate-400 mt-1.5">{new Date(n.created_at).toLocaleString()}</p>
              </div>
              {!n.is_read && (
                <button
                  onClick={() => markRead(n.id)}
                  className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800 shrink-0"
                >
                  Mark Read
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
