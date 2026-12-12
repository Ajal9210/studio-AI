import { useState } from 'react';
import { Check, Copy, ExternalLink, X } from 'lucide-react';

interface OAuthSetupModalProps {
  open: boolean;
  onClose: () => void;
}

export function OAuthSetupModal({ open, onClose }: OAuthSetupModalProps) {
  const [copied, setCopied] = useState(false);

  if (!open) return null;

  const callbackUrl = `${window.location.origin}/auth/callback`;

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(callbackUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="oauth-setup-title"
    >
      <div className="w-full max-w-xl rounded-xl border border-slate-200 bg-white p-6 text-slate-900 shadow-xl dark:border-slate-800 dark:bg-slate-900 dark:text-slate-100">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="oauth-setup-title" className="text-lg font-semibold">
              GitHub OAuth Ulash Yo‘riqnomasi
            </h2>
            <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
              Shaxsiy va yopiq repozitoriylaringizni ulash uchun GitHub OAuth ilovangiz kalitlarini sozlang.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Yopish"
            className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 dark:hover:bg-slate-800 dark:hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <ol className="mt-5 space-y-4 text-sm text-slate-700 dark:text-slate-300">
          <li>
            <span className="font-semibold text-slate-900 dark:text-slate-100">
              1. GitHub Developer Settings sahifasini oching:
            </span>{' '}
            <span className="text-slate-600 dark:text-slate-400">
              Yangi OAuth App yarating (<span className="font-mono text-xs">github.com/settings/developers</span>).
            </span>
          </li>

          <li>
            <span className="font-semibold text-slate-900 dark:text-slate-100">
              2. Authorization Callback URL maydoniga ushbu manzilni kiriting:
            </span>
            <div className="mt-2 flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 dark:border-slate-800 dark:bg-slate-950">
              <code className="truncate font-mono text-xs text-slate-800 dark:text-slate-200">
                {callbackUrl}
              </code>
              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700 whitespace-nowrap"
              >
                {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? 'Nusxalandi' : 'Nusxalash'}
              </button>
            </div>
          </li>

          <li>
            <span className="font-semibold text-slate-900 dark:text-slate-100">
              3. AI Studio Secrets paneliga kalitlarni qo‘shing:
            </span>
            <div className="mt-1.5 space-y-1 text-xs text-slate-600 dark:text-slate-400">
              <p>
                <span className="font-mono font-semibold text-slate-800 dark:text-slate-200">GITHUB_CLIENT_ID</span> — OAuth ilovangizning Client ID qiymati
              </p>
              <p>
                <span className="font-mono font-semibold text-slate-800 dark:text-slate-200">GITHUB_CLIENT_SECRET</span> — OAuth ilovangizning Client Secret qiymati
              </p>
            </div>
          </li>

          <li>
            <span className="font-semibold text-slate-900 dark:text-slate-100">
              4. Tayyor bo‘lgach, “GitHub bilan ulash” tugmasini qayta bosing.
            </span>{' '}
            Ungacha istalgan ommaviy GitHub havolasini kiritib loyihani darhol tekshirishingiz mumkin.
          </li>
        </ol>

        <div className="mt-6 flex items-center justify-end gap-3 border-t border-slate-200 pt-4 dark:border-slate-800">
          <a
            href="https://github.com/settings/developers"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800 whitespace-nowrap"
          >
            GitHub Developers
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-blue-700 whitespace-nowrap"
          >
            Tushunarli
          </button>
        </div>
      </div>
    </div>
  );
}
