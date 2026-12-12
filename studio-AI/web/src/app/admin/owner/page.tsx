'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { apiRequest } from '@/lib/api';

interface SubSummary {
  subscription_id: string;
  account_id: string;
  plan: string;
  price_usd: number;
  status: string;
  max_slots: number;
  ai_credits_remaining: number;
}

interface AuditItem {
  event_id: string;
  actor_account_id: string;
  action: string;
  target_id: string;
}

export default function OwnerAdminPage() {
  const [subs, setSubs] = useState<SubSummary[]>([]);
  const [audits, setAudits] = useState<AuditItem[]>([]);
  const [staffAccountId, setStaffAccountId] = useState('');
  const [staffRole, setStaffRole] = useState<'staff' | 'customer'>('staff');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');

  async function loadAll() {
    const [s, a] = await Promise.all([
      apiRequest<{ subscriptions: SubSummary[] }>('/api/v1/admin/subscriptions'),
      apiRequest<{ events: AuditItem[] }>('/api/v1/admin/audit-events'),
    ]);
    setSubs(s.subscriptions);
    setAudits(a.events);
  }

  useEffect(() => {
    loadAll().catch((err) =>
      setError(err instanceof Error ? err.message : 'Owner huquqi talab qilinadi'),
    );
  }, []);

  async function handleRevoke(subscriptionId: string) {
    setError('');
    setNotice('');
    try {
      await apiRequest(`/api/v1/admin/subscriptions/${subscriptionId}/revoke`, { method: 'POST' });
      setNotice(`Obuna bekor qilindi: ${subscriptionId}`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Bekor qilib bo‘lmadi');
    }
  }

  async function handleRotateKey(subscriptionId: string) {
    setError('');
    setNotice('');
    try {
      const res = await apiRequest<{ activation_key: string }>(
        `/api/v1/admin/subscriptions/${subscriptionId}/rotate-key`,
        { method: 'POST' },
      );
      setNotice(`Yangi aktivatsiya kaliti: ${res.activation_key}`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Kalit yangilanmadi');
    }
  }

  async function handleRoleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setNotice('');
    try {
      await apiRequest('/api/v1/admin/staff/role', {
        method: 'POST',
        body: JSON.stringify({ account_id: staffAccountId, role: staffRole }),
      });
      setNotice(`Hisob roli yangilandi: ${staffAccountId} -> ${staffRole}`);
      setStaffAccountId('');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rolni o‘zgartirib bo‘lmadi');
    }
  }

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold text-white">Owner Admin · Karimov Production</h1>
          <p className="text-sm text-slate-400">
            To‘liq obunalar, xodimlar vakolatlari va xavfsizlik audit jurnali
          </p>
        </div>
        <Link
          href="/admin/staff"
          className="rounded-lg border border-slate-700 px-4 py-2 text-sm text-slate-200"
        >
          Staff Admin paneli
        </Link>
      </div>

      {error && <p className="text-sm text-amber-300">{error}</p>}
      {notice && <p className="text-sm text-emerald-300 font-mono">{notice}</p>}

      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
        <h2 className="font-semibold text-white mb-4">Xodim (Staff) vakolatini boshqarish</h2>
        <form onSubmit={handleRoleSubmit} className="flex flex-wrap gap-3">
          <input
            required
            placeholder="Account ID"
            value={staffAccountId}
            onChange={(e) => setStaffAccountId(e.target.value)}
            className="flex-1 min-w-52 rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <select
            value={staffRole}
            onChange={(e) => setStaffRole(e.target.value as 'staff' | 'customer')}
            className="rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          >
            <option value="staff">Staff</option>
            <option value="customer">Customer</option>
          </select>
          <button
            type="submit"
            className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-500"
          >
            Rolni saqlash
          </button>
        </form>
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
        <h2 className="font-semibold text-white mb-4">Obunalar ({subs.length})</h2>
        <div className="space-y-3 text-sm">
          {subs.map((s) => (
            <div
              key={s.subscription_id}
              className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3"
            >
              <div>
                <div className="font-mono text-white">
                  {s.account_id} · ${s.price_usd} ({s.plan})
                </div>
                <div className="text-xs text-slate-400">
                  {s.status} · {s.max_slots} slot · {s.ai_credits_remaining} cr
                </div>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => handleRotateKey(s.subscription_id)}
                  className="rounded border border-slate-700 px-3 py-1 text-xs text-slate-200 hover:bg-slate-800"
                >
                  Kalitni almashtirish
                </button>
                {s.status === 'active' && (
                  <button
                    type="button"
                    onClick={() => handleRevoke(s.subscription_id)}
                    className="rounded border border-red-800 px-3 py-1 text-xs text-red-300 hover:bg-red-950"
                  >
                    Bekor qilish
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
        <h2 className="font-semibold text-white mb-4">Audit jurnali ({audits.length})</h2>
        <div className="space-y-2 text-xs font-mono text-slate-300">
          {audits.map((ev) => (
            <div key={ev.event_id}>
              {ev.action} · target={ev.target_id} · by={ev.actor_account_id}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
