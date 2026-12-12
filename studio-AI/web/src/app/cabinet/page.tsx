'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { apiRequest, logoutSession } from '@/lib/api';

interface UserInfo {
  email: string;
  full_name: string;
  role: string;
  email_verified?: boolean;
}

interface SubInfo {
  plan: string;
  status: string;
  max_slots: number;
  max_devices: number;
  ai_credits_remaining: number;
}

export default function CabinetPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserInfo | null>(null);
  const [sub, setSub] = useState<SubInfo | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([
      apiRequest<UserInfo>('/api/v1/me'),
      apiRequest<{ subscription: SubInfo | null }>('/api/v1/me/subscription'),
    ])
      .then(([u, s]) => {
        setUser(u);
        setSub(s.subscription);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Tizimga kiring'));
  }, []);

  async function handleVerifyRequest() {
    setBusy(true);
    setNotice('');
    setError('');
    try {
      const res = await apiRequest<{ ok: boolean; verification_token?: string }>(
        '/api/v1/auth/verify-email/request',
        { method: 'POST' },
      );
      setNotice(
        res.verification_token
          ? `Mahalliy tasdiqlash tokeni: ${res.verification_token}`
          : 'Emailni tasdiqlash so‘rovi yuborildi. Pochta manzilingizni tekshiring.',
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'So‘rov yuborilmadi');
    } finally {
      setBusy(false);
    }
  }

  async function handleLogout() {
    await logoutSession();
    setUser(null);
    setSub(null);
    router.push('/auth');
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
        <h1 className="text-3xl font-bold text-white">Foydalanuvchi kabineti</h1>
        {user && (
          <button
            type="button"
            onClick={handleLogout}
            className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-medium text-slate-200 hover:border-slate-500"
          >
            Tizimdan chiqish
          </button>
        )}
      </div>

      {error && (
        <p className="rounded-lg border border-amber-500/40 bg-amber-950/30 p-3 text-sm text-amber-200">
          {error}
        </p>
      )}
      {notice && (
        <p className="rounded-lg border border-emerald-500/40 bg-emerald-950/30 p-3 text-sm text-emerald-200 break-all">
          {notice}
        </p>
      )}

      {user && (
        <div className="grid gap-4 md:grid-cols-3">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="text-xs text-slate-400">Profil</div>
            <div className="mt-1 font-semibold text-white">{user.full_name}</div>
            <div className="text-xs text-slate-400">
              {user.email} · {user.role}
            </div>
            <div className="mt-2 text-xs text-slate-300">
              {user.email_verified ? 'Email tasdiqlangan' : 'Email tasdiqlanmagan'}
            </div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="text-xs text-slate-400">Obuna holati</div>
            <div className="mt-1 font-semibold text-white">
              {sub ? `${sub.plan} (${sub.status})` : 'Faol obuna yo‘q'}
            </div>
            <div className="text-xs text-slate-400">
              Slotlar: {sub?.max_slots ?? 3} · Qurilmalar: {sub?.max_devices ?? 1}
            </div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="text-xs text-slate-400">AI Kreditlar (Carry-over)</div>
            <div className="mt-1 font-mono text-2xl font-bold tabular-nums text-blue-400">
              {sub?.ai_credits_remaining ?? 0}
            </div>
          </div>
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        <Link
          href="/cabinet/licenses"
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-500"
        >
          Litsenziya markazi (3–12 funksiya)
        </Link>
        <Link
          href="/cabinet/devices"
          className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-medium text-slate-200 hover:border-slate-500"
        >
          Qurilmalar boshqaruvi
        </Link>
        {user && !user.email_verified && (
          <button
            type="button"
            disabled={busy}
            onClick={handleVerifyRequest}
            className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-medium text-slate-200 hover:border-slate-500 disabled:opacity-50"
          >
            {busy ? 'Yuborilmoqda...' : 'Emailni tasdiqlash'}
          </button>
        )}
      </div>
    </div>
  );
}
