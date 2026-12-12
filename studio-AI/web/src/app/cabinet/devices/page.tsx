'use client';

import { useEffect, useState } from 'react';
import { apiRequest } from '@/lib/api';

interface DeviceItem {
  device_id: string;
  device_name: string;
  status: string;
}

export default function DeviceManagerPage() {
  const [devices, setDevices] = useState<DeviceItem[]>([]);
  const [message, setMessage] = useState('');

  async function refresh() {
    try {
      const res = await apiRequest<{ devices: DeviceItem[] }>('/api/v1/me/devices');
      setDevices(res.devices);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Yuklanmadi');
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  async function deactivate(deviceId: string) {
    await apiRequest(`/api/v1/me/devices/${encodeURIComponent(deviceId)}/deactivate`, {
      method: 'POST',
    });
    setMessage(`${deviceId} o‘chirildi.`);
    refresh();
  }

  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold text-white">Qurilmalar boshqaruvi</h1>
      {message && <p className="text-sm text-blue-300">{message}</p>}
      <div className="space-y-3">
        {devices.map((d) => (
          <div key={d.device_id} className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <div>
              <div className="font-semibold text-white">{d.device_name}</div>
              <div className="text-xs font-mono text-slate-400">{d.device_id} · {d.status}</div>
            </div>
            {d.status === 'active' && (
              <button
                type="button"
                onClick={() => deactivate(d.device_id)}
                className="rounded-lg bg-red-600/20 px-3 py-1.5 text-xs font-medium text-red-300 hover:bg-red-600/30"
              >
                O‘chirish
              </button>
            )}
          </div>
        ))}
        {devices.length === 0 && <p className="text-sm text-slate-400">Hali faol qurilma yo‘q.</p>}
      </div>
    </div>
  );
}
