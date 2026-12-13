import React, { useEffect, useState } from 'react';
import { Copy, Download, ExternalLink, FileEdit, Trash2 } from 'lucide-react';
import { apiDownloadBlob, apiGet, apiSend } from '../api';

interface ShortlistViewProps {
  batchVersion?: number;
  onSelectVacancy: (vid: string) => void;
  onOpenPrompt: (vid: string, mode: 'prompt' | 'keywords') => void;
  onOpenTailor: (vid: string) => void;
}

const STAGES = ['shortlisted', 'applied', 'interviewing', 'offer', 'rejected', 'withdrawn'];

export const ShortlistView: React.FC<ShortlistViewProps> = ({
  batchVersion = 1,
  onSelectVacancy,
  onOpenPrompt,
  onOpenTailor,
}) => {
  const [items, setItems] = useState<any[]>([]);
  const [bucketFilter, setBucketFilter] = useState<string>('all');
  const [sortBy, setSortBy] = useState<'score' | 'updated'>('score');
  const [loading, setLoading] = useState(true);

  const load = async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await apiGet<{ items: any[] }>('/api/shortlist');
      setItems(res.items);
    } finally {
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    void load(items.length > 0);
  }, [batchVersion]);

  const updateItem = async (vid: string, patch: Record<string, unknown>) => {
    await apiSend('PATCH', `/api/shortlist/${vid}`, patch);
    await load();
  };

  const filtered = items
    .filter((it) => bucketFilter === 'all' || it.bucket === bucketFilter)
    .sort((a, b) => (sortBy === 'score' ? (b.score || 0) - (a.score || 0) : (b.updated_at || '').localeCompare(a.updated_at || '')));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-1 p-1 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] text-xs">
          {['all', 'apply_now', 'review', 'stretch'].map((b) => (
            <button
              key={b}
              type="button"
              onClick={() => setBucketFilter(b)}
              className={`px-3 py-1.5 rounded-md font-medium ${bucketFilter === b ? 'bg-blue-600 text-white' : 'text-slate-600 dark:text-slate-300'}`}
            >
              {b === 'all' ? `All (${items.length})` : b.replace('_', ' ')}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-2 text-xs">
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as 'score' | 'updated')}
            aria-label="Sort shortlist"
            className="px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
          >
            <option value="score">Sort by score</option>
            <option value="updated">Sort by recently updated</option>
          </select>
          <button
            type="button"
            onClick={() => apiDownloadBlob('POST', '/api/shortlist/export', 'jobhunter_shortlist.csv', { format: 'csv' })}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
          >
            <Download className="w-3.5 h-3.5" />
            <span>CSV</span>
          </button>
          <button
            type="button"
            onClick={() => apiDownloadBlob('POST', '/api/shortlist/export', 'jobhunter_shortlist.xlsx', { format: 'xlsx' })}
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
          >
            <Download className="w-3.5 h-3.5" />
            <span>XLSX</span>
          </button>
        </div>
      </div>

      {loading && items.length === 0 ? (
        <div className="py-12 text-center text-sm text-slate-500">Loading shortlist...</div>
      ) : filtered.length === 0 ? (
        <div className="p-10 text-center rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] text-sm text-slate-500">
          No shortlisted jobs yet. Review jobs in the search table and click Shortlist to track them here.
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((it) => {
            const url = it.apply_url || it.original_listing_url;
            return (
              <div key={it.vacancy_id} className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <button
                      type="button"
                      onClick={() => onSelectVacancy(it.vacancy_id)}
                      className="text-sm font-semibold text-slate-900 dark:text-slate-100 hover:underline text-left"
                    >
                      {it.title}
                    </button>
                    <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                      {it.employer} · {it.location_display} · {it.eligibility_wording || it.india_eligibility} · Employer status: {it.employer_status}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-mono font-semibold text-slate-800 dark:text-slate-200">
                      {it.score ? `${it.score}/100` : 'Unscored'} · {it.bucket.replace('_', ' ')}
                    </span>
                    <select
                      value={it.stage}
                      onChange={(e) => updateItem(it.vacancy_id, { stage: e.target.value })}
                      aria-label={`Stage for ${it.title}`}
                      className="px-2 py-1 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
                    >
                      {STAGES.map((st) => (
                        <option key={st} value={st}>{st}</option>
                      ))}
                    </select>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="text"
                    defaultValue={it.notes || ''}
                    placeholder="Add private notes for this role..."
                    onBlur={(e) => {
                      if (e.target.value !== (it.notes || '')) {
                        void updateItem(it.vacancy_id, { notes: e.target.value });
                      }
                    }}
                    className="flex-1 min-w-[220px] px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
                  />
                  <button
                    type="button"
                    onClick={() => onOpenPrompt(it.vacancy_id, 'prompt')}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    <span>ATS prompt</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onOpenTailor(it.vacancy_id)}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700"
                  >
                    <FileEdit className="w-3.5 h-3.5" />
                    <span>Tailor résumé</span>
                  </button>
                  {url && url !== 'Not published' && (
                    <a
                      href={url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 px-3 py-1.5 text-xs rounded-lg bg-blue-600 hover:bg-blue-700 text-white"
                    >
                      <ExternalLink className="w-3.5 h-3.5" />
                      <span>Open link</span>
                    </a>
                  )}
                  <button
                    type="button"
                    onClick={() => updateItem(it.vacancy_id, { dismissed: true })}
                    title="Dismiss from shortlist"
                    className="p-1.5 rounded-lg text-slate-400 hover:text-red-500"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
