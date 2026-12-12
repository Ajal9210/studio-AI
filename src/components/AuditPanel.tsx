import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Check,
  Copy,
  Download,
  FileSearch,
  RefreshCw,
  ShieldAlert,
  Wrench,
} from 'lucide-react';
import type { AuditFinding, AuditResponseMeta, RepoAuditResult } from '../types/studio';

interface AuditPanelProps {
  repoFullName: string;
  audit: RepoAuditResult | null;
  meta: AuditResponseMeta | null;
  loading: boolean;
  error: string | null;
  onRunAudit: () => void;
  onInspectFile: (filePath: string) => void;
  onStartFeatureFromSuggestion: (title: string, rationale: string) => void;
}

function severityStyles(severity: AuditFinding['severity']): string {
  if (severity === 'Kritik') {
    return 'text-red-700 dark:text-red-400 font-semibold';
  }
  if (severity === 'O‘rta') {
    return 'text-amber-700 dark:text-amber-400 font-semibold';
  }
  return 'text-emerald-700 dark:text-emerald-400 font-medium';
}

export function AuditPanel({
  repoFullName,
  audit,
  meta,
  loading,
  error,
  onRunAudit,
  onInspectFile,
  onStartFeatureFromSuggestion,
}: AuditPanelProps) {
  const [severityFilter, setSeverityFilter] = useState<'Barchasi' | AuditFinding['severity']>('Barchasi');
  const [categoryFilter, setCategoryFilter] = useState<'Barchasi' | AuditFinding['category']>('Barchasi');
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null);
  const [copiedCodeId, setCopiedCodeId] = useState<string | null>(null);

  const counts = useMemo(() => {
    if (!audit) return { total: 0, critical: 0, medium: 0, low: 0 };
    return {
      total: audit.findings.length,
      critical: audit.findings.filter((f) => f.severity === 'Kritik').length,
      medium: audit.findings.filter((f) => f.severity === 'O‘rta').length,
      low: audit.findings.filter((f) => f.severity === 'Past').length,
    };
  }, [audit]);

  const filteredFindings = useMemo(() => {
    if (!audit) return [];
    return audit.findings.filter((f) => {
      if (severityFilter !== 'Barchasi' && f.severity !== severityFilter) return false;
      if (categoryFilter !== 'Barchasi' && f.category !== categoryFilter) return false;
      return true;
    });
  }, [audit, severityFilter, categoryFilter]);

  const activeFinding = useMemo(() => {
    if (filteredFindings.length === 0) return null;
    return filteredFindings.find((f) => f.id === selectedFindingId) || filteredFindings[0];
  }, [filteredFindings, selectedFindingId]);

  const handleCopySuggestedCode = async (id: string, code: string) => {
    try {
      await navigator.clipboard.writeText(code);
      setCopiedCodeId(id);
      window.setTimeout(() => setCopiedCodeId(null), 1600);
    } catch {
      // ignore
    }
  };

  const handleDownloadMarkdown = () => {
    if (!audit) return;
    const lines: string[] = [
      `# ${audit.projectSummary.title} — To‘liq Loyiha Auditi`,
      '',
      `**Repozitoriy:** ${repoFullName}`,
      meta ? `**Tekshirilgan fayllar:** ${meta.analyzedFilesCount} / ${meta.totalFilesCount}` : '',
      '',
      '## 1. Loyiha Xulosasi',
      audit.projectSummary.overview,
      '',
      `**Arxitektura:** ${audit.projectSummary.architecturePattern}`,
      `**Texnologiyalar:** ${audit.projectSummary.techStack.join(', ')}`,
      '',
      '## 2. Topilgan Kamchiliklar',
      ...audit.findings.flatMap((f, idx) => [
        `### ${idx + 1}. ${f.title} (${f.severity} · ${f.category})`,
        `- **Fayl:** \`${f.filePath}\` (${f.lineHint})`,
        `- **Muammo:** ${f.description}`,
        `- **Ta’siri:** ${f.impact}`,
        `- **Tuzatish qadamlari:**`,
        ...f.fixSteps.map((s) => `  - ${s}`),
        '',
        '```',
        f.suggestedCode,
        '```',
        '',
      ]),
      '## 3. Ko‘chirish va Kengaytirishga Tayyorlik',
      audit.migrationReadiness.summary,
      '',
      '### To‘siqlar',
      ...audit.migrationReadiness.blockers.map((b) => `- ${b}`),
      '',
      '### Tavsiya etilgan qadamlar',
      ...audit.migrationReadiness.recommendedSteps.map((s, i) => `${i + 1}. ${s}`),
    ];

    const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${repoFullName.replace('/', '_')}_audit_hisoboti.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-5xl space-y-6 p-6">
        <div className="rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-3">
            <RefreshCw className="h-5 w-5 animate-spin text-blue-600" />
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Loyiha fayllari yig‘ilmoqda va chuqur audit o‘tkazilmoqda...
              </h3>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                Xavfsizlik, arxitektura, ishlash tezligi va kod sifati bo‘yicha tekshiruv ketmoqda.
              </p>
            </div>
          </div>
          <div className="mt-6 space-y-3">
            <div className="h-4 w-3/4 animate-pulse rounded bg-slate-100 dark:bg-slate-800" />
            <div className="h-4 w-1/2 animate-pulse rounded bg-slate-100 dark:bg-slate-800" />
            <div className="h-24 animate-pulse rounded-lg bg-slate-100 dark:bg-slate-800" />
          </div>
        </div>
      </div>
    );
  }

  if (!audit) {
    return (
      <div className="mx-auto max-w-3xl p-8">
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center dark:border-slate-800 dark:bg-slate-900">
          <FileSearch className="mx-auto h-9 w-9 text-blue-600 dark:text-blue-400" />
          <h2 className="mt-4 text-lg font-semibold text-slate-900 dark:text-slate-100">
            {repoFullName} loyihasini to‘liq tekshirish
          </h2>
          <p className="mx-auto mt-2 max-w-lg text-sm leading-relaxed text-slate-600 dark:text-slate-400">
            Asosiy konfiguratsiya va kod fayllari tahlil qilinib, xavfsizlik, arxitektura, tezlik hamda UX kamchiliklari tuzatish kodlari bilan birga chiqariladi.
          </p>
          {error && (
            <div
              role="alert"
              className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-left text-xs text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300"
            >
              {error}
            </div>
          )}
          <div className="mt-6">
            <button
              type="button"
              onClick={onRunAudit}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-blue-700 whitespace-nowrap"
            >
              <ShieldAlert className="h-4 w-4" />
              To‘liq Auditni Boshlash
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300"
        >
          {error}
        </div>
      )}

      {/* Loyiha Xulosasi */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl">
            <h2 className="text-xl font-semibold text-slate-900 dark:text-slate-100">
              {audit.projectSummary.title}
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
              {audit.projectSummary.overview}
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
              <span className="font-medium text-slate-700 dark:text-slate-300">Stek:</span>
              <span>{audit.projectSummary.techStack.join(' · ')}</span>
              {meta && (
                <>
                  <span aria-hidden="true">/</span>
                  <span className="font-mono tabular-nums">
                    Tekshirildi: {meta.analyzedFilesCount} / {meta.totalFilesCount} fayl
                  </span>
                </>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleDownloadMarkdown}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800 whitespace-nowrap"
            >
              <Download className="h-3.5 w-3.5" />
              Hisobot (.md)
            </button>
            <button
              type="button"
              onClick={onRunAudit}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 whitespace-nowrap"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Qayta tekshirish
            </button>
          </div>
        </div>

        <div className="mt-5 grid gap-4 border-t border-slate-200 pt-5 dark:border-slate-800 md:grid-cols-2">
          <div>
            <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Arxitektura Tuzilishi
            </h3>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
              {audit.projectSummary.architecturePattern}
            </p>
          </div>
          <div>
            <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Kuchli Tomonlari
            </h3>
            <ul className="mt-1.5 space-y-1 text-xs text-slate-600 dark:text-slate-400">
              {audit.projectSummary.strengths.map((s, idx) => (
                <li key={idx}>• {s}</li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* Miqdoriy ko'rsatkichlar va filtrlash */}
      <section className="rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 px-6 py-4 dark:border-slate-800">
          <div>
            <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              Aniqlangan Kamchiliklar va Xatoliklar
            </h3>
            <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400 tabular-nums">
              Jami: {counts.total} · Kritik: {counts.critical} · O‘rta: {counts.medium} · Past: {counts.low}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-1 dark:bg-slate-800">
              {(['Barchasi', 'Kritik', 'O‘rta', 'Past'] as const).map((sev) => (
                <button
                  key={sev}
                  type="button"
                  onClick={() => setSeverityFilter(sev)}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors whitespace-nowrap ${
                    severityFilter === sev
                      ? 'bg-white text-slate-900 shadow-xs dark:bg-slate-900 dark:text-slate-100'
                      : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
                  }`}
                >
                  {sev}
                </button>
              ))}
            </div>

            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value as typeof categoryFilter)}
              aria-label="Toifa bo‘yicha filtrlash"
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
            >
              <option value="Barchasi">Barcha toifalar</option>
              <option value="Xavfsizlik">Xavfsizlik</option>
              <option value="Arxitektura va Kod Sifati">Arxitektura va Kod Sifati</option>
              <option value="Ishlash Tezligi">Ishlash Tezligi</option>
              <option value="UX va Barqarorlik">UX va Barqarorlik</option>
            </select>
          </div>
        </div>

        {filteredFindings.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500 dark:text-slate-400">
            Tanlangan filtr bo‘yicha kamchilik topilmadi.
          </div>
        ) : (
          <div className="grid divide-y divide-slate-200 dark:divide-slate-800 lg:grid-cols-12 lg:divide-x lg:divide-y-0">
            {/* Ro'yxat */}
            <div className="max-h-[540px] divide-y divide-slate-100 overflow-y-auto dark:divide-slate-800/80 lg:col-span-5">
              {filteredFindings.map((finding) => {
                const selected = activeFinding?.id === finding.id;
                return (
                  <button
                    key={finding.id}
                    type="button"
                    onClick={() => setSelectedFindingId(finding.id)}
                    className={`w-full px-5 py-3.5 text-left transition-colors ${
                      selected
                        ? 'bg-blue-50/70 dark:bg-blue-950/30'
                        : 'hover:bg-slate-50 dark:hover:bg-slate-800/40'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 text-[11px]">
                      <span className={severityStyles(finding.severity)}>
                        {finding.severity}
                      </span>
                      <span className="text-slate-500 dark:text-slate-400">
                        {finding.category}
                      </span>
                    </div>
                    <p className="mt-1 text-xs font-semibold text-slate-900 dark:text-slate-100">
                      {finding.title}
                    </p>
                    <p className="mt-1 truncate font-mono text-[11px] text-slate-500 dark:text-slate-400">
                      {finding.filePath}
                    </p>
                  </button>
                );
              })}
            </div>

            {/* Tafsilot */}
            {activeFinding && (
              <div className="space-y-4 p-6 lg:col-span-7">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2 text-xs">
                      <span className={severityStyles(activeFinding.severity)}>
                        {activeFinding.severity}
                      </span>
                      <span aria-hidden="true" className="text-slate-400">·</span>
                      <span className="text-slate-600 dark:text-slate-400">
                        {activeFinding.category}
                      </span>
                    </div>
                    <h4 className="mt-1 text-base font-semibold text-slate-900 dark:text-slate-100">
                      {activeFinding.title}
                    </h4>
                  </div>

                  <button
                    type="button"
                    onClick={() => onInspectFile(activeFinding.filePath)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800 whitespace-nowrap"
                  >
                    Faylni kodda ochish
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="text-xs font-mono text-slate-500 dark:text-slate-400">
                  {activeFinding.filePath} · {activeFinding.lineHint}
                </div>

                <div className="space-y-2 text-sm leading-relaxed text-slate-700 dark:text-slate-300">
                  <p>{activeFinding.description}</p>
                  <p className="text-xs text-slate-600 dark:text-slate-400">
                    <span className="font-semibold text-slate-800 dark:text-slate-200">Ta’siri:</span>{' '}
                    {activeFinding.impact}
                  </p>
                </div>

                <div>
                  <h5 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                    Tuzatish Qadamlari
                  </h5>
                  <ol className="mt-1.5 list-decimal space-y-1 pl-4 text-xs text-slate-600 dark:text-slate-300">
                    {activeFinding.fixSteps.map((step, i) => (
                      <li key={i}>{step}</li>
                    ))}
                  </ol>
                </div>

                {activeFinding.suggestedCode && (
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <h5 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                        Tavsiya Etilgan Tuzatish Kodi
                      </h5>
                      <button
                        type="button"
                        onClick={() =>
                          handleCopySuggestedCode(activeFinding.id, activeFinding.suggestedCode)
                        }
                        className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:text-blue-700 dark:text-blue-400"
                      >
                        {copiedCodeId === activeFinding.id ? (
                          <Check className="h-3.5 w-3.5" />
                        ) : (
                          <Copy className="h-3.5 w-3.5" />
                        )}
                        {copiedCodeId === activeFinding.id ? 'Nusxalandi' : 'Kodni nusxalash'}
                      </button>
                    </div>
                    <pre className="mt-2 overflow-x-auto rounded-lg border border-slate-200 bg-slate-50 p-3.5 font-mono text-xs leading-relaxed text-slate-800 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-200">
                      <code>{activeFinding.suggestedCode}</code>
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Ko'chirishga tayyorlik va Tavsiya etilgan yangi funksiyalar */}
      <div className="grid gap-6 md:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-600 dark:text-amber-400" />
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Ko‘chirish va Yangilashga Tayyorlik
            </h3>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
            {audit.migrationReadiness.summary}
          </p>

          {audit.migrationReadiness.blockers.length > 0 && (
            <div className="mt-4">
              <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Asosiy To‘siqlar
              </h4>
              <ul className="mt-1.5 space-y-1 text-xs text-slate-600 dark:text-slate-400">
                {audit.migrationReadiness.blockers.map((b, i) => (
                  <li key={i}>• {b}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="mt-4">
            <h4 className="text-xs font-semibold text-slate-900 dark:text-slate-100">
              Tavsiya Etilgan Qadamlar
            </h4>
            <ol className="mt-1.5 list-decimal space-y-1 pl-4 text-xs text-slate-600 dark:text-slate-400">
              {audit.migrationReadiness.recommendedSteps.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ol>
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-2">
            <Wrench className="h-4 w-4 text-blue-600 dark:text-blue-400" />
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Qo‘shish Uchun Tavsiya Etilgan Funksiyalar
            </h3>
          </div>
          <div className="mt-4 divide-y divide-slate-100 dark:divide-slate-800">
            {audit.suggestedFeatures.map((feat, idx) => (
              <div key={idx} className="py-3 first:pt-0 last:pb-0">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                      {feat.title}
                    </p>
                    <p className="mt-1 text-xs text-slate-600 dark:text-slate-400">
                      {feat.rationale}
                    </p>
                    <span className="mt-1 inline-block text-[11px] text-slate-500 dark:text-slate-400">
                      Murakkablik: {feat.complexity}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => onStartFeatureFromSuggestion(feat.title, feat.rationale)}
                    className="shrink-0 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-blue-600 transition-colors hover:bg-blue-50 dark:border-slate-700 dark:text-blue-400 dark:hover:bg-blue-950/40 whitespace-nowrap"
                  >
                    Kod yaratish
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
