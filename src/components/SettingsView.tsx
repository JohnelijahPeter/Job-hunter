import React, { useEffect, useState } from 'react';
import { Download, FolderOpen, RefreshCw, RotateCcw, Upload } from 'lucide-react';
import { apiDownloadBlob, apiGet, apiSend } from '../api';
import { DiagnosticsPanel } from './DiagnosticsPanel';
import type { ThemeMode } from '../types';

interface SettingsViewProps {
  theme: ThemeMode;
  onChangeTheme: (theme: ThemeMode) => void;
}

export const SettingsView: React.FC<SettingsViewProps> = ({ theme, onChangeTheme }) => {
  const [settings, setSettings] = useState<Record<string, any>>({});
  const [paths, setPaths] = useState<Record<string, string>>({});
  const [aliases, setAliases] = useState<Array<{ term: string; canonical: string; term_type: string }>>([]);
  const [newAliasTerm, setNewAliasTerm] = useState('');
  const [newAliasCanon, setNewAliasCanon] = useState('');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const load = async () => {
    const [sRes, aRes] = await Promise.all([
      apiGet<{ settings: Record<string, any>; paths: Record<string, string> }>('/api/settings'),
      apiGet<{ aliases: Array<{ term: string; canonical: string; term_type: string }> }>('/api/aliases'),
    ]);
    setSettings(sRes.settings);
    setPaths(sRes.paths);
    setAliases(aRes.aliases);
  };

  useEffect(() => {
    void load();
  }, []);

  const updateSetting = async (key: string, val: unknown) => {
    const res = await apiSend<{ settings: Record<string, any> }>('PUT', '/api/settings', { [key]: val });
    setSettings(res.settings);
    setStatusMsg('Settings saved locally.');
  };

  const handleRestoreBackup = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const buf = await file.arrayBuffer();
    const bytes = new Uint8Array(buf);
    let bin = '';
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    const res = await apiSend<{ ok: boolean; message: string }>('POST', '/api/backup/restore', {
      data_base64: btoa(bin),
    });
    setStatusMsg(res.message);
  };

  return (
    <div className="space-y-4 max-w-5xl">
      {statusMsg && (
        <div className="px-4 py-2 rounded-lg border border-blue-500/40 bg-blue-500/10 text-xs text-blue-700 dark:text-blue-300">
          {statusMsg}
        </div>
      )}

      {/* Windows Runtime & Outbound Diagnostics */}
      <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827]">
        <DiagnosticsPanel />
      </section>

      {/* Desktop Behavior, Refresh & Schedule */}
      <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-4 text-xs">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
          Desktop Window, Refresh &amp; Remote Preferences
        </h2>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          <div>
            <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">Appearance</label>
            <select
              value={theme}
              onChange={(e) => onChangeTheme(e.target.value as ThemeMode)}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100"
            >
              <option value="dark">Dark (Windows Fluent Slate)</option>
              <option value="light">Light (Windows Fluent)</option>
              <option value="system">System (Follow Windows appearance)</option>
            </select>
          </div>

          <div>
            <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
              Background Refresh Interval (minutes)
            </label>
            <input
              type="number"
              min={5}
              max={1440}
              value={settings.refresh_interval_minutes ?? 30}
              onChange={(e) => updateSetting('refresh_interval_minutes', Number(e.target.value))}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-mono tabular-nums"
            />
          </div>

          <div>
            <label className="block font-medium text-slate-700 dark:text-slate-300 mb-1">
              Preferred Remote Hours (IST)
            </label>
            <input
              type="text"
              value={settings.preferred_hours_ist ?? '09:30-18:30'}
              onChange={(e) => setSettings((prev) => ({ ...prev, preferred_hours_ist: e.target.value }))}
              onBlur={(e) => updateSetting('preferred_hours_ist', e.target.value.trim() || '09:30-18:30')}
              placeholder="09:30-18:30"
              className="w-full px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-900 dark:text-slate-100 font-mono tabular-nums"
            />
          </div>
        </div>

        <div className="space-y-2.5 pt-1 text-slate-700 dark:text-slate-300">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={settings.close_to_tray !== false}
              onChange={(e) => updateSetting('close_to_tray', e.target.checked)}
            />
            <span>Minimize to Windows notification tray when closing the desktop window</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(settings.refresh_paused)}
              onChange={(e) => updateSetting('refresh_paused', e.target.checked)}
            />
            <span>Pause scheduled background refreshes</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={Boolean(settings.startup_at_signin)}
              onChange={(e) => updateSetting('startup_at_signin', e.target.checked)}
            />
            <span>Start Job Hunter automatically at Windows sign-in</span>
          </label>
          <p className="text-slate-500 dark:text-slate-400">
            Scheduled updates run locally in the background while your PC is awake (even when minimized to tray) and automatically pause during sleep or shutdown, resuming on wake or next launch.
          </p>
        </div>

        {/* Opt-in Notifications */}
        <div className="pt-3 border-t border-slate-200 dark:border-slate-800 space-y-3">
          <label className="flex items-center gap-2 cursor-pointer font-medium text-slate-900 dark:text-slate-100">
            <input
              type="checkbox"
              checked={Boolean(settings.notifications_enabled)}
              onChange={(e) => updateSetting('notifications_enabled', e.target.checked)}
            />
            <span>Enable desktop alerts for high-match openings (opt-in)</span>
          </label>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-slate-600 dark:text-slate-400 mb-1">Quiet Hours (IST)</label>
              <input
                type="text"
                value={settings.quiet_hours_ist ?? '22:00-08:00'}
                onChange={(e) => setSettings((prev) => ({ ...prev, quiet_hours_ist: e.target.value }))}
                onBlur={(e) => updateSetting('quiet_hours_ist', e.target.value.trim() || '22:00-08:00')}
                placeholder="22:00-08:00"
                className="w-full px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono tabular-nums"
              />
            </div>
            <div>
              <label className="block text-slate-600 dark:text-slate-400 mb-1">
                Minimum Match Score to Alert (0-100)
              </label>
              <input
                type="number"
                min={0}
                max={100}
                value={settings.notify_min_score ?? 75}
                onChange={(e) => updateSetting('notify_min_score', Number(e.target.value))}
                className="w-full px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 font-mono tabular-nums"
              />
            </div>
          </div>
        </div>
      </section>

      {/* Database Backup, Recovery & Logs */}
      <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3 text-xs">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Database Backup, Recovery &amp; Logs</h2>
        <div className="font-mono text-[11px] text-slate-500 dark:text-slate-400 space-y-1">
          <div>Database: {paths.db}</div>
          <div>Logs folder: {paths.logs}</div>
          <div>Backups folder: {paths.backups}</div>
        </div>
        <div className="flex flex-wrap items-center gap-2.5 pt-1">
          <button
            type="button"
            onClick={() => apiDownloadBlob('GET', '/api/backup/download', 'jobhunter_backup.db')}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-medium"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Download backup (.db)</span>
          </button>
          <label className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800">
            <Upload className="w-3.5 h-3.5" />
            <span>Restore backup (.db)</span>
            <input type="file" accept=".db,.sqlite" onChange={handleRestoreBackup} className="hidden" />
          </label>
          <button
            type="button"
            onClick={async () => {
              const res = await apiSend<{ rebuilt_count: number }>('POST', '/api/system/rebuild-index', {});
              setStatusMsg(`Rebuilt FTS5 search index across ${res.rebuilt_count} stored vacancies.`);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Rebuild search index</span>
          </button>
          <button
            type="button"
            onClick={async () => {
              const res = await apiSend<{ path: string }>('POST', '/api/system/open-logs', {});
              setStatusMsg(`Logs directory: ${res.path}`);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <FolderOpen className="w-3.5 h-3.5" />
            <span>Open logs folder</span>
          </button>
        </div>
      </section>

      {/* Editable Normalization Alias Dictionary */}
      <section className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] space-y-3 text-xs">
        <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Editable Normalization Alias Dictionary</h2>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={newAliasTerm}
            onChange={(e) => setNewAliasTerm(e.target.value)}
            placeholder="Raw alias (e.g. k8s)"
            className="px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
          />
          <input
            type="text"
            value={newAliasCanon}
            onChange={(e) => setNewAliasCanon(e.target.value)}
            placeholder="Canonical name (e.g. Kubernetes)"
            className="px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
          />
          <button
            type="button"
            onClick={async () => {
              if (!newAliasTerm.trim() || !newAliasCanon.trim()) return;
              await apiSend('POST', '/api/aliases', { term: newAliasTerm.trim(), canonical: newAliasCanon.trim() });
              setNewAliasTerm('');
              setNewAliasCanon('');
              await load();
            }}
            className="px-3 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white font-medium"
          >
            Add alias
          </button>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 max-h-56 overflow-y-auto pt-1">
          {aliases.map((a) => (
            <div key={a.term} className="flex items-center justify-between px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800">
              <span className="truncate"><span className="font-mono">{a.term}</span> → <strong>{a.canonical}</strong></span>
              <button
                type="button"
                onClick={async () => {
                  await apiSend('DELETE', `/api/aliases/${encodeURIComponent(a.term)}`);
                  await load();
                }}
                title="Remove alias"
                className="text-slate-400 hover:text-red-500 ml-2"
              >
                <RotateCcw className="w-3 h-3" />
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
