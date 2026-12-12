'use client';

import { useEffect, useState } from 'react';
import { apiRequest } from '@/lib/api';

interface Capability {
  id: string;
  label: string;
  category: string;
}

export default function LicenseCenterPage() {
  const [catalog, setCatalog] = useState<Capability[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [maxSlots, setMaxSlots] = useState(3);
  const [activationKey, setActivationKey] = useState('');
  const [deviceId, setDeviceId] = useState('win-workstation-01');
  const [message, setMessage] = useState('');

  useEffect(() => {
    apiRequest<{ capabilities: Capability[] }>('/api/v1/catalog/capabilities')
      .then((d) => setCatalog(d.capabilities))
      .catch(() => {});
    apiRequest<{ subscription: { max_slots: number; selected_features: string[] } | null }>(
      '/api/v1/me/subscription',
    )
      .then((d) => {
        if (d.subscription) {
          setMaxSlots(d.subscription.max_slots);
          setSelected(d.subscription.selected_features);
        }
      })
      .catch(() => {});
  }, []);

  function toggleCap(id: string) {
    setSelected((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= maxSlots) return prev;
      return [...prev, id];
    });
  }

  async function saveSelection() {
    try {
      const res = await apiRequest<{ selected_features: string[] }>('/api/v1/me/entitlements/selection', {
        method: 'PUT',
        body: JSON.stringify({ features: selected }),
      });
      setMessage(`Saqlandi (${res.selected_features.length}/${maxSlots} slot).`);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Xatolik');
    }
  }

  async function activateCode() {
    try {
      await apiRequest('/api/v1/licenses/activate', {
        method: 'POST',
        body: JSON.stringify({ activation_key: activationKey, device_id: deviceId }),
      });
      setMessage('Aktivatsiya kodi qurilmaga muvaffaqiyatli bog‘landi.');
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Aktivatsiya xatosi');
    }
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold text-white">Litsenziya markazi</h1>
        <p className="mt-1 text-sm text-slate-400">
          Tanlangan funksiyalar: {selected.length} / {maxSlots} (maksimal 12 ta).
        </p>
      </div>
      {message && <div className="rounded-lg border border-blue-500/40 bg-blue-950/30 p-3 text-sm text-blue-200">{message}</div>}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6 space-y-4">
        <h2 className="font-semibold text-white">Aktivatsiya kodini ulash</h2>
        <div className="grid gap-3 md:grid-cols-3">
          <input
            placeholder="KP-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX"
            value={activationKey}
            onChange={(e) => setActivationKey(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <input
            placeholder="Qurilma ID"
            value={deviceId}
            onChange={(e) => setDeviceId(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <button
            type="button"
            onClick={activateCode}
            className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white"
          >
            Faollashtirish
          </button>
        </div>
      </div>
      <div className="space-y-4">
        <h2 className="font-semibold text-white">Funksiya katalogi</h2>
        <div className="grid gap-3 md:grid-cols-3">
          {catalog.map((cap) => {
            const active = selected.includes(cap.id);
            return (
              <button
                key={cap.id}
                type="button"
                onClick={() => toggleCap(cap.id)}
                className={`rounded-xl border p-4 text-left transition ${
                  active
                    ? 'border-blue-500 bg-blue-950/40 text-white'
                    : 'border-slate-800 bg-slate-900/60 text-slate-300 hover:border-slate-600'
                }`}
              >
                <div className="text-xs font-mono text-blue-400">{cap.id}</div>
                <div className="mt-1 font-medium">{cap.label}</div>
              </button>
            );
          })}
        </div>
        <button
          type="button"
          onClick={saveSelection}
          className="rounded-lg bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white"
        >
          Tanlovni saqlash
        </button>
      </div>
    </div>
  );
}
