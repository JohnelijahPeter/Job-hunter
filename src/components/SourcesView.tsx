import React, { useEffect, useState } from 'react';
import { Play, Plus, Trash2 } from 'lucide-react';
import { apiGet, apiSend } from '../api';
import type { SchedulerStatus, SourceRecord } from '../types';

interface SourcesViewProps {
  batchVersion?: number;
}

export const SourcesView: React.FC<SourcesViewProps> = ({ batchVersion = 1 }) => {
  const [sources, setSources] = useState<SourceRecord[]>([]);
  const [runs, setRuns] = useState<any[]>([]);
  const [scheduler, setScheduler] = useState<SchedulerStatus | null>(null);
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [testResult, setTestResult] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    const res = await apiGet<{ sources: SourceRecord[]; recent_runs: any[]; scheduler: SchedulerStatus }>('/api/sources');
    setSources(res.sources);
    setRuns(res.recent_runs);
    setScheduler(res.scheduler);
  };

  useEffect(() => {
    void load();
  }, [batchVersion]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiSend('POST', '/api/sources', { name, base_url: url, adapter_type: 'custom_html' });
      setName('');
      setUrl('');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add source URL.');
    }
  };

  const handleTest = async (src: SourceRecord) => {
    setTestResult(`Testing ${src.name}...`);
    try {
      const res = await apiSend<any>('POST', `/api/sources/${src.id}/test`, { ingest: true });
      setTestResult(`${src.name}: ${res.status} (HTTP ${res.http_status}) · ${res.count} items found${res.error ? ` · ${res.error}` : ''}`);
      await load();
    } catch (err) {
      setTestResult(`Test failed: ${err instanceof Error ? err.message : 'Unknown error'}`);
    }
  };

  return (
    <div className="space-y-4">
      <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Add Public Employer Career Page URL</h2>
          {scheduler && (
            <span className="text-xs text-slate-500">
              Background scheduler: {scheduler.paused ? 'Paused' : scheduler.active ? 'Running' : 'Idle (30m cadence)'}
            </span>
          )}
        </div>
        <form onSubmit={handleAdd} className="flex flex-wrap items-center gap-2.5 text-xs">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Employer / Board name"
            className="w-52 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
          />
          <input
            type="url"
            required
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://careers.example.com/jobs"
            className="flex-1 min-w-[260px] px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-medium"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add source</span>
          </button>
        </form>
        {error && <div className="text-xs text-red-600 dark:text-red-400">{error}</div>}
        {testResult && <div className="text-xs text-blue-600 dark:text-blue-400 font-mono">{testResult}</div>}
      </section>

      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] overflow-x-auto">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/70 text-slate-500">
              <th className="py-2.5 px-3">Source</th>
              <th className="py-2.5 px-3">State</th>
              <th className="py-2.5 px-3">Last Attempt / Success</th>
              <th className="py-2.5 px-3">Next Check</th>
              <th className="py-2.5 px-3 text-right">Added / Changed / Dup / Err</th>
              <th className="py-2.5 px-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
            {sources.map((s) => (
              <tr key={s.id}>
                <td className="py-2.5 px-3">
                  <div className="font-medium text-slate-900 dark:text-slate-100">{s.name}</div>
                  <div className="text-slate-500 truncate max-w-xs">{s.base_url}</div>
                  {s.last_error && <div className="text-red-500 mt-0.5">{s.last_error}</div>}
                  {s.parser_warning && <div className="text-amber-500 mt-0.5">{s.parser_warning}</div>}
                </td>
                <td className="py-2.5 px-3">
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={Boolean(s.enabled)}
                      onChange={async (e) => {
                        await apiSend('PATCH', `/api/sources/${s.id}`, { enabled: e.target.checked });
                        await load();
                      }}
                    />
                    <span>{s.enabled ? 'Enabled' : 'Disabled'}</span>
                  </label>
                </td>
                <td className="py-2.5 px-3 font-mono text-[11px] text-slate-500">
                  <div>Attempt: {s.last_attempt_at ? s.last_attempt_at.slice(0, 16) : 'Never'}</div>
                  <div>Success: {s.last_success_at ? s.last_success_at.slice(0, 16) : 'Never'}</div>
                </td>
                <td className="py-2.5 px-3 font-mono text-[11px] text-slate-500">
                  {s.next_check_at ? s.next_check_at.slice(0, 16) : 'Pending'}
                </td>
                <td className="py-2.5 px-3 text-right font-mono tabular-nums">
                  {s.added_count} / {s.changed_count} / {s.duplicate_count} / {s.error_count}
                </td>
                <td className="py-2.5 px-3 text-right whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => handleTest(s)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-slate-300 dark:border-slate-700 mr-1"
                  >
                    <Play className="w-3 h-3" />
                    <span>Test</span>
                  </button>
                  {s.adapter_type === 'custom_html' && (
                    <button
                      type="button"
                      onClick={async () => {
                        await apiSend('DELETE', `/api/sources/${s.id}`);
                        await load();
                      }}
                      className="p-1 text-slate-400 hover:text-red-500"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-2 text-xs">
        <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Recent Refresh Runs</h3>
        {runs.length === 0 ? (
          <p className="text-slate-500">No refresh runs logged yet.</p>
        ) : (
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {runs.map((r) => (
              <div key={r.id} className="py-2 flex flex-wrap items-center justify-between gap-2 font-mono">
                <span>{r.trigger_type} · {r.status}</span>
                <span>{r.completed_queries}/{r.total_queries} sources · +{r.new_vacancies} new · ~{r.updated_vacancies} updated · {r.started_at.slice(0, 19)}</span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
