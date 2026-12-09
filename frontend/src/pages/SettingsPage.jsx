import React, { useEffect, useState } from 'react';
import { Moon, Plus, Settings, Sun, Trash2 } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import api, { extractApiError } from '../services/api';

export default function SettingsPage() {
  const { user, toggleTheme, updateUserState } = useAuth();
  const { addToast } = useToast();

  const [patterns, setPatterns] = useState(user?.custom_sensitive_patterns || []);
  const [name, setName] = useState('');
  const [pattern, setPattern] = useState('');
  const [isRegex, setIsRegex] = useState(false);
  const [category, setCategory] = useState('CUSTOM_PATTERN');
  const [chatStatus, setChatStatus] = useState(null);

  useEffect(() => {
    setPatterns(user?.custom_sensitive_patterns || []);
    api.get('/chat/status').then((res) => setChatStatus(res.data)).catch(() => {});
  }, [user]);

  const savePatterns = async (nextList) => {
    try {
      const res = await api.put('/auth/profile', { custom_sensitive_patterns: nextList });
      updateUserState(res.data);
      setPatterns(res.data.custom_sensitive_patterns || []);
      addToast('Custom privacy detection rules saved.', 'success');
    } catch (err) {
      addToast(extractApiError(err, 'Failed to save custom patterns.'), 'error');
    }
  };

  const handleAddPattern = (e) => {
    e.preventDefault();
    if (!name.trim() || !pattern.trim()) return;
    const next = [...patterns, { name: name.trim(), pattern: pattern.trim(), is_regex: isRegex, category: category.trim() || 'CUSTOM_PATTERN' }];
    setName('');
    setPattern('');
    setIsRegex(false);
    savePatterns(next);
  };

  const handleDeletePattern = (idx) => {
    const next = patterns.filter((_, i) => i !== idx);
    savePatterns(next);
  };

  const isDark = document.documentElement.classList.contains('dark');

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <Settings className="h-6 w-6 text-cyan-500" /> Application Settings
        </h1>
        <p className="text-sm text-slate-500">
          Customize theme preferences, configurable AI sensitive patterns, and view integration status.
        </p>
      </div>

      {/* Appearance */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-6 flex items-center justify-between">
        <div>
          <h2 className="font-semibold">Interface Theme</h2>
          <p className="text-xs text-slate-500">Switch between Dark Navy Cybersecurity theme and Light Mode.</p>
        </div>
        <button
          onClick={toggleTheme}
          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 font-semibold text-sm hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          {isDark ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4 text-blue-500" />}
          {isDark ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
        </button>
      </div>

      {/* Configurable Sensitive Patterns */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-6 space-y-4">
        <div>
          <h2 className="font-semibold">Configurable Sensitive Keywords & Custom Regex Rules</h2>
          <p className="text-xs text-slate-500">
            Rules defined here are automatically scanned by the AI Document Scanner across your uploads.
          </p>
        </div>

        <form onSubmit={handleAddPattern} className="grid grid-cols-1 sm:grid-cols-4 gap-3 items-end">
          <div>
            <label className="block text-xs font-semibold text-slate-400 mb-1">Rule Name</label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Employee ID"
              className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-400 mb-1">Keyword or Regex</label>
            <input
              type="text"
              required
              value={pattern}
              onChange={(e) => setPattern(e.target.value)}
              placeholder="EMP-\d{5}"
              className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs font-mono"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-400 mb-1">Category</label>
            <input
              type="text"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs"
            />
          </div>
          <div className="flex items-center justify-between gap-2">
            <label className="flex items-center gap-1.5 text-xs cursor-pointer">
              <input type="checkbox" checked={isRegex} onChange={(e) => setIsRegex(e.target.checked)} />
              Regex
            </label>
            <button
              type="submit"
              className="inline-flex items-center gap-1 px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold"
            >
              <Plus className="h-3.5 w-3.5" /> Add
            </button>
          </div>
        </form>

        <div className="space-y-2">
          {patterns.length === 0 ? (
            <p className="text-xs text-slate-500">No custom rules configured yet.</p>
          ) : (
            patterns.map((p, idx) => (
              <div
                key={idx}
                className="flex items-center justify-between p-3 rounded-xl bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-xs"
              >
                <div>
                  <span className="font-semibold">{p.name}</span>{' '}
                  <span className="text-cyan-500 font-mono">[{p.category}]</span>{' '}
                  <code className="px-2 py-0.5 rounded bg-slate-200 dark:bg-slate-800">{p.pattern}</code>
                  {p.is_regex && <span className="ml-2 text-amber-400 font-semibold">(Regex)</span>}
                </div>
                <button
                  onClick={() => handleDeletePattern(idx)}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>

      {/* AI Integration Status */}
      {chatStatus && (
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-6 space-y-2">
          <h2 className="font-semibold">AI Chatbot Integration Status</h2>
          <p className="text-xs text-slate-500">
            Mode: <strong className="text-cyan-500">{chatStatus.mode}</strong> • Provider: {chatStatus.provider} • Model:{' '}
            {chatStatus.model}
          </p>
          <p className="text-xs text-slate-400">{chatStatus.setup_message}</p>
        </div>
      )}
    </div>
  );
}
