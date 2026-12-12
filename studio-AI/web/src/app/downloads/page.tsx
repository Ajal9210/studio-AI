'use client';

import { useEffect, useState } from 'react';
import { API_BASE, getSafeDownloadHref } from '@/lib/api';

interface ReleaseMeta {
  channel: string;
  version: string;
  download_url: string;
  sha256: string;
  size_bytes: number;
}

export default function DownloadsPage() {
  const [channel, setChannel] = useState<'stable' | 'beta'>('stable');
  const [release, setRelease] = useState<ReleaseMeta>({
    channel: 'stable',
    version: '1.0.0',
    download_url: '/downloads/StudioAI-Setup-1.0.0.exe',
    sha256: 'pending-release-signing',
    size_bytes: 0,
  });

  useEffect(() => {
    fetch(`${API_BASE}/api/v1/releases/latest?channel=${channel}`, { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data && typeof data.version === 'string') {
          setRelease(data);
        }
      })
      .catch(() => {});
  }, [channel]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold text-white">Studio AI Desktop yuklab olish</h1>
          <p className="text-slate-400">
            Windows 10/11 (64-bit) PyInstaller + Inno Setup o‘rnatuvchisi va Premiere CEP paneli.
          </p>
        </div>
        <div className="flex gap-2">
          {(['stable', 'beta'] as const).map((ch) => (
            <button
              key={ch}
              type="button"
              onClick={() => setChannel(ch)}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold uppercase ${
                channel === ch ? 'bg-blue-600 text-white' : 'bg-slate-800 text-slate-300'
              }`}
            >
              {ch}
            </button>
          ))}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-lg font-semibold text-white">
              StudioAI-Setup-{release.version}-win64.exe
            </h2>
            <p className="text-xs text-slate-400">
              Ed25519 imzolangan manifest + SHA-256 tekshiruvi + atomik rollback yangilagichi
            </p>
          </div>
          <span className="rounded bg-blue-600/20 px-3 py-1 text-xs font-mono text-blue-300">
            v{release.version} · {release.channel}
          </span>
        </div>

        <div className="rounded-lg bg-slate-950/90 p-3 font-mono text-xs text-slate-300 space-y-1">
          <div>URL: {release.download_url}</div>
          <div className="break-all">SHA-256: {release.sha256}</div>
          <div>
            Hajmi: {release.size_bytes > 0 ? `${(release.size_bytes / 1048576).toFixed(1)} MB` : 'Standart paket'}
          </div>
        </div>

        <div className="flex flex-wrap gap-3">
          <a
            href={getSafeDownloadHref(release.download_url)}
            rel="noopener noreferrer"
            className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-500"
          >
            O‘rnatuvchini yuklab olish
          </a>
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-6 space-y-2 text-sm text-slate-300">
        <h3 className="font-semibold text-white">Premiere Pro CEP panelini ulash</h3>
        <p className="text-xs text-slate-400">
          O‘rnatuvchidan so‘ng yoki qo‘lda <code className="text-blue-300">installer/install_cep_panel.ps1</code> skriptini ishga tushiring.
          Desktop ilovasi ishga tushganda pairing token avtomatik saqlanadi.
        </p>
      </div>
    </div>
  );
}
