import { useMemo, useState } from 'react';
import { Check, Copy, Download, FileCode2 } from 'lucide-react';
import { formatBytes } from '../lib/oauthOrigin';

interface CodeViewerProps {
  filePath: string | null;
  content: string;
  size: number;
  isBinary: boolean;
  loading: boolean;
  error: string | null;
}

export function CodeViewer({
  filePath,
  content,
  size,
  isBinary,
  loading,
  error,
}: CodeViewerProps) {
  const [copied, setCopied] = useState(false);

  const lines = useMemo(() => {
    if (!content) return [];
    return content.split('\n');
  }, [content]);

  const handleCopy = async () => {
    if (!content) return;
    try {
      await navigator.clipboard.writeText(content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore clipboard errors
    }
  };

  const handleDownload = () => {
    if (!filePath || !content) return;
    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filePath.split('/').pop() || 'file.txt';
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!filePath) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-8 text-center">
        <FileCode2 className="h-8 w-8 text-slate-300 dark:text-slate-700" />
        <h3 className="mt-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
          Fayl tanlanmagan
        </h3>
        <p className="mt-1 max-w-sm text-xs text-slate-500 dark:text-slate-400">
          Kod tarkibini ko‘rish uchun chapdagi fayllar daraxtidan istalgan faylni tanlang.
        </p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col bg-white dark:bg-slate-950">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-2.5 dark:border-slate-800">
        <div className="flex min-w-0 items-center gap-2 text-xs text-slate-600 dark:text-slate-400">
          <span className="truncate font-mono font-medium text-slate-900 dark:text-slate-100">
            {filePath}
          </span>
          <span aria-hidden="true">·</span>
          <span className="shrink-0 font-mono tabular-nums">{formatBytes(size)}</span>
          {!isBinary && lines.length > 0 && (
            <>
              <span aria-hidden="true">·</span>
              <span className="shrink-0 font-mono tabular-nums">{lines.length} qator</span>
            </>
          )}
        </div>

        {!isBinary && !loading && !error && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-800 dark:text-slate-200 dark:hover:bg-slate-900 whitespace-nowrap"
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? 'Nusxalandi' : 'Nusxalash'}
            </button>
            <button
              type="button"
              onClick={handleDownload}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-800 dark:text-slate-200 dark:hover:bg-slate-900 whitespace-nowrap"
            >
              <Download className="h-3.5 w-3.5" />
              Yuklab olish
            </button>
          </div>
        )}
      </div>

      <div className="flex-1 overflow-auto">
        {loading ? (
          <div className="space-y-2 p-4">
            {Array.from({ length: 12 }).map((_, i) => (
              <div
                key={i}
                className="h-4 animate-pulse rounded bg-slate-100 dark:bg-slate-900"
                style={{ width: `${55 + ((i * 13) % 40)}%` }}
              />
            ))}
          </div>
        ) : error ? (
          <div className="p-6 text-sm text-red-600 dark:text-red-400">{error}</div>
        ) : isBinary ? (
          <div className="p-8 text-center text-xs text-slate-500 dark:text-slate-400">
            Bu fayl binar (rasm, shrift yoki arxiv) formatida bo‘lgani uchun matn ko‘rinishida ochilmaydi.
          </div>
        ) : (
          <table className="w-full border-collapse font-mono text-[12.5px] leading-relaxed">
            <tbody>
              {lines.map((line, idx) => (
                <tr
                  key={idx}
                  className="hover:bg-slate-50 dark:hover:bg-slate-900/60"
                >
                  <td className="w-12 select-none border-r border-slate-100 px-3 py-0.5 text-right text-[11px] text-slate-400 tabular-nums dark:border-slate-800/80">
                    {idx + 1}
                  </td>
                  <td className="whitespace-pre px-4 py-0.5 text-slate-800 dark:text-slate-200">
                    {line || ' '}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
