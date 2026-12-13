import React, { useEffect, useState } from 'react';
import { ExternalLink } from 'lucide-react';
import { apiGet, apiSend } from '../api';

interface ApplicationsViewProps {
  onSelectVacancy: (vid: string) => void;
}

const STAGES = ['shortlisted', 'applied', 'interviewing', 'offer', 'rejected', 'withdrawn'];

export const ApplicationsView: React.FC<ApplicationsViewProps> = ({ onSelectVacancy }) => {
  const [items, setItems] = useState<any[]>([]);
  const [events, setEvents] = useState<any[]>([]);
  const [stageFilter, setStageFilter] = useState<string>('all');

  const load = async () => {
    const res = await apiGet<{ items: any[]; events: any[] }>('/api/applications');
    setItems(res.items);
    setEvents(res.events);
  };

  useEffect(() => {
    void load();
  }, []);

  const recordStage = async (vid: string, stage: string, notes = '') => {
    await apiSend('POST', `/api/applications/${vid}/event`, { stage, notes });
    await load();
  };

  const visible = items.filter((i) => stageFilter === 'all' || i.stage === stageFilter);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-1 p-1 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] w-fit text-xs">
        {['all', ...STAGES].map((st) => (
          <button
            key={st}
            type="button"
            onClick={() => setStageFilter(st)}
            className={`px-3 py-1.5 rounded-md font-medium ${stageFilter === st ? 'bg-blue-600 text-white' : 'text-slate-600 dark:text-slate-300'}`}
          >
            {st === 'all' ? `All (${items.length})` : st}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/70 text-slate-500">
                <th className="py-2.5 px-3">Role &amp; Employer</th>
                <th className="py-2.5 px-3">Employer Status</th>
                <th className="py-2.5 px-3">My Stage</th>
                <th className="py-2.5 px-3">Updated</th>
                <th className="py-2.5 px-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {visible.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-10 text-center text-slate-500">
                    No applications tracked in this stage yet.
                  </td>
                </tr>
              ) : (
                visible.map((it) => (
                  <tr key={it.vacancy_id}>
                    <td className="py-2.5 px-3">
                      <button
                        type="button"
                        onClick={() => onSelectVacancy(it.vacancy_id)}
                        className="font-semibold text-slate-900 dark:text-slate-100 hover:underline text-left"
                      >
                        {it.title}
                      </button>
                      <div className="text-slate-500">{it.employer} · {it.location_display}</div>
                    </td>
                    <td className="py-2.5 px-3 text-slate-600 dark:text-slate-300">{it.employer_status}</td>
                    <td className="py-2.5 px-3">
                      <select
                        value={it.stage}
                        onChange={(e) => recordStage(it.vacancy_id, e.target.value, it.notes || '')}
                        className="px-2 py-1 rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
                      >
                        {STAGES.map((st) => (
                          <option key={st} value={st}>{st}</option>
                        ))}
                      </select>
                    </td>
                    <td className="py-2.5 px-3 font-mono tabular-nums text-slate-500">{String(it.updated_at).slice(0, 10)}</td>
                    <td className="py-2.5 px-3 text-right">
                      {(it.apply_url || it.original_listing_url) && (
                        <a
                          href={it.apply_url || it.original_listing_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-blue-600 dark:text-blue-400 hover:underline"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          <span>Apply manually</span>
                        </a>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3 text-xs">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Application History Log</h3>
          <div className="space-y-2 max-h-96 overflow-y-auto">
            {events.length === 0 ? (
              <p className="text-slate-500">No stage changes recorded yet.</p>
            ) : (
              events.map((ev) => (
                <div key={ev.id} className="pb-2 border-b border-slate-100 dark:border-slate-800">
                  <div className="font-medium text-slate-900 dark:text-slate-100">{ev.stage}</div>
                  {ev.notes && <div className="text-slate-600 dark:text-slate-400">{ev.notes}</div>}
                  <div className="font-mono text-[11px] text-slate-400">{ev.event_at}</div>
                </div>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  );
};
