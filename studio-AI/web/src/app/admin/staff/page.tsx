'use client';

import { useState } from 'react';
import { apiRequest } from '@/lib/api';

export default function StaffAdminPage() {
  const [accountId, setAccountId] = useState('');
  const [paymentRef, setPaymentRef] = useState('');
  const [addonPacks, setAddonPacks] = useState(0);
  const [issuedKey, setIssuedKey] = useState('');
  const [error, setError] = useState('');

  async function issueSubscription(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    try {
      const res = await apiRequest<{ activation_key: string }>('/api/v1/admin/subscriptions', {
        method: 'POST',
        body: JSON.stringify({
          account_id: accountId,
          plan: 'yearly',
          days: 365,
          addon_packs: addonPacks,
          payment_reference: paymentRef,
        }),
      });
      setIssuedKey(res.activation_key);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Staff huquqi kerak');
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold text-white">Staff Admin · Xodimlar boshqaruvi</h1>
      <form onSubmit={issueSubscription} className="max-w-lg space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-6">
        <input
          required
          placeholder="Account ID"
          value={accountId}
          onChange={(e) => setAccountId(e.target.value)}
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        />
        <input
          required
          placeholder="Payment Reference"
          value={paymentRef}
          onChange={(e) => setPaymentRef(e.target.value)}
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        />
        <input
          type="number"
          min={0}
          max={3}
          value={addonPacks}
          onChange={(e) => setAddonPacks(Number(e.target.value))}
          className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        />
        <button type="submit" className="rounded-lg bg-blue-600 px-5 py-2 text-sm font-semibold text-white">
          Aktivatsiya kodi yaratish
        </button>
      </form>
      {error && <p className="text-sm text-red-400">{error}</p>}
      {issuedKey && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/30 p-4 font-mono text-sm text-emerald-300">
          Bir martalik aktivatsiya kodi: {issuedKey}
        </div>
      )}
    </div>
  );
}
