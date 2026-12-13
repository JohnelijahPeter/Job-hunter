import React, { useEffect, useState } from 'react';
import { AlertTriangle, Pause, Play, Archive, Plus, X } from 'lucide-react';
import { apiSend } from '../api';
import type { RoleItem } from '../types';

interface AddRoleModalProps {
  mode: 'add' | 'manage';
  roles: RoleItem[];
  categories: string[];
  onClose: () => void;
  onRolesUpdated: (roles: RoleItem[], addedRoleId?: string) => void;
}

interface Collision {
  role_id: string;
  role_name: string;
  match_on: string;
  term: string;
}

export const AddRoleModal: React.FC<AddRoleModalProps> = ({
  mode: initialMode,
  roles,
  categories,
  onClose,
  onRolesUpdated,
}) => {
  const [tab, setTab] = useState<'add' | 'manage'>(initialMode);
  const [name, setName] = useState('');
  const [category, setCategory] = useState(categories[1] || 'Cloud');
  const [aliasesRaw, setAliasesRaw] = useState('');
  const [requiredRaw, setRequiredRaw] = useState('');
  const [excludedRaw, setExcludedRaw] = useState('');
  const [collisions, setCollisions] = useState<Collision[]>([]);
  const [collisionChoice, setCollisionChoice] = useState<'distinct' | 'merge_alias'>('distinct');
  const [mergeTargetId, setMergeTargetId] = useState<string>('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editingRoleId, setEditingRoleId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState('');

  useEffect(() => {
    const trimmed = name.trim();
    if (!trimmed) {
      setCollisions([]);
      return;
    }
    const aliases = aliasesRaw.split(',').map((s) => s.trim()).filter(Boolean);
    const timer = setTimeout(async () => {
      try {
        const res = await apiSend<{ collisions: Collision[] }>('POST', '/api/roles/check-collision', {
          name: trimmed,
          aliases,
        });
        setCollisions(res.collisions);
        if (res.collisions.length > 0 && !mergeTargetId) {
          setMergeTargetId(res.collisions[0].role_id);
        }
      } catch {
        // Ignore transient collision check errors
      }
    }, 200);
    return () => clearTimeout(timer);
  }, [name, aliasesRaw, mergeTargetId]);

  const handleSaveAndSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Enter a role title.');
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const aliases = aliasesRaw.split(',').map((s) => s.trim()).filter(Boolean);
      const required_cues = requiredRaw.split(',').map((s) => s.trim()).filter(Boolean);
      const excluded_cues = excludedRaw.split(',').map((s) => s.trim()).filter(Boolean);

      const res = await apiSend<{ role_id?: string; merged_into?: string; roles: RoleItem[] }>(
        'POST',
        '/api/roles',
        {
          name: name.trim(),
          category,
          aliases,
          required_cues,
          excluded_cues,
          collision_resolution: collisions.length > 0 ? collisionChoice : 'distinct',
          merge_target_role_id: collisions.length > 0 && collisionChoice === 'merge_alias' ? mergeTargetId : null,
          save_and_search: true,
        },
      );
      onRolesUpdated(res.roles, res.role_id || res.merged_into);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save role.');
    } finally {
      setSaving(false);
    }
  };

  const handleStateChange = async (role: RoleItem, newState: 'enabled' | 'paused' | 'archived') => {
    try {
      const res = await apiSend<{ roles: RoleItem[] }>('PATCH', `/api/roles/${role.id}`, { state: newState });
      onRolesUpdated(res.roles);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update role.');
    }
  };

  const handleRenameSave = async (role: RoleItem) => {
    if (!renameText.trim()) return;
    try {
      const res = await apiSend<{ roles: RoleItem[] }>('PATCH', `/api/roles/${role.id}`, { name: renameText.trim() });
      setEditingRoleId(null);
      onRolesUpdated(res.roles);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to rename role.');
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 backdrop-blur-xs p-4" role="dialog" aria-modal="true" aria-label="Role Catalog">
      <div className="w-full max-w-2xl rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] shadow-2xl overflow-hidden flex flex-col max-h-[88vh]">
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setTab('add')}
              className={`px-3 py-1.5 text-xs font-medium rounded-md ${tab === 'add' ? 'bg-blue-600 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'}`}
            >
              Add role
            </button>
            <button
              type="button"
              onClick={() => setTab('manage')}
              className={`px-3 py-1.5 text-xs font-medium rounded-md ${tab === 'manage' ? 'bg-blue-600 text-white' : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'}`}
            >
              Manage roles ({roles.filter((r) => r.state !== 'archived').length})
            </button>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close role dialog"
            className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="mx-5 mt-3 px-3 py-2 rounded-lg border border-red-500/40 bg-red-500/10 text-xs text-red-700 dark:text-red-300">
            {error}
          </div>
        )}

        {tab === 'add' ? (
          <form onSubmit={handleSaveAndSearch} className="p-5 space-y-4 overflow-y-auto">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Role title
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Platform Engineer"
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
                  autoFocus
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Category group
                </label>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  {categories.map((cat) => (
                    <option key={cat} value={cat}>{cat}</option>
                  ))}
                </select>
              </div>
            </div>

            {collisions.length > 0 && (
              <div className="p-3.5 rounded-lg border border-amber-500/40 bg-amber-500/10 space-y-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-amber-800 dark:text-amber-200">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>Overlapping title or alias detected</span>
                </div>
                <p className="text-xs text-slate-700 dark:text-slate-300">
                  Matches existing role{' '}
                  <strong>{collisions[0].role_name}</strong> ({collisions[0].match_on}: &ldquo;{collisions[0].term}&rdquo;).
                  Choose whether to create a distinct role or merge it as an alias:
                </p>
                <div className="flex flex-wrap gap-3 pt-1">
                  <label className="inline-flex items-center gap-1.5 text-xs text-slate-800 dark:text-slate-200 cursor-pointer">
                    <input
                      type="radio"
                      name="collisionChoice"
                      checked={collisionChoice === 'distinct'}
                      onChange={() => setCollisionChoice('distinct')}
                    />
                    <span>Create as a distinct role</span>
                  </label>
                  <label className="inline-flex items-center gap-1.5 text-xs text-slate-800 dark:text-slate-200 cursor-pointer">
                    <input
                      type="radio"
                      name="collisionChoice"
                      checked={collisionChoice === 'merge_alias'}
                      onChange={() => setCollisionChoice('merge_alias')}
                    />
                    <span>Add as alias to {collisions[0].role_name}</span>
                  </label>
                </div>
              </div>
            )}

            <div>
              <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Optional aliases (comma-separated)
              </label>
              <input
                type="text"
                value={aliasesRaw}
                onChange={(e) => setAliasesRaw(e.target.value)}
                placeholder="e.g. Internal Developer Platform Engineer, Cloud Platform SRE"
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Required matching cues (comma-separated)
                </label>
                <input
                  type="text"
                  value={requiredRaw}
                  onChange={(e) => setRequiredRaw(e.target.value)}
                  placeholder="e.g. kubernetes, terraform, developer platform"
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Exclusions (comma-separated)
                </label>
                <input
                  type="text"
                  value={excludedRaw}
                  onChange={(e) => setExcludedRaw(e.target.value)}
                  placeholder="e.g. internship, sales"
                  className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-500"
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-3 pt-2 border-t border-slate-200 dark:border-slate-800">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 text-xs font-medium rounded-lg border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium rounded-lg bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-50"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>{saving ? 'Saving...' : 'Save and search'}</span>
              </button>
            </div>
          </form>
        ) : (
          <div className="p-5 overflow-y-auto divide-y divide-slate-200 dark:divide-slate-800">
            {roles.map((r) => (
              <div key={r.id} className="py-3 flex items-center justify-between gap-4">
                <div className="min-w-0">
                  {editingRoleId === r.id ? (
                    <div className="flex items-center gap-2">
                      <input
                        type="text"
                        value={renameText}
                        onChange={(e) => setRenameText(e.target.value)}
                        className="px-2 py-1 text-xs rounded border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                      />
                      <button
                        type="button"
                        onClick={() => handleRenameSave(r)}
                        className="px-2 py-1 text-xs rounded bg-blue-600 text-white"
                      >
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingRoleId(null)}
                        className="px-2 py-1 text-xs rounded text-slate-500"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">{r.name}</span>
                      <span className="text-xs text-slate-500 dark:text-slate-400">· {r.category}</span>
                      <span className={`text-xs font-medium ${
                        r.state === 'enabled'
                          ? 'text-emerald-600 dark:text-emerald-400'
                          : r.state === 'paused'
                          ? 'text-amber-600 dark:text-amber-400'
                          : 'text-slate-400'
                      }`}>
                        · {r.state}
                      </span>
                    </div>
                  )}
                  <div className="text-xs text-slate-500 dark:text-slate-400 truncate">
                    Aliases: {r.aliases.length ? r.aliases.join(', ') : 'None'}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => {
                      setEditingRoleId(r.id);
                      setRenameText(r.name);
                    }}
                    className="px-2 py-1 text-xs rounded border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
                  >
                    Rename
                  </button>
                  {r.state === 'enabled' ? (
                    <button
                      type="button"
                      onClick={() => handleStateChange(r, 'paused')}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs rounded border border-amber-500/40 text-amber-700 dark:text-amber-300 hover:bg-amber-500/10"
                    >
                      <Pause className="w-3 h-3" />
                      <span>Pause</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => handleStateChange(r, 'enabled')}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs rounded border border-emerald-500/40 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-500/10"
                    >
                      <Play className="w-3 h-3" />
                      <span>Activate</span>
                    </button>
                  )}
                  {r.state !== 'archived' && (
                    <button
                      type="button"
                      onClick={() => handleStateChange(r, 'archived')}
                      className="inline-flex items-center gap-1 px-2 py-1 text-xs rounded border border-slate-300 dark:border-slate-700 text-slate-500 hover:text-red-600"
                      title="Archive role (preserves past matches)"
                    >
                      <Archive className="w-3 h-3" />
                      <span>Archive</span>
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
