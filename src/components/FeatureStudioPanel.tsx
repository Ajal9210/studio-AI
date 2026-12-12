import { useEffect, useState, type FormEvent } from 'react';
import { Check, Copy, Download, Layers, RefreshCw } from 'lucide-react';
import type { FeatureExtensionPlan } from '../types/studio';

interface FeatureStudioPanelProps {
  repoFullName: string;
  prefilledPrompt: string;
  plan: FeatureExtensionPlan | null;
  loading: boolean;
  error: string | null;
  onGenerateFeature: (featurePrompt: string, targetEnvironment: string) => void;
}

const PRESETS = [
  'Topilgan xavfsizlik va kod kamchiliklarini tuzatish moduli',
  'Loyihani zamonaviy React + Express muhitiga ko‘chirish',
  'Foydalanuvchi rollari va autentifikatsiya tizimini qo‘shish',
  'API so‘rovlarini keshlash va tezlashtirish qatlami',
];

export function FeatureStudioPanel({
  repoFullName,
  prefilledPrompt,
  plan,
  loading,
  error,
  onGenerateFeature,
}: FeatureStudioPanelProps) {
  const [featurePrompt, setFeaturePrompt] = useState(prefilledPrompt);
  const [targetEnvironment, setTargetEnvironment] = useState('');
  const [copiedPath, setCopiedPath] = useState<string | null>(null);

  useEffect(() => {
    if (prefilledPrompt) {
      setFeaturePrompt(prefilledPrompt);
    }
  }, [prefilledPrompt]);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!featurePrompt.trim() || loading) return;
    onGenerateFeature(featurePrompt.trim(), targetEnvironment.trim());
  };

  const handleCopyCode = async (filePath: string, code: string) => {
    try {
      await navigator.clipboard.writeText(code);
      setCopiedPath(filePath);
      window.setTimeout(() => setCopiedPath(null), 1600);
    } catch {
      // ignore
    }
  };

  const handleDownloadPackage = () => {
    if (!plan) return;
    const md: string[] = [
      `# ${plan.featureTitle}`,
      '',
      `**Repozitoriy:** ${repoFullName}`,
      '',
      plan.summary,
      '',
      '## Ko‘chirish Eslatmalari',
      ...plan.migrationNotes.map((n) => `- ${n}`),
      '',
      '## Bosqichma-bosqich Reja',
      ...plan.stepByStepPlan.map((s, i) => `${i + 1}. ${s}`),
      '',
      '## Fayllar va Tayyor Kodlar',
      ...plan.filesToCreateOrUpdate.flatMap((f) => [
        `### ${f.path} (${f.action})`,
        f.explanation,
        '',
        '```',
        f.code,
        '```',
        '',
      ]),
      '## Tekshiruv Ro‘yxati',
      ...plan.verificationChecklist.map((c) => `- [ ] ${c}`),
    ];

    const blob = new Blob([md.join('\n')], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${repoFullName.replace('/', '_')}_yangi_funksiya.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center gap-2">
          <Layers className="h-4 w-4 text-blue-600 dark:text-blue-400" />
          <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
            Loyihani Ko‘chirish va Yangi Funksiya Qo‘shish Studiyasi
          </h2>
        </div>
        <p className="mt-1 text-xs text-slate-600 dark:text-slate-400">
          {repoFullName} loyihasining mavjud tuzilishi va kutubxonalariga mos ravishda yangi modul yoki migratsiya rejasini yarating.
        </p>

        <form onSubmit={handleSubmit} className="mt-4 space-y-4">
          <div>
            <label
              htmlFor="feature-prompt"
              className="block text-xs font-medium text-slate-700 dark:text-slate-300"
            >
              Qaysi yangi funksiya yoki o‘zgartirishni qo‘shmoqchisiz?
            </label>
            <textarea
              id="feature-prompt"
              rows={3}
              value={featurePrompt}
              onChange={(e) => setFeaturePrompt(e.target.value)}
              placeholder="Masalan: Loyihaga foydalanuvchi profili, bildirishnomalar va eksport funksiyasini qo‘shish..."
              className="mt-1.5 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none dark:border-slate-800 dark:bg-slate-950 dark:text-slate-100"
            />
          </div>

          <div className="flex flex-wrap gap-1.5">
            {PRESETS.map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => setFeaturePrompt(preset)}
                className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700 transition-colors hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-300 dark:hover:bg-slate-800"
              >
                {preset}
              </button>
            ))}
          </div>

          <div className="grid gap-4 md:grid-cols-3 md:items-end">
            <div className="md:col-span-2">
              <label
                htmlFor="target-env"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300"
              >
                Maqsadli muhit yoki qo‘shimcha talab (ixtiyoriy)
              </label>
              <input
                id="target-env"
                type="text"
                value={targetEnvironment}
                onChange={(e) => setTargetEnvironment(e.target.value)}
                placeholder="Masalan: React 19 + Express + Tailwind v4 yoki mavjud stekda qoldirish"
                className="mt-1.5 w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none dark:border-slate-800 dark:bg-slate-950 dark:text-slate-100"
              />
            </div>

            <button
              type="submit"
              disabled={loading || !featurePrompt.trim()}
              className="inline-flex items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:opacity-60 whitespace-nowrap"
            >
              {loading && <RefreshCw className="h-3.5 w-3.5 animate-spin" />}
              {loading ? 'Yaratilmoqda...' : 'Reja va Kod Yaratish'}
            </button>
          </div>

          {error && (
            <div
              role="alert"
              className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300"
            >
              {error}
            </div>
          )}
        </form>
      </section>

      {plan && (
        <section className="space-y-6 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4 dark:border-slate-800">
            <div>
              <h3 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
                {plan.featureTitle}
              </h3>
              <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
                {plan.summary}
              </p>
            </div>
            <button
              type="button"
              onClick={handleDownloadPackage}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800 whitespace-nowrap"
            >
              <Download className="h-3.5 w-3.5" />
              Paketni yuklab olish (.md)
            </button>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            <div>
              <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Bosqichma-bosqich Amalga Oshirish
              </h4>
              <ol className="mt-2 list-decimal space-y-1.5 pl-4 text-xs text-slate-600 dark:text-slate-300">
                {plan.stepByStepPlan.map((step, i) => (
                  <li key={i}>{step}</li>
                ))}
              </ol>
            </div>
            <div>
              <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Ko‘chirish va Integratsiya Eslatmalari
              </h4>
              <ul className="mt-2 space-y-1.5 text-xs text-slate-600 dark:text-slate-300">
                {plan.migrationNotes.map((note, i) => (
                  <li key={i}>• {note}</li>
                ))}
              </ul>
            </div>
          </div>

          <div className="space-y-4">
            <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Yaratiladigan va Yangilanadigan Fayllar
            </h4>
            {plan.filesToCreateOrUpdate.map((file, idx) => (
              <div
                key={`${file.path}-${idx}`}
                className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-2.5 dark:border-slate-800 dark:bg-slate-950">
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-mono font-semibold text-slate-900 dark:text-slate-100">
                      {file.path}
                    </span>
                    <span aria-hidden="true" className="text-slate-400">·</span>
                    <span className="text-blue-700 dark:text-blue-400 font-medium">
                      {file.action}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleCopyCode(file.path, file.code)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
                  >
                    {copiedPath === file.path ? (
                      <Check className="h-3.5 w-3.5 text-emerald-600" />
                    ) : (
                      <Copy className="h-3.5 w-3.5" />
                    )}
                    {copiedPath === file.path ? 'Nusxalandi' : 'Nusxalash'}
                  </button>
                </div>
                <p className="border-b border-slate-100 px-4 py-2 text-xs text-slate-600 dark:border-slate-800/80 dark:text-slate-400">
                  {file.explanation}
                </p>
                <pre className="overflow-x-auto bg-white p-4 font-mono text-xs leading-relaxed text-slate-800 dark:bg-slate-900 dark:text-slate-200">
                  <code>{file.code}</code>
                </pre>
              </div>
            ))}
          </div>

          {plan.verificationChecklist.length > 0 && (
            <div className="border-t border-slate-200 pt-4 dark:border-slate-800">
              <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Tekshiruv Ro‘yxati
              </h4>
              <ul className="mt-2 space-y-1 text-xs text-slate-600 dark:text-slate-400">
                {plan.verificationChecklist.map((item, i) => (
                  <li key={i}>• {item}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
