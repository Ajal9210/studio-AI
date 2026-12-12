import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowUpRight,
  Check,
  CheckCircle2,
  Copy,
  Loader2,
  Play,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { authFetch } from '../lib/firebase';
import {
  getLocalizedCapabilityLabel,
  getLocalizedProfile,
  getProfileUi,
  useProfileLocale,
} from '../lib/profileTranslations';
import { ProfileLocaleSwitch } from './ProfileLocaleSwitch';
import type { StudioAiOverview, StudioAiVerifyResult } from '../types/studio';

interface StudioAiPortalProps {
  onInspectFile: (filePath: string) => void;
}

type PortalSection = 'overview' | 'licensing' | 'architecture' | 'launch';
type MethodFilter = 'ALL' | 'GET' | 'POST' | 'PUT';

const CHECKLIST_STORAGE_KEY = 'studio_ai_launch_checklist_v1';

const LAUNCH_COMMANDS = [
  {
    id: 'secrets',
    title: '1. Maxfiy kalitlar va Ed25519 juftligini yaratish',
    command: 'python installer/generate_secrets.py --write',
    note: '.env, cloud/.env va configs/public_keys.json fayllarini tayyorlaydi.',
  },
  {
    id: 'checks',
    title: '2. Barcha tekshiruvlarni ishga tushirish (Windows)',
    command: 'powershell -ExecutionPolicy Bypass -File .\\RUN_ALL_CHECKS.ps1',
    note: 'Sintetik tekshiruv, CEP sintaksisi, Desktop va Cloud testlarini bajaradi.',
  },
  {
    id: 'docker',
    title: '3. PostgreSQL, Cloud API va Web saytni ko‘tarish',
    command: 'docker compose up --build',
    note: 'Cloud API (8000-port) va Next.js saytni (3001-port) ishga tushiradi.',
  },
  {
    id: 'cep',
    title: '4. Adobe Premiere Pro CEP panelini o‘rnatish',
    command: 'powershell -ExecutionPolicy Bypass -File .\\installer\\install_cep_panel.ps1',
    note: 'Panelni ro‘yxatdan o‘tkazadi; pairing token Desktop bilan avtomatik bog‘lanadi.',
  },
  {
    id: 'release',
    title: '5. Windows o‘rnatuvchi (.exe) yig‘ish',
    command: 'powershell -ExecutionPolicy Bypass -File .\\installer\\build_release.ps1',
    note: 'PyInstaller + Inno Setup yordamida distributiv va SHA-256 yaratadi.',
  },
] as const;

const READINESS_ITEMS = [
  { id: 'env', label: 'Maxfiy kalitlar (.env) va PostgreSQL paroli yaratildi' },
  { id: 'payments', label: 'Click, Payme yoki Stripe kalitlari server muhitiga kiritildi' },
  { id: 'google', label: 'Google OAuth client ID sozlandi (ixtiyoriy)' },
  { id: 'cep', label: 'Premiere Pro CEP paneli o‘rnatildi va ko‘rindi' },
  { id: 'backup', label: 'Asl loyiha va media faqat o‘qish rejimida sinovdan o‘tkazildi' },
] as const;

const WORKFLOW_PHASES = [
  {
    step: '01',
    title: 'Ulanish va tahlil',
    text: 'Premiere Pro loyihasidagi media va Sequence ma’lumotlari nusxa olmasdan o‘qiladi.',
  },
  {
    step: '02',
    title: 'Profil va START',
    text: '8 ta ijodiy profildan biri tanlanadi; barcha modullar yagona AI Core orqali ishlaydi.',
  },
  {
    step: '03',
    title: 'Yangi Sequence',
    text: 'Qo‘lda qilingan tahrirlar saqlanib, Premiere ichida alohida tahrirlanadigan Sequence tuziladi.',
  },
  {
    step: '04',
    title: 'Nazorat va render',
    text: 'Montajchi natijani tekshiradi va yakuniy eksportni bevosita Premiere Pro’da bajaradi.',
  },
] as const;

function readSavedChecklist(): Record<string, boolean> {
  try {
    const raw = window.localStorage.getItem(CHECKLIST_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return typeof parsed === 'object' && parsed !== null ? (parsed as Record<string, boolean>) : {};
  } catch {
    return {};
  }
}

export function StudioAiPortal({ onInspectFile }: StudioAiPortalProps) {
  const [section, setSection] = useState<PortalSection>('overview');
  const [overview, setOverview] = useState<StudioAiOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [profileLocale, setProfileLocale] = useProfileLocale();
  const profileUi = useMemo(() => getProfileUi(profileLocale), [profileLocale]);
  const [selectedProfileId, setSelectedProfileId] = useState<string>('wedding_cinematic');
  const [addonPacks, setAddonPacks] = useState<number>(0);
  const [pickedCapabilities, setPickedCapabilities] = useState<string[]>([
    'profile.wedding',
    'engine.multicam_sync',
    'engine.subtitles_trilingual',
  ]);

  const [methodFilter, setMethodFilter] = useState<MethodFilter>('ALL');
  const [routeQuery, setRouteQuery] = useState('');

  const [verifying, setVerifying] = useState(false);
  const [verifyResult, setVerifyResult] = useState<StudioAiVerifyResult | null>(null);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [checklist, setChecklist] = useState<Record<string, boolean>>(() =>
    typeof window === 'undefined' ? {} : readSavedChecklist(),
  );

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await fetch('/api/studio-ai/overview', { cache: 'no-store' });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.error || 'Studio AI ma’lumotlarini yuklab bo‘lmadi');
      }
      const typed = data as StudioAiOverview;
      setOverview(typed);
      setSelectedProfileId((prev) =>
        typed.profiles.some((p) => p.id === prev) ? prev : typed.defaultProfile,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Server bilan bog‘lanib bo‘lmadi');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  const slotLimit = useMemo(() => {
    const base = overview?.billing.baseSlots ?? 3;
    const inc = overview?.billing.addonIncrement ?? 3;
    return Math.min(overview?.billing.maxSlots ?? 12, base + addonPacks * inc);
  }, [addonPacks, overview]);

  const yearlyTotal = useMemo(() => {
    const base = overview?.billing.yearlyPriceUsd ?? 19;
    const addon = overview?.billing.addonPackPriceUsd ?? 9;
    return base + addonPacks * addon;
  }, [addonPacks, overview]);

  useEffect(() => {
    setPickedCapabilities((prev) => (prev.length > slotLimit ? prev.slice(0, slotLimit) : prev));
  }, [slotLimit]);

  const activeProfile = useMemo(
    () => overview?.profiles.find((p) => p.id === selectedProfileId) || overview?.profiles[0] || null,
    [overview, selectedProfileId],
  );

  const filteredRoutes = useMemo(() => {
    if (!overview) return [];
    const q = routeQuery.trim().toLowerCase();
    return overview.apiRoutes.filter((route) => {
      if (methodFilter !== 'ALL' && route.method !== methodFilter) return false;
      if (q && !route.path.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [overview, methodFilter, routeQuery]);

  const toggleCapability = (capId: string) => {
    setPickedCapabilities((prev) => {
      if (prev.includes(capId)) return prev.filter((id) => id !== capId);
      if (prev.length >= slotLimit) return prev;
      return [...prev, capId];
    });
  };

  const toggleChecklist = (id: string) => {
    setChecklist((prev) => {
      const next = { ...prev, [id]: !prev[id] };
      try {
        window.localStorage.setItem(CHECKLIST_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage quota restrictions.
      }
      return next;
    });
  };

  const copyCommand = async (id: string, command: string) => {
    try {
      await navigator.clipboard.writeText(command);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId((curr) => (curr === id ? null : curr)), 1800);
    } catch {
      setCopiedId(null);
    }
  };

  const runLiveVerify = async () => {
    setVerifying(true);
    setVerifyError(null);
    try {
      const resp = await authFetch('/api/studio-ai/verify', { method: 'POST' });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || data.error || 'Tekshiruv bajarilmadi');
      }
      setVerifyResult(data as StudioAiVerifyResult);
    } catch (err) {
      setVerifyError(err instanceof Error ? err.message : 'Tekshiruvda xatolik');
    } finally {
      setVerifying(false);
    }
  };

  if (loading && !overview) {
    return (
      <div className="flex h-full min-h-[360px] items-center justify-center bg-slate-50 text-sm text-slate-600 dark:bg-[#0b0d11] dark:text-slate-300">
        <Loader2 className="mr-2.5 h-4 w-4 animate-spin text-blue-600 dark:text-blue-400" />
        Studio AI loyiha tarkibi o‘qilmoqda...
      </div>
    );
  }

  if (error || !overview) {
    return (
      <div className="mx-auto max-w-2xl p-8">
        <div className="border-b border-red-300 pb-4 dark:border-red-900">
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Ma’lumotlarni yuklab bo‘lmadi
          </h2>
          <p className="mt-1 text-sm text-red-700 dark:text-red-300">{error}</p>
          <button
            type="button"
            onClick={loadOverview}
            className="mt-4 inline-flex items-center gap-2 rounded-md bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Qayta urinish
          </button>
        </div>
      </div>
    );
  }

  const completedChecklist = READINESS_ITEMS.filter((item) => checklist[item.id]).length;

  return (
    <div className="min-h-full bg-white text-slate-900 dark:bg-[#0b0c0e] dark:text-zinc-100">
      <div className="mx-auto max-w-6xl px-6 py-8 md:px-10">
        {/* Editorial Header */}
        <header className="flex flex-col gap-6 border-b border-slate-200 pb-7 lg:flex-row lg:items-end lg:justify-between dark:border-slate-800">
          <div className="max-w-2xl">
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase dark:text-slate-400">
              {overview.owner} · Adobe Premiere Pro ekotizimi · v{overview.version}
            </p>
            <h1 className="mt-2 text-3xl font-bold tracking-tight text-slate-950 dark:text-white md:text-4xl">
              Studio AI boshqaruv portali
            </h1>
            <p className="mt-2.5 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
              Asl media va loyihaga tegmasdan yangi Sequence yaratuvchi Desktop, CEP panel, FastAPI
              Cloud va Next.js veb-platforma. Quyidagi barcha ko‘rsatkichlar to‘g‘ridan-to‘g‘ri{' '}
              <span className="font-mono text-xs text-slate-800 dark:text-slate-200">studio-AI/</span>{' '}
              fayllaridan o‘qiladi.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => {
                setSection('launch');
                void runLiveVerify();
              }}
              disabled={verifying}
              className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:opacity-60 whitespace-nowrap"
            >
              {verifying ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              Tekshiruvni ishga tushirish
            </button>
            <button
              type="button"
              onClick={() => onInspectFile('README_TAYYOR_LOYIHA_UZ.txt')}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-4 py-2.5 text-xs font-medium text-slate-800 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-900 whitespace-nowrap"
            >
              Qo‘llanmani ochish
              <ArrowUpRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </header>

        {/* Key Metrics Strip */}
        <dl className="grid grid-cols-2 gap-x-8 gap-y-4 border-b border-slate-200 py-5 sm:grid-cols-3 lg:grid-cols-6 dark:border-slate-800">
          {[
            { label: 'Jami fayllar', value: overview.counts.totalFiles },
            { label: 'Python modullari', value: overview.counts.pythonFiles },
            { label: 'AI profillar', value: overview.counts.profiles },
            { label: 'Veb sahifalar', value: overview.counts.webPages },
            { label: 'Cloud endpointlar', value: overview.counts.apiRoutes },
            { label: 'DB jadvallar', value: overview.counts.dbTables },
          ].map((metric) => (
            <div key={metric.label}>
              <dt className="text-xs text-slate-500 dark:text-slate-400">{metric.label}</dt>
              <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums text-slate-950 dark:text-white">
                {metric.value}
              </dd>
            </div>
          ))}
        </dl>

        {/* Section Underline Tabs */}
        <nav
          aria-label="Portal bo‘limlari"
          className="mt-2 flex gap-6 overflow-x-auto border-b border-slate-200 dark:border-slate-800"
        >
          {(
            [
              { id: 'overview', label: 'Umumiy va profillar' },
              { id: 'licensing', label: 'Litsenziya va to‘lovlar' },
              { id: 'architecture', label: 'Arxitektura va fayllar' },
              { id: 'launch', label: `Ishga tushirish (${completedChecklist}/${READINESS_ITEMS.length})` },
            ] as const
          ).map((tab) => {
            const active = section === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setSection(tab.id)}
                className={`border-b-2 py-3.5 text-sm font-medium transition-colors whitespace-nowrap ${
                  active
                    ? 'border-blue-600 text-blue-600 dark:border-blue-400 dark:text-blue-400'
                    : 'border-transparent text-slate-600 hover:text-slate-950 dark:text-slate-400 dark:hover:text-slate-100'
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </nav>

        {/* SECTION 1: Overview & 8 Profiles */}
        {section === 'overview' && (
          <div className="space-y-12 py-8">
            <section>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-lg font-semibold text-slate-950 dark:text-white">
                  Premiere Pro bilan ishlash tartibi
                </h2>
                <p className="inline-flex items-center gap-1.5 text-xs text-slate-600 dark:text-slate-400">
                  <ShieldCheck className="h-3.5 w-3.5 text-blue-600 dark:text-blue-400" />
                  Asl media va asl loyiha foydalanuvchi roziligisiz o‘zgartirilmaydi
                </p>
              </div>
              <div className="mt-5 grid gap-6 md:grid-cols-2 lg:grid-cols-4">
                {WORKFLOW_PHASES.map((phase) => (
                  <div
                    key={phase.step}
                    className="border-t border-slate-200 pt-4 dark:border-slate-800"
                  >
                    <div className="font-mono text-xs font-medium text-blue-600 tabular-nums dark:text-blue-400">
                      {phase.step}
                    </div>
                    <h3 className="mt-1.5 text-sm font-semibold text-slate-900 dark:text-white">
                      {phase.title}
                    </h3>
                    <p className="mt-1 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
                      {phase.text}
                    </p>
                  </div>
                ))}
              </div>
            </section>

            <section>
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3 dark:border-slate-800">
                <div>
                  <h2 className="text-lg font-semibold text-slate-950 dark:text-white">
                    {profileUi.portalProfilesTitle}
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                    {profileUi.portalProfilesSubtitle}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-3 shrink-0">
                  <ProfileLocaleSwitch
                    locale={profileLocale}
                    onChange={setProfileLocale}
                    variant="portal"
                  />
                  <button
                    type="button"
                    onClick={() => onInspectFile('configs/creative_profiles.yaml')}
                    className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400 whitespace-nowrap shrink-0"
                  >
                    {profileUi.portalYamlBtn}
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              <div className="grid gap-8 pt-6 lg:grid-cols-12">
                <div className="divide-y divide-slate-200 border-b border-slate-200 lg:col-span-5 dark:divide-slate-800 dark:border-slate-800">
                  {overview.profiles.map((profile, idx) => {
                    const isSelected = activeProfile?.id === profile.id;
                    const loc = getLocalizedProfile(profile, profileLocale);
                    return (
                      <button
                        key={profile.id}
                        type="button"
                        onClick={() => setSelectedProfileId(profile.id)}
                        className={`flex w-full items-baseline justify-between gap-4 px-3 py-3 text-left transition-colors ${
                          isSelected
                            ? 'bg-slate-100 text-slate-950 dark:bg-[#141923] dark:text-white'
                            : 'text-slate-700 hover:bg-slate-50 dark:text-slate-300 dark:hover:bg-[#10141c]'
                        }`}
                      >
                        <div className="min-w-0">
                          <span className="mr-3 font-mono text-xs text-slate-400 tabular-nums">
                            0{idx + 1}
                          </span>
                          <span className="text-sm font-medium">{loc.name}</span>
                        </div>
                        <span className="shrink-0 font-mono text-xs text-slate-500 tabular-nums dark:text-slate-400">
                          {profile.aspectRatio} · {profile.fps} {profileUi.fpsUnit}
                        </span>
                      </button>
                    );
                  })}
                </div>

                {activeProfile && (() => {
                  const loc = getLocalizedProfile(activeProfile, profileLocale);
                  return (
                    <div className="space-y-6 lg:col-span-7 lg:pl-4">
                      <div>
                        <p className="text-xs font-medium text-blue-600 dark:text-blue-400">
                          {loc.projectType} · {loc.colorLook}
                        </p>
                        <h3 className="mt-1 text-2xl font-bold text-slate-950 dark:text-white">
                          {loc.name}
                        </h3>
                        <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
                          {loc.description}
                        </p>
                      </div>

                      <dl className="grid grid-cols-2 gap-x-6 gap-y-4 border-y border-slate-200 py-5 sm:grid-cols-3 dark:border-slate-800">
                        <div>
                          <dt className="text-xs text-slate-500 dark:text-slate-400">
                            {profileUi.portalFieldResolution}
                          </dt>
                          <dd className="mt-1 font-mono text-sm tabular-nums text-slate-900 dark:text-slate-100">
                            {activeProfile.resolution} ({activeProfile.aspectRatio})
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-slate-500 dark:text-slate-400">
                            {profileUi.portalFieldFps}
                          </dt>
                          <dd className="mt-1 font-mono text-sm tabular-nums text-slate-900 dark:text-slate-100">
                            {activeProfile.fps} {profileUi.fpsUnit}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-slate-500 dark:text-slate-400">
                            {profileUi.portalFieldShotLen}
                          </dt>
                          <dd className="mt-1 font-mono text-sm tabular-nums text-slate-900 dark:text-slate-100">
                            {activeProfile.shotMin}–{activeProfile.shotMax} {profileUi.secShort}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-slate-500 dark:text-slate-400">
                            {profileUi.portalFieldCutOn}
                          </dt>
                          <dd className="mt-1 text-sm text-slate-900 dark:text-slate-100">
                            {loc.cutOn}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-slate-500 dark:text-slate-400">
                            {profileUi.portalFieldTransition}
                          </dt>
                          <dd className="mt-1 text-sm text-slate-900 dark:text-slate-100">
                            {loc.transition}
                            {activeProfile.musicSync ? ` · ${profileUi.musicSyncedSuffix}` : ''}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-slate-500 dark:text-slate-400">
                            {profileUi.portalFieldColorLook}
                          </dt>
                          <dd className="mt-1 text-sm text-slate-900 dark:text-slate-100">
                            {loc.colorLook}
                          </dd>
                        </div>
                      </dl>

                      <div className="space-y-3 text-xs">
                        <div>
                          <span className="font-medium text-slate-500 dark:text-slate-400">
                            {profileUi.fieldAnalysisModules}:{' '}
                          </span>
                          <span className="text-slate-800 dark:text-slate-200">
                            {loc.analysisModules.join(' · ')}
                          </span>
                        </div>
                        <div>
                          <span className="font-medium text-slate-500 dark:text-slate-400">
                            {profileUi.fieldTimelineTracks}:{' '}
                          </span>
                          <span className="text-slate-800 dark:text-slate-200">
                            {loc.timelineTracks.join(' · ')}
                          </span>
                        </div>
                      </div>

                    <div className="flex flex-wrap gap-4 pt-1">
                      <button
                        type="button"
                        onClick={() => onInspectFile('src/wedding_editor/orchestration/runner.py')}
                        className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                      >
                        Orkestrator kodini ko‘rish
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => onInspectFile('src/wedding_editor/analysis/edit_preservation.py')}
                        className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                      >
                        Tahrirni saqlash moduli
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => onInspectFile('src/wedding_editor/core/creative_memory.py')}
                        className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                      >
                        Ijodiy xotira moduli
                        <ArrowUpRight className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                  );
                })()}
              </div>
            </section>
          </div>
        )}

        {/* SECTION 2: Licensing & Payment Providers */}
        {section === 'licensing' && (
          <div className="space-y-12 py-8">
            <section className="grid gap-10 lg:grid-cols-12">
              <div className="space-y-5 lg:col-span-5">
                <div>
                  <h2 className="text-lg font-semibold text-slate-950 dark:text-white">
                    Tarif va slot kalkulyatori
                  </h2>
                  <p className="mt-1 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
                    {overview.billing.trialDays} kunlik bir martalik sinov,{' '}
                    ${overview.billing.yearlyPriceUsd} yillik asosiy obuna va qolgan AI kreditlarni
                    yangilanganda to‘liq saqlab qolish (carry-over).
                  </p>
                </div>

                <div className="border-y border-slate-200 py-5 dark:border-slate-800">
                  <div className="text-xs text-slate-500 dark:text-slate-400">
                    Tanlangan yillik reja
                  </div>
                  <div className="mt-1 flex items-baseline gap-2">
                    <span className="font-mono text-4xl font-bold tabular-nums text-slate-950 dark:text-white">
                      ${yearlyTotal}
                    </span>
                    <span className="text-sm text-slate-500 dark:text-slate-400">/ yil</span>
                  </div>
                  <p className="mt-2 text-xs text-slate-600 dark:text-slate-400">
                    Asosiy {overview.billing.baseSlots} ta funksiya
                    {addonPacks > 0
                      ? ` + ${addonPacks} ta qo‘shimcha paket (+${addonPacks * overview.billing.addonIncrement} slot)`
                      : ' (qo‘shimcha paketsiz)'}
                    . Subscriber va qurilmaga Ed25519 imzosi bilan bog‘lanadi.
                  </p>

                  <div className="mt-5 grid grid-cols-4 gap-2">
                    {[0, 1, 2, 3].map((packs) => {
                      const slots =
                        overview.billing.baseSlots + packs * overview.billing.addonIncrement;
                      const active = addonPacks === packs;
                      return (
                        <button
                          key={packs}
                          type="button"
                          onClick={() => setAddonPacks(packs)}
                          className={`rounded-md border py-2.5 font-mono text-xs font-medium tabular-nums transition-colors ${
                            active
                              ? 'border-blue-600 bg-blue-600 text-white'
                              : 'border-slate-300 text-slate-700 hover:border-slate-500 dark:border-slate-700 dark:text-slate-300 dark:hover:border-slate-500'
                          }`}
                        >
                          {slots} slot
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="flex flex-wrap gap-4 text-xs">
                  <button
                    type="button"
                    onClick={() => onInspectFile('cloud/app/security.py')}
                    className="inline-flex items-center gap-1 font-medium text-blue-600 hover:underline dark:text-blue-400"
                  >
                    Ed25519 imzolash kodi
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onInspectFile('web/src/app/pricing/page.tsx')}
                    className="inline-flex items-center gap-1 font-medium text-blue-600 hover:underline dark:text-blue-400"
                  >
                    Veb tarif sahifasi
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              <div className="lg:col-span-7">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3 dark:border-slate-800">
                  <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                    12 ta litsenziya funksiyasi
                  </h3>
                  <div className="flex items-center gap-3 shrink-0">
                    <ProfileLocaleSwitch
                      locale={profileLocale}
                      onChange={setProfileLocale}
                      variant="portal"
                    />
                    <span className="font-mono text-xs tabular-nums text-slate-600 dark:text-slate-400">
                      Tanlandi: {pickedCapabilities.length} / {slotLimit}
                    </span>
                  </div>
                </div>

                <div className="divide-y divide-slate-200 border-b border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                  {overview.capabilities.map((cap) => {
                    const checked = pickedCapabilities.includes(cap.id);
                    const disabled = !checked && pickedCapabilities.length >= slotLimit;
                    const capLabel = getLocalizedCapabilityLabel(
                      cap.id,
                      cap.label,
                      profileLocale,
                    );
                    return (
                      <label
                        key={cap.id}
                        className={`flex items-center justify-between gap-4 py-2.5 text-sm ${
                          disabled
                            ? 'cursor-not-allowed opacity-45'
                            : 'cursor-pointer hover:bg-slate-50 dark:hover:bg-[#10141c]'
                        }`}
                      >
                        <span className="flex items-center gap-3">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={disabled}
                            onChange={() => toggleCapability(cap.id)}
                            className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500 dark:border-slate-600"
                          />
                          <span className="text-slate-900 dark:text-slate-100">{capLabel}</span>
                        </span>
                        <span className="text-xs text-slate-500 dark:text-slate-400">
                          {cap.category === 'profile'
                            ? profileUi.capCategoryProfile
                            : profileUi.capCategoryEngine}
                        </span>
                      </label>
                    );
                  })}
                </div>
              </div>
            </section>

            <section>
              <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-200 pb-3 dark:border-slate-800">
                <div>
                  <h2 className="text-lg font-semibold text-slate-950 dark:text-white">
                    Serverda tasdiqlanadigan to‘lov tizimlari
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                    Har bir to‘lov hodisasi qayta yuborilishdan (idempotentlik) himoyalangan va imzosiz so‘rovlar rad etiladi.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onInspectFile('cloud/app/payments.py')}
                  className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                >
                  cloud/app/payments.py
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-200 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
                      <th className="py-3 pr-4 font-medium">Tizim</th>
                      <th className="py-3 pr-4 font-medium">Hudud</th>
                      <th className="py-3 pr-4 font-medium">Webhook manzili</th>
                      <th className="py-3 font-medium">Tekshiruv usuli</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                    {overview.billing.providers.map((provider) => (
                      <tr key={provider.id}>
                        <td className="py-3 pr-4 font-medium text-slate-900 dark:text-slate-100">
                          {provider.name}
                        </td>
                        <td className="py-3 pr-4 font-mono text-xs text-slate-600 dark:text-slate-400">
                          {provider.region}
                        </td>
                        <td className="py-3 pr-4 font-mono text-xs text-slate-700 dark:text-slate-300">
                          {provider.webhookPath}
                        </td>
                        <td className="py-3 text-xs text-slate-600 dark:text-slate-400">
                          {provider.signatureMode}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        )}

        {/* SECTION 3: Architecture & Files */}
        {section === 'architecture' && (
          <div className="space-y-12 py-8">
            <section className="grid gap-10 lg:grid-cols-12">
              <div className="lg:col-span-6">
                <div className="flex items-baseline justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
                  <h2 className="text-base font-semibold text-slate-950 dark:text-white">
                    Veb sahifalar ({overview.webPages.length})
                  </h2>
                  <span className="text-xs text-slate-500 dark:text-slate-400">Next.js App Router</span>
                </div>
                <div className="divide-y divide-slate-200 border-b border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                  {overview.webPages.map((page) => (
                    <button
                      key={page.filePath}
                      type="button"
                      onClick={() => onInspectFile(page.filePath)}
                      className="flex w-full items-center justify-between gap-3 py-2.5 text-left text-xs transition-colors hover:bg-slate-50 dark:hover:bg-[#10141c]"
                    >
                      <span className="font-mono font-medium text-slate-900 dark:text-slate-100">
                        {page.route}
                      </span>
                      <span className="inline-flex items-center gap-1 truncate font-mono text-slate-500 dark:text-slate-400">
                        {page.filePath}
                        <ArrowUpRight className="h-3 w-3 shrink-0" />
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-8 lg:col-span-6">
                <div>
                  <div className="flex items-baseline justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
                    <h2 className="text-base font-semibold text-slate-950 dark:text-white">
                      PostgreSQL jadvallari ({overview.dbTables.length})
                    </h2>
                    <button
                      type="button"
                      onClick={() => onInspectFile('cloud/sql/001_initial.sql')}
                      className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                    >
                      001_initial.sql
                      <ArrowUpRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <div className="grid grid-cols-2 gap-x-6 divide-y divide-slate-200 border-b border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                    {overview.dbTables.map((table) => (
                      <button
                        key={table}
                        type="button"
                        onClick={() => onInspectFile('cloud/sql/001_initial.sql')}
                        className="py-2.5 text-left font-mono text-xs text-slate-800 hover:text-blue-600 dark:text-slate-200 dark:hover:text-blue-400"
                      >
                        {table}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <div className="flex items-baseline justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
                    <h2 className="text-base font-semibold text-slate-950 dark:text-white">
                      Premiere Pro CEP paneli
                    </h2>
                    <button
                      type="button"
                      onClick={() => onInspectFile(overview.cep.manifestPath)}
                      className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                    >
                      manifest.xml
                      <ArrowUpRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <dl className="mt-3 space-y-2 text-xs">
                    <div className="flex justify-between gap-4 border-b border-slate-200 py-2 dark:border-slate-800">
                      <dt className="text-slate-500 dark:text-slate-400">Menyu nomi</dt>
                      <dd className="font-medium text-slate-900 dark:text-slate-100">
                        {overview.cep.menuTitle}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-4 border-b border-slate-200 py-2 dark:border-slate-800">
                      <dt className="text-slate-500 dark:text-slate-400">Bundle ID</dt>
                      <dd className="font-mono text-slate-800 dark:text-slate-200">
                        {overview.cep.bundleId}
                      </dd>
                    </div>
                    <div className="flex justify-between gap-4 border-b border-slate-200 py-2 dark:border-slate-800">
                      <dt className="text-slate-500 dark:text-slate-400">Premiere versiyasi</dt>
                      <dd className="font-mono tabular-nums text-slate-800 dark:text-slate-200">
                        {overview.cep.premiereRange} · v{overview.cep.version}
                      </dd>
                    </div>
                  </dl>
                </div>
              </div>
            </section>

            <section>
              <div className="flex flex-col gap-3 border-b border-slate-200 pb-4 sm:flex-row sm:items-center sm:justify-between dark:border-slate-800">
                <h2 className="text-base font-semibold text-slate-950 dark:text-white">
                  Cloud API endpointlari ({filteredRoutes.length} / {overview.apiRoutes.length})
                </h2>
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="search"
                    value={routeQuery}
                    onChange={(e) => setRouteQuery(e.target.value)}
                    placeholder="Manzil bo‘yicha qidirish..."
                    className="rounded-md border border-slate-300 bg-transparent px-3 py-1.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-600 focus:outline-none dark:border-slate-700 dark:text-slate-100"
                  />
                  {(['ALL', 'GET', 'POST', 'PUT'] as const).map((method) => (
                    <button
                      key={method}
                      type="button"
                      onClick={() => setMethodFilter(method)}
                      className={`rounded-md border px-2.5 py-1.5 font-mono text-xs transition-colors ${
                        methodFilter === method
                          ? 'border-blue-600 bg-blue-600 text-white'
                          : 'border-slate-300 text-slate-600 hover:border-slate-500 dark:border-slate-700 dark:text-slate-300'
                      }`}
                    >
                      {method === 'ALL' ? 'Barchasi' : method}
                    </button>
                  ))}
                </div>
              </div>
              <div className="grid divide-y divide-slate-200 border-b border-slate-200 md:grid-cols-2 md:gap-x-8 dark:divide-slate-800 dark:border-slate-800">
                {filteredRoutes.map((route) => (
                  <button
                    key={`${route.method}:${route.path}`}
                    type="button"
                    onClick={() => onInspectFile('cloud/app/main.py')}
                    className="flex items-center gap-3 py-2.5 text-left font-mono text-xs hover:text-blue-600 dark:hover:text-blue-400"
                  >
                    <span className="w-11 shrink-0 font-semibold text-blue-600 dark:text-blue-400">
                      {route.method}
                    </span>
                    <span className="truncate text-slate-800 dark:text-slate-200">{route.path}</span>
                  </button>
                ))}
              </div>
            </section>
          </div>
        )}

        {/* SECTION 4: Launch & Live Verification */}
        {section === 'launch' && (
          <div className="space-y-12 py-8">
            <section>
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4 dark:border-slate-800">
                <div>
                  <h2 className="text-lg font-semibold text-slate-950 dark:text-white">
                    Jonli mahalliy tekshiruv
                  </h2>
                  <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                    Barcha Python fayllar sintaksisi, Premiere Bridge aloqasi, Click/Payme/Stripe
                    imzo verifikatorlari va CEP JS fayllarini shu muhitda ishga tushiradi.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void runLiveVerify()}
                  disabled={verifying}
                  className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-60"
                >
                  {verifying ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Play className="h-3.5 w-3.5" />
                  )}
                  {verifying ? 'Tekshirilmoqda...' : 'Sintetik tekshiruvni ishga tushirish'}
                </button>
              </div>

              {verifyError && (
                <p className="mt-4 text-sm text-red-600 dark:text-red-400">{verifyError}</p>
              )}

              {verifyResult ? (
                <div className="mt-4 divide-y divide-slate-200 border-b border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                  <div className="flex items-center justify-between py-3 text-xs">
                    <span className="font-semibold text-slate-900 dark:text-slate-100">
                      {verifyResult.ok ? 'Barcha tekshiruvlar muvaffaqiyatli o‘tdi' : 'Ayrim tekshiruvlarda xatolik bor'}
                    </span>
                    <span className="font-mono tabular-nums text-slate-500 dark:text-slate-400">
                      {verifyResult.durationMs} ms
                    </span>
                  </div>
                  {verifyResult.checks.map((check) => (
                    <div
                      key={check.name}
                      className="flex flex-col gap-1 py-3 sm:flex-row sm:items-center sm:justify-between"
                    >
                      <div className="flex items-center gap-2.5 text-sm font-medium text-slate-900 dark:text-slate-100">
                        {check.ok ? (
                          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
                        ) : (
                          <XCircle className="h-4 w-4 shrink-0 text-red-600 dark:text-red-400" />
                        )}
                        {check.name}
                      </div>
                      <div className="font-mono text-xs text-slate-600 dark:text-slate-400 sm:text-right">
                        {check.detail}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="mt-4 text-xs text-slate-500 dark:text-slate-400">
                  Hali ishga tushirilmadi. Yuqoridagi tugmani bosib tekshiruv natijasini oling.
                </p>
              )}
            </section>

            <section className="grid gap-10 lg:grid-cols-12">
              <div className="lg:col-span-7">
                <h2 className="border-b border-slate-200 pb-3 text-base font-semibold text-slate-950 dark:border-slate-800 dark:text-white">
                  Windows va Docker buyruqlari
                </h2>
                <div className="divide-y divide-slate-200 border-b border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                  {LAUNCH_COMMANDS.map((item) => (
                    <div key={item.id} className="space-y-2 py-4">
                      <div className="flex items-center justify-between gap-3">
                        <h3 className="text-sm font-medium text-slate-900 dark:text-slate-100">
                          {item.title}
                        </h3>
                        <button
                          type="button"
                          onClick={() => void copyCommand(item.id, item.command)}
                          className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline dark:text-blue-400"
                        >
                          {copiedId === item.id ? (
                            <>
                              <Check className="h-3.5 w-3.5" />
                              Nusxalandi
                            </>
                          ) : (
                            <>
                              <Copy className="h-3.5 w-3.5" />
                              Nusxalash
                            </>
                          )}
                        </button>
                      </div>
                      <pre className="overflow-x-auto bg-slate-100 px-3 py-2 font-mono text-xs text-slate-900 dark:bg-[#12161f] dark:text-slate-200">
                        {item.command}
                      </pre>
                      <p className="text-xs text-slate-500 dark:text-slate-400">{item.note}</p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="lg:col-span-5">
                <div className="flex items-baseline justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
                  <h2 className="text-base font-semibold text-slate-950 dark:text-white">
                    Tayyorgarlik ro‘yxati
                  </h2>
                  <span className="font-mono text-xs tabular-nums text-slate-500 dark:text-slate-400">
                    {completedChecklist} / {READINESS_ITEMS.length}
                  </span>
                </div>
                <div className="divide-y divide-slate-200 border-b border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                  {READINESS_ITEMS.map((item) => (
                    <label
                      key={item.id}
                      className="flex cursor-pointer items-start gap-3 py-3 text-sm text-slate-800 dark:text-slate-200"
                    >
                      <input
                        type="checkbox"
                        checked={Boolean(checklist[item.id])}
                        onChange={() => toggleChecklist(item.id)}
                        className="mt-0.5 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500 dark:border-slate-600"
                      />
                      <span className={checklist[item.id] ? 'line-through opacity-60' : ''}>
                        {item.label}
                      </span>
                    </label>
                  ))}
                </div>
                <p className="mt-4 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                  Eslatma: to‘liq <span className="font-mono">pytest</span>,{' '}
                  <span className="font-mono">ruff</span>, <span className="font-mono">mypy</span>,
                  PostgreSQL va Adobe Premiere Pro tekshiruvlari Windows yoki Docker muhitida
                  bajariladi.
                </p>
              </div>
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
