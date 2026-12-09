import React, { useEffect, useRef, useState } from 'react';
import { Bot, Info, Send, Trash2, User } from 'lucide-react';
import api, { extractApiError } from '../services/api';
import { useToast } from '../context/ToastContext';

const QUICK_PROMPTS = [
  'What sensitive PII was detected in my document?',
  'Explain the privacy risk score and how to lower it.',
  'What redaction steps do you recommend?',
  'How do AES-256 encryption and decryption work?',
];

export default function ChatbotPage() {
  const { addToast } = useToast();
  const [status, setStatus] = useState(null);
  const [docs, setDocs] = useState([]);
  const [selectedDocId, setSelectedDocId] = useState('');
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const endRef = useRef(null);

  useEffect(() => {
    Promise.all([api.get('/chat/status'), api.get('/chat/history'), api.get('/documents')])
      .then(([statusRes, histRes, docsRes]) => {
        setStatus(statusRes.data);
        setMessages(histRes.data);
        setDocs(docsRes.data);
      })
      .catch((err) => setError(extractApiError(err, 'Failed to initialize AI Assistant.')));
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const sendMessage = async (textToSend) => {
    const msg = (textToSend ?? input).trim();
    if (!msg || sending) return;
    setError('');
    setInput('');
    const optimistic = {
      id: `temp-${Date.now()}`,
      role: 'user',
      message: msg,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimistic]);
    setSending(true);
    try {
      const res = await api.post('/chat/message', {
        message: msg,
        document_id: selectedDocId ? Number(selectedDocId) : null,
      });
      setMessages((prev) => [...prev, res.data]);
    } catch (err) {
      setError(extractApiError(err, 'Failed to send message.'));
    } finally {
      setSending(false);
    }
  };

  const handleClear = async () => {
    try {
      await api.delete('/chat/history');
      setMessages([]);
      addToast('Chat history cleared.', 'info');
    } catch (err) {
      addToast(extractApiError(err, 'Failed to clear chat.'), 'error');
    }
  };

  return (
    <div className="flex flex-col h-[calc(100vh-8.5rem)] space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">AI Privacy Assistant</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Context-aware guidance on detected PII, risk mitigation, redaction, and encryption.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={selectedDocId}
            onChange={(e) => setSelectedDocId(e.target.value)}
            className="px-3 py-2 rounded-xl bg-white dark:bg-slate-900 border border-slate-300 dark:border-slate-700 text-xs"
          >
            <option value="">General Privacy Q&A (No Document)</option>
            {docs.map((d) => (
              <option key={d.id} value={d.id}>
                Context: {d.title}
              </option>
            ))}
          </select>
          <button
            onClick={handleClear}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-300 dark:border-slate-700 hover:bg-rose-500/10 hover:text-rose-400 text-xs font-semibold"
          >
            <Trash2 className="h-3.5 w-3.5" /> Clear Chat
          </button>
        </div>
      </div>

      {status && !status.configured && (
        <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-700 dark:text-amber-300 flex items-start gap-2.5">
          <Info className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{status.setup_message}</span>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-400">
          {error}
        </div>
      )}

      <div className="flex-1 overflow-y-auto rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#0c1528] p-4 space-y-4">
        {messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center py-10 space-y-4">
            <div className="h-14 w-14 rounded-2xl bg-cyan-500/15 text-cyan-400 flex items-center justify-center">
              <Bot className="h-7 w-7" />
            </div>
            <div>
              <h3 className="font-semibold">Ask the Privacy Assistant</h3>
              <p className="text-xs text-slate-500 max-w-md mt-1">
                Select a document above for tailored security explanations, or choose a quick prompt below.
              </p>
            </div>
            <div className="flex flex-wrap justify-center gap-2 max-w-xl">
              {QUICK_PROMPTS.map((qp) => (
                <button
                  key={qp}
                  onClick={() => sendMessage(qp)}
                  className="px-3 py-1.5 rounded-full text-xs border border-slate-300 dark:border-slate-700 hover:border-cyan-500 hover:text-cyan-400 transition-colors"
                >
                  {qp}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => (
            <div
              key={m.id}
              className={`flex items-start gap-3 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              {m.role !== 'user' && (
                <div className="h-8 w-8 rounded-xl bg-cyan-500/15 text-cyan-400 flex items-center justify-center shrink-0">
                  <Bot className="h-4 w-4" />
                </div>
              )}
              <div
                className={`max-w-2xl rounded-2xl px-4 py-3 text-sm whitespace-pre-wrap ${
                  m.role === 'user'
                    ? 'bg-blue-600 text-white'
                    : 'bg-slate-100 dark:bg-slate-900 border border-slate-200 dark:border-slate-800'
                }`}
              >
                {m.message}
                {m.role === 'assistant' && m.provider_used && (
                  <div className="mt-2 pt-1.5 border-t border-slate-300/30 dark:border-slate-800 text-[10px] text-slate-400">
                    Source: {m.is_fallback ? 'Local Rule-Based Assistant' : m.provider_used}
                  </div>
                )}
              </div>
              {m.role === 'user' && (
                <div className="h-8 w-8 rounded-xl bg-blue-600/20 text-blue-400 flex items-center justify-center shrink-0">
                  <User className="h-4 w-4" />
                </div>
              )}
            </div>
          ))
        )}
        {sending && (
          <div className="flex items-center gap-2 text-xs text-cyan-400">
            <Bot className="h-4 w-4 animate-bounce" /> Analyzing privacy context...
          </div>
        )}
        <div ref={endRef} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendMessage();
        }}
        className="flex gap-2"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask about detected PII, risk mitigation, redaction, or encryption..."
          className="flex-1 px-4 py-3 rounded-xl bg-white dark:bg-[#0c1528] border border-slate-300 dark:border-slate-700 text-sm focus:outline-none focus:border-cyan-500"
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="px-5 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold text-sm flex items-center gap-2 disabled:opacity-50"
        >
          <Send className="h-4 w-4" /> Send
        </button>
      </form>
    </div>
  );
}
