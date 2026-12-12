'use client';

import { useState } from 'react';
import { apiRequest } from '@/lib/api';

interface RouteResponse {
  profile_id: string;
  tier: string;
  estimated_credits: number;
  credits_remaining: number;
}

export default function WorkspacePage() {
  const [profileId, setProfileId] = useState('wedding_cinematic');
  const [clipCount, setClipCount] = useState(24);
  const [result, setResult] = useState<RouteResponse | null>(null);
  const [error, setError] = useState('');

  async function planAiRoute() {
    setError('');
    try {
      const res = await apiRequest<RouteResponse>('/api/v1/ai/route', {
        method: 'POST',
        body: JSON.stringify({ profile_id: profileId, clip_count: clipCount, camera_count: 2 }),
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Xatolik');
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold text-white">AI Workspace & Model Router</h1>
      <p className="text-slate-400">
        Vazifa murakkabligi va AI kredit balansiga qarab avtomatik model tanlash paneli.
      </p>
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6 grid gap-4 md:grid-cols-3">
        <select
          value={profileId}
          onChange={(e) => setProfileId(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        >
          <option value="wedding_cinematic">AI To‘y filmi</option>
          <option value="commercial_brand">AI Reklama</option>
          <option value="product_showcase">AI Mahsulot</option>
          <option value="social_reels">AI Ijtimoiy tarmoqlar</option>
          <option value="automotive_dynamic">AI Avtomobil</option>
          <option value="motion_design">AI Motion Dizayn</option>
          <option value="event_documentary">AI Tadbirlar</option>
          <option value="custom_flexible">AI Maxsus profil</option>
        </select>
        <input
          type="number"
          min={1}
          value={clipCount}
          onChange={(e) => setClipCount(Number(e.target.value))}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
        />
        <button
          type="button"
          onClick={planAiRoute}
          className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white"
        >
          AI Marshrutni hisoblash
        </button>
      </div>
      {error && <p className="text-sm text-red-400">{error}</p>}
      {result && (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-5 text-sm space-y-1">
          <div>Tanlangan daraja: <strong className="text-blue-400">{result.tier}</strong></div>
          <div>Sarflanadigan kredit: {result.estimated_credits}</div>
          <div>Qolgan balans: {result.credits_remaining}</div>
        </div>
      )}
    </div>
  );
}
