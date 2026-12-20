import React, { useEffect, useState } from 'react';
import { HardDriveDownload, Shield, UserPlus } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { apiRequest, formatBytes } from '../lib/api';
import type { StoreSettings, User, UserRole } from '../types';
import {
  AlertBanner,
  Badge,
  Button,
  LoadingState,
  SectionCard,
} from '../components/common/UI';

export const SettingsPage: React.FC = () => {
  const { user } = useAuth();
  const isOwner = user?.role === 'OWNER';

  const [store, setStore] = useState<StoreSettings | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [backups, setBackups] = useState<{ filename: string; size_bytes: number; modified_at: string }[]>([]);
  const [auditLogs, setAuditLogs] = useState<{ id: number; user_email: string; action: string; resource_type: string; created_at: string }[]>([]);
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const [newEmail, setNewEmail] = useState('');
  const [newName, setNewName] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newRole, setNewRole] = useState<UserRole>('MANAGER');

  const load = async () => {
    setLoading(true);
    try {
      const s = await apiRequest<StoreSettings>('/settings/store');
      setStore(s);
      if (isOwner) {
        const [u, b, a] = await Promise.all([
          apiRequest<User[]>('/auth/users'),
          apiRequest<typeof backups>('/settings/backups'),
          apiRequest<typeof auditLogs>('/settings/audit-logs?limit=40'),
        ]);
        setUsers(u);
        setBackups(b);
        setAuditLogs(a);
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSaveStore = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!store) return;
    setMsg(null);
    try {
      await apiRequest('/settings/store', {
        method: 'PUT',
        body: JSON.stringify(store),
      });
      setMsg({ type: 'success', text: 'Store settings saved.' });
    } catch (err) {
      setMsg({ type: 'error', text: err instanceof Error ? err.message : 'Save failed.' });
    }
  };

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiRequest('/auth/users', {
        method: 'POST',
        body: JSON.stringify({
          email: newEmail,
          full_name: newName,
          password: newPassword,
          role: newRole,
        }),
      });
      setNewEmail('');
      setNewName('');
      setNewPassword('');
      setMsg({ type: 'success', text: 'User account created.' });
      await load();
    } catch (err) {
      setMsg({ type: 'error', text: err instanceof Error ? err.message : 'Could not create user.' });
    }
  };

  const handleBackup = async () => {
    setMsg(null);
    try {
      const res = await apiRequest<{ filename: string; engine: string }>('/settings/backup', {
        method: 'POST',
      });
      setMsg({ type: 'success', text: `Backup created (${res.engine}): ${res.filename}` });
      await load();
    } catch (err) {
      setMsg({ type: 'error', text: err instanceof Error ? err.message : 'Backup failed.' });
    }
  };

  if (loading || !store) return <LoadingState message="Loading settings..." />;

  return (
    <div className="space-y-6">
      {msg && (
        <AlertBanner variant={msg.type === 'error' ? 'error' : 'success'}>{msg.text}</AlertBanner>
      )}

      {/* Store Profile */}
      <SectionCard title="Retailer Profile & Data Flags" subtitle="Location and currency settings for this single-retailer platform">
        <form onSubmit={handleSaveStore} className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
          <div>
            <label className="block mb-1 text-slate-500">Business Name</label>
            <input
              type="text"
              disabled={!isOwner}
              value={store.business_name}
              onChange={(e) => setStore({ ...store, business_name: e.target.value })}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-2"
            />
          </div>
          <div>
            <label className="block mb-1 text-slate-500">Country</label>
            <input
              type="text"
              disabled={!isOwner}
              value={store.country}
              onChange={(e) => setStore({ ...store, country: e.target.value })}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-2"
            />
          </div>
          <div>
            <label className="block mb-1 text-slate-500">Currency (ISO)</label>
            <input
              type="text"
              disabled={!isOwner}
              maxLength={3}
              value={store.currency}
              onChange={(e) => setStore({ ...store, currency: e.target.value.toUpperCase() })}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-2"
            />
          </div>
          <div>
            <label className="block mb-1 text-slate-500">Timezone</label>
            <input
              type="text"
              disabled={!isOwner}
              value={store.timezone_name}
              onChange={(e) => setStore({ ...store, timezone_name: e.target.value })}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-2"
            />
          </div>
          <label className="flex items-center gap-2 text-slate-700 dark:text-slate-300">
            <input
              type="checkbox"
              disabled={!isOwner}
              checked={store.has_stock_data}
              onChange={(e) => setStore({ ...store, has_stock_data: e.target.checked })}
            />
            Stock availability dataset is connected
          </label>
          <label className="flex items-center gap-2 text-slate-700 dark:text-slate-300">
            <input
              type="checkbox"
              disabled={!isOwner}
              checked={store.has_footfall_data}
              onChange={(e) => setStore({ ...store, has_footfall_data: e.target.checked })}
            />
            Visitor counter / footfall dataset is connected
          </label>
          {isOwner && (
            <div className="sm:col-span-2">
              <Button size="sm" type="submit">Save Store Settings</Button>
            </div>
          )}
        </form>
      </SectionCard>

      {isOwner && (
        <>
          {/* User Management */}
          <SectionCard
            title="User Access Control"
            subtitle="Manage OWNER, MANAGER, and FINANCE accounts"
            action={<Shield className="h-4 w-4 text-indigo-500" />}
          >
            <form onSubmit={handleCreateUser} className="mb-5 flex flex-wrap items-end gap-3 text-xs">
              <input
                type="text"
                required
                placeholder="Full name"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-1.5"
              />
              <input
                type="email"
                required
                placeholder="user@example.com"
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-1.5"
              />
              <input
                type="password"
                required
                minLength={8}
                placeholder="Min 8 chars"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-1.5"
              />
              <select
                value={newRole}
                onChange={(e) => setNewRole(e.target.value as UserRole)}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 px-2.5 py-1.5"
              >
                <option value="MANAGER">MANAGER</option>
                <option value="FINANCE">FINANCE</option>
                <option value="OWNER">OWNER</option>
              </select>
              <Button size="sm" type="submit">
                <UserPlus className="h-3.5 w-3.5" />
                Add User
              </Button>
            </form>

            <div className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
              {users.map((u) => (
                <div key={u.id} className="flex items-center justify-between py-2.5">
                  <div>
                    <p className="font-medium text-slate-900 dark:text-white">{u.full_name}</p>
                    <p className="text-slate-500">{u.email}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant="indigo">{u.role}</Badge>
                    <Badge variant={u.is_active ? 'success' : 'danger'}>
                      {u.is_active ? 'Active' : 'Disabled'}
                    </Badge>
                  </div>
                </div>
              ))}
            </div>
          </SectionCard>

          {/* Database Backups */}
          <SectionCard
            title="Database Backups"
            subtitle="Create atomic local snapshots (use managed backups in PostgreSQL cloud hosting)"
            action={
              <Button size="sm" onClick={handleBackup}>
                <HardDriveDownload className="h-3.5 w-3.5" />
                Create Backup
              </Button>
            }
          >
            {backups.length === 0 ? (
              <p className="text-xs text-slate-500">No backups created yet.</p>
            ) : (
              <div className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
                {backups.map((b) => (
                  <div key={b.filename} className="flex items-center justify-between py-2">
                    <span className="font-mono">{b.filename}</span>
                    <span className="text-slate-500">{formatBytes(b.size_bytes)}</span>
                  </div>
                ))}
              </div>
            )}
          </SectionCard>

          {/* Audit Logs */}
          <SectionCard title="Security & Mutation Audit Log" subtitle="Latest 40 recorded actions">
            <div className="max-h-72 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800 text-xs">
              {auditLogs.map((a) => (
                <div key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <div className="flex items-center gap-2">
                    <Badge>{a.action}</Badge>
                    <span className="text-slate-700 dark:text-slate-300">{a.user_email}</span>
                    {a.resource_type && <span className="text-slate-400">({a.resource_type})</span>}
                  </div>
                  <span className="font-mono text-[11px] text-slate-400">{a.created_at.slice(0, 19).replace('T', ' ')}</span>
                </div>
              ))}
            </div>
          </SectionCard>
        </>
      )}
    </div>
  );
};
