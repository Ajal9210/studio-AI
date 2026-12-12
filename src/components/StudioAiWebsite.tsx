import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  Copy,
  Download,
  Loader2,
  Menu,
  Play,
  X,
  XCircle,
} from 'lucide-react';
import heroSuiteImg from '../assets/images/studio_hero_suite_1797022521633.jpg';
import weddingFilmImg from '../assets/images/profile_wedding_film_1797022521773.jpg';
import commercialBrandImg from '../assets/images/profile_commercial_brand_1797022522876.jpg';
import automotiveShotImg from '../assets/images/profile_automotive_shot_1797022524025.jpg';
import eventsStageImg from '../assets/images/profile_events_stage_1797022524473.jpg';
import productShowcaseImg from '../assets/images/profile_product_showcase_1797062240479.jpg';
import socialReelsImg from '../assets/images/profile_social_reels_1797062241801.jpg';
import motionDesignImg from '../assets/images/profile_motion_design_1797062242029.jpg';
import customFlexibleImg from '../assets/images/profile_custom_flexible_1797062242301.jpg';
import { onAuthStateChanged } from 'firebase/auth';
import { auth, authFetch } from '../lib/firebase';
import {
  getLocalizedCapabilityLabel,
  getLocalizedProfile,
  getProfileUi,
  useProfileLocale,
  type ProfileLocale,
} from '../lib/profileTranslations';
import { ProfileLocaleSwitch } from './ProfileLocaleSwitch';
import type { StudioAiOverview, StudioAiProfile, StudioAiVerifyResult } from '../types/studio';
import type { AccountRoute, StudioAccount } from './StudioAiAccountViews';

const StudioAiAccountViews = lazy(() =>
  import('./StudioAiAccountViews').then((m) => ({ default: m.StudioAiAccountViews })),
);
const DesignPreviewGallery = lazy(() =>
  import('./DesignPreviewGallery').then((m) => ({ default: m.DesignPreviewGallery })),
);

type SiteRoute =
  | 'home'
  | 'products'
  | 'pricing'
  | 'downloads'
  | 'support'
  | 'design-preview'
  | AccountRoute;
type ProfileFilter = 'all' | 'horizontal' | 'vertical' | 'music';

interface StudioAiWebsiteProps {
  onOpenCodeStudio: (filePath?: string) => void;
}

const VALID_ROUTES = new Set<SiteRoute>([
  'home',
  'products',
  'pricing',
  'downloads',
  'support',
  'design-preview',
  'auth',
  'cabinet',
  'licenses',
  'devices',
  'workspace',
  'admin-owner',
  'admin-staff',
]);

function readHashRoute(): SiteRoute {
  if (typeof window === 'undefined') return 'home';
  const cleaned = window.location.hash.replace(/^#\/?/, '').split('?')[0].trim() as SiteRoute;
  return VALID_ROUTES.has(cleaned) ? cleaned : 'home';
}

const PROFILE_MEDIA_SRC: Record<string, string> = {
  wedding_cinematic: weddingFilmImg,
  commercial_brand: commercialBrandImg,
  automotive_dynamic: automotiveShotImg,
  event_documentary: eventsStageImg,
  product_showcase: productShowcaseImg,
  social_reels: socialReelsImg,
  motion_design: motionDesignImg,
  custom_flexible: customFlexibleImg,
};

const CORE_MODULES = [
  { num: '01', name: 'Media Analyzer', desc: 'Kadr o‘lchami, tezligi, tiniqlik va audio darajalarini o‘qish' },
  { num: '02', name: 'Scene Intelligence', desc: 'Sahna almashinuvi, muhim lahzalar va yaroqsiz kadrlarni ajratish' },
  { num: '03', name: 'Synchronization Engine', desc: 'Ko‘p kamerali video va alohida audio yozuvlarni moslashtirish' },
  { num: '04', name: 'Creative Director', desc: 'Tanlangan profil va ritmga mos montaj rejasini tuzish' },
  { num: '05', name: 'Editing Engine', desc: 'Premiere Pro uchun tahrirlanadigan yangi Sequence yig‘ish' },
  { num: '06', name: 'Motion Engine', desc: 'Silliq kadr o‘tishlari, masshtab va dinamik urg‘ular' },
  { num: '07', name: 'Audio Engine', desc: 'Ovoz balandligini me’yorlash va musiqa fonini muvozanatlash' },
  { num: '08', name: 'Text Engine', desc: 'O‘zbek, rus va ingliz tillarida subtitr va sarlavhalar tayyorlash' },
  { num: '09', name: 'Quality Inspector', desc: 'Bo‘sh kadrlar, kesish xatolari va texnik nomuvofiqlikni tekshirish' },
  { num: '10', name: 'Creative Memory', desc: 'Montajchi didini eslab qolish va qo‘lda qilingan tahrirlarni asrash' },
] as const;

const WORKFLOW_STEPS = [
  {
    num: '01.',
    title: 'Premiere loyihasini oching',
    body: 'Studio AI mahalliy ko‘prik orqali avtomatik ulanadi va media fayllarni asl joyida, nusxa olmasdan o‘qiydi.',
  },
  {
    num: '02.',
    title: 'Profilni tanlang va START bosing',
    body: '8 ta yo‘nalish bitta AI Core ichida ishlaydi. Keraksiz qo‘lda sozlashlarsiz tahlil va sinxronizatsiya boshlanadi.',
  },
  {
    num: '03.',
    title: 'Yangi Sequence tayyor bo‘ladi',
    body: 'Asl Sequence va kliplar daxlsiz qoladi. Qayta ishlov berilganda sizning qo‘lda kiritgan o‘zgarishlaringiz saqlanadi.',
  },
  {
    num: '04.',
    title: 'Tekshiring va Premiere’da render qiling',
    body: 'Har bir kesish, ovoz yo‘lagi va o‘tish to‘liq tahrirlanadi. Yakuniy eksport to‘g‘ridan-to‘g‘ri Premiere Pro’da bajariladi.',
  },
] as const;

const EXE_INSTALL_STEPS = [
  {
    num: '01.',
    title: 'Windows o‘rnatuvchisini yuklab oling',
    body: 'StudioAI-Setup.exe faylini kompyuteringizga saqlang. Barqaror kanal kundalik tijorat montaj ishlari uchun tavsiya etiladi.',
  },
  {
    num: '02.',
    title: 'Faylni ikki marta bosib o‘rnating',
    body: 'O‘rnatish ustasi orqali «Keyingi» tugmalarini bosing. Desktop dastur va Adobe Premiere Pro paneli avtomatik joylashtiriladi.',
  },
  {
    num: '03.',
    title: 'Adobe Premiere Pro’ni ishga tushiring',
    body: 'Dastur ichidagi yuqori menyudan Window → Extensions → Studio AI bo‘limini oching — ulanish avtomatik amalga oshadi.',
  },
  {
    num: '04.',
    title: 'Hisobingiz yoki kalit bilan faollashtiring',
    body: '3 kunlik bepul sinovni yoqing yoki kabinetingizdagi faollashtirish kalitini kiritib barcha tanlangan modullardan foydalaning.',
  },
] as const;

const SYSTEM_REQUIREMENTS = [
  { label: 'Operatsion tizim', value: 'Windows 10 / 11 (64-bit)' },
  { label: 'Adobe Premiere Pro', value: '2022 – 2025' },
  { label: 'Operativ xotira (RAM)', value: '16 GB va undan yuqori' },
  { label: 'Bo‘sh disk joyi', value: 'Kamida 500 MB SSD' },
] as const;

const FAQ_ITEMS = [
  {
    q: 'Studio AI asl video fayllarim yoki loyihamni o‘zgartiradimi?',
    a: 'Yo‘q. Asl media fayllar faqat o‘qish rejimida ochiladi, montaj natijasi esa Adobe Premiere Pro ichida alohida yangi Sequence sifatida yaratiladi.',
  },
  {
    q: '3 kunlik sinov tugagach tayyor loyihalarim nima bo‘ladi?',
    a: 'Premiere Pro’da yaratilgan barcha Sequence va loyihalaringiz sizda to‘liq ochiq va tahrirlanadigan holda qoladi.',
  },
  {
    q: 'Foydalanilmagan AI kreditlar oy yoki yil oxirida kuyadimi?',
    a: 'Yo‘q. Obunani yangilaganingizda qolgan AI kreditlar keyingi davrga to‘liq o‘tkaziladi (carry-over).',
  },
  {
    q: 'Qaysi to‘lov usullari qo‘llab-quvvatlanadi?',
    a: 'Hozircha onlayn to‘lov tizimlari (Click, Payme, Stripe) vaqtinchalik to‘xtatilgan. Litsenziyani 3 kunlik bepul sinov yoki loyiha Telegram boti hamda karimov.video.edit@gmail.com orqali olingan aktivatsiya kaliti bilan faollashtirishingiz mumkin.',
  },
  {
    q: 'Render qilish uchun videolarni internetga yuklash kerakmi?',
    a: 'Yo‘q. Video montaj va yakuniy eksport o‘z kompyuteringizdagi Adobe Premiere Pro orqali bajariladi.',
  },
] as const;

function MediaFrame({
  profile,
  locale,
  failed,
  onFail,
  heightClass = 'aspect-[4/3]',
}: {
  profile: StudioAiProfile;
  locale: ProfileLocale;
  failed: boolean;
  onFail: () => void;
  heightClass?: string;
}) {
  const src = PROFILE_MEDIA_SRC[profile.id];
  const loc = getLocalizedProfile(profile, locale);
  if (src && !failed) {
    return (
      <div className={`relative w-full overflow-hidden rounded-xl bg-[#121419] ${heightClass}`}>
        <img
          src={src}
          alt={loc.alt}
          referrerPolicy="no-referrer"
          onError={onFail}
          className="h-full w-full object-cover transition-transform duration-300 ease-out group-hover:scale-[1.03]"
        />
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/80 via-black/20 to-transparent" />
      </div>
    );
  }

  const isVertical = profile.aspectRatio === '9:16';
  return (
    <div
      className={`relative flex w-full items-center justify-center overflow-hidden rounded-xl bg-gradient-to-br from-[#14171f] via-[#0e1016] to-[#0b0c0e] ${heightClass}`}
    >
      <div
        className={`flex flex-col items-center justify-center rounded-lg border border-white/15 ${
          isVertical ? 'h-3/4 aspect-[9/16]' : 'w-3/5 aspect-video'
        }`}
      >
        <span className="font-mono text-sm font-medium tabular-nums text-zinc-200">
          {profile.aspectRatio}
        </span>
        <span className="mt-1 font-mono text-[11px] tabular-nums text-zinc-500">
          {profile.resolution} · {profile.fps} fps
        </span>
      </div>
    </div>
  );
}

function getSafeReleaseHref(rawUrl: string): string {
  const cleaned = rawUrl.trim();
  if (cleaned.startsWith('/downloads/') && !cleaned.includes('..') && !cleaned.includes('//')) {
    return cleaned;
  }
  try {
    const parsed = new URL(cleaned);
    if (parsed.protocol === 'https:') return parsed.toString();
  } catch {
    // Reject non-HTTPS schemes.
  }
  return '#';
}

export function StudioAiWebsite({ onOpenCodeStudio }: StudioAiWebsiteProps) {
  const [route, setRoute] = useState<SiteRoute>(readHashRoute);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [overview, setOverview] = useState<StudioAiOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [authReady, setAuthReady] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const [account, setAccount] = useState<StudioAccount | null>(null);
  const [releaseMeta, setReleaseMeta] = useState<{
    version: string;
    fileName: string;
    downloadUrl: string;
    sha256: string;
    sizeBytes: number;
    publishedAt: string;
    fileReady: boolean;
  }>({
    version: '1.0.0',
    fileName: 'StudioAI-Setup-1.0.0-stable-win64.exe',
    downloadUrl: '/downloads/StudioAI-Setup-1.0.0-stable-win64.exe',
    sha256: '',
    sizeBytes: 0,
    publishedAt: '',
    fileReady: false,
  });
  const [releaseVersionTick, setReleaseVersionTick] = useState(0);

  const [profileLocale, setProfileLocale] = useProfileLocale();
  const profileUi = useMemo(() => getProfileUi(profileLocale), [profileLocale]);
  const [profileFilter, setProfileFilter] = useState<ProfileFilter>('all');
  const [activeProfileId, setActiveProfileId] = useState<string>('wedding_cinematic');
  const [failedImages, setFailedImages] = useState<Record<string, boolean>>({});

  const [pendingPostAuthRoute, setPendingPostAuthRoute] = useState<AccountRoute | null>(null);
  const [addonPacks, setAddonPacks] = useState(0);
  const [pickedCaps, setPickedCaps] = useState<string[]>([
    'profile.wedding',
    'engine.multicam_sync',
    'engine.subtitles_trilingual',
  ]);
  const [releaseChannel, setReleaseChannel] = useState<'stable' | 'beta'>('stable');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [openFaq, setOpenFaq] = useState<number>(0);

  const [verifying, setVerifying] = useState(false);
  const [verifyResult, setVerifyResult] = useState<StudioAiVerifyResult | null>(null);
  const [verifyError, setVerifyError] = useState<string | null>(null);

  const navigate = useCallback((next: SiteRoute) => {
    setRoute(next);
    setMobileMenuOpen(false);
    const targetHash = next === 'home' ? '#/' : `#/${next}`;
    if (window.location.hash !== targetHash) {
      window.history.pushState(null, '', targetHash);
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);

  useEffect(() => {
    const onHash = () => setRoute(readHashRoute());
    window.addEventListener('hashchange', onHash);
    window.addEventListener('popstate', onHash);
    return () => {
      window.removeEventListener('hashchange', onHash);
      window.removeEventListener('popstate', onHash);
    };
  }, []);

  useEffect(() => {
    const unsubscribe = onAuthStateChanged(auth, (fbUser) => {
      setSignedIn(Boolean(fbUser));
      setAuthReady(true);
      if (!fbUser) {
        setAccount(null);
        return;
      }
      void authFetch('/api/studio/me')
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          if (data?.account) {
            setAccount(data.account as StudioAccount);
          }
        })
        .catch(() => {});
    });
    return () => unsubscribe();
  }, []);

  const loadData = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const ovResp = await fetch('/api/studio-ai/overview', { cache: 'no-store' });
      const ovData = await ovResp.json();
      if (!ovResp.ok) {
        throw new Error(ovData.error || 'Sayt ma’lumotlarini yuklab bo‘lmadi.');
      }
      setOverview(ovData as StudioAiOverview);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : 'Server bilan aloqa xatosi.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    let active = true;
    fetch(`/api/studio/releases/latest?channel=${releaseChannel}`, { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (active && data?.release) {
          setReleaseMeta(data.release);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [releaseChannel, releaseVersionTick]);

  const slotLimit = useMemo(() => {
    const base = overview?.billing.baseSlots ?? 3;
    const step = overview?.billing.addonIncrement ?? 3;
    return Math.min(overview?.billing.maxSlots ?? 12, base + addonPacks * step);
  }, [addonPacks, overview]);

  const yearlyTotal = useMemo(() => {
    const base = overview?.billing.yearlyPriceUsd ?? 19;
    const addon = overview?.billing.addonPackPriceUsd ?? 9;
    return base + addonPacks * addon;
  }, [addonPacks, overview]);

  useEffect(() => {
    setPickedCaps((prev) => (prev.length > slotLimit ? prev.slice(0, slotLimit) : prev));
  }, [slotLimit]);

  const filteredProfiles = useMemo(() => {
    if (!overview) return [];
    return overview.profiles.filter((p) => {
      if (profileFilter === 'horizontal') return p.aspectRatio === '16:9';
      if (profileFilter === 'vertical') return p.aspectRatio === '9:16';
      if (profileFilter === 'music') return p.musicSync;
      return true;
    });
  }, [overview, profileFilter]);

  const featuredProfiles = useMemo(() => {
    if (!overview) return [];
    const order = ['wedding_cinematic', 'commercial_brand', 'automotive_dynamic', 'event_documentary'];
    return order
      .map((id) => overview.profiles.find((p) => p.id === id))
      .filter((p): p is StudioAiProfile => Boolean(p));
  }, [overview]);

  const inspectedProfile = useMemo(
    () =>
      overview?.profiles.find((p) => p.id === activeProfileId) ||
      filteredProfiles[0] ||
      overview?.profiles[0] ||
      null,
    [activeProfileId, filteredProfiles, overview],
  );

  const openProfileDetail = (profileId: string) => {
    setActiveProfileId(profileId);
    setProfileFilter('all');
    navigate('products');
  };

  const handleCopy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId((curr) => (curr === id ? null : curr)), 1800);
    } catch {
      setCopiedId(null);
    }
  };

  const runDiagnostics = async () => {
    setVerifying(true);
    setVerifyError(null);
    try {
      const resp = await authFetch('/api/studio-ai/verify', { method: 'POST' });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || data.error || 'Tekshiruv bajarilmadi.');
      setVerifyResult(data as StudioAiVerifyResult);
    } catch (err) {
      setVerifyError(err instanceof Error ? err.message : 'Xatolik yuz berdi.');
    } finally {
      setVerifying(false);
    }
  };

  const isAccountRoute =
    route === 'auth' ||
    route === 'cabinet' ||
    route === 'licenses' ||
    route === 'devices' ||
    route === 'workspace' ||
    route === 'admin-owner' ||
    route === 'admin-staff';

  return (
    <div className="min-h-screen bg-[#0b0c0e] text-zinc-100 selection:bg-[#f5efe6]/20 selection:text-white">
      {/* Strict 3-Zone Noir Atelier Top Bar */}
      <header className="sticky top-0 z-40 h-16 border-b border-white/10 bg-[#0b0c0e]/90 backdrop-blur-md">
        <div className="mx-auto flex h-full max-w-6xl items-center justify-between gap-8 px-6">
          <button
            type="button"
            onClick={() => navigate('home')}
            className="text-lg font-bold tracking-tight text-white whitespace-nowrap shrink-0 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#f5efe6]"
          >
            Studio AI
          </button>

          <nav aria-label="Asosiy menyu" className="hidden items-center gap-7 md:flex">
            {(
              [
                { id: 'home', label: 'Mahsulot' },
                { id: 'products', label: 'Profillar' },
                { id: 'pricing', label: 'Tariflar' },
                { id: 'downloads', label: 'Yuklab olish' },
                { id: 'support', label: 'Yordam' },
              ] as const
            ).map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => navigate(item.id)}
                className={`border-b py-1 text-sm font-medium transition-colors whitespace-nowrap shrink-0 ${
                  route === item.id
                    ? 'border-[#f5efe6] text-white'
                    : 'border-transparent text-zinc-400 hover:text-zinc-100'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-3 shrink-0">
            <button
              type="button"
              onClick={() =>
                navigate(
                  !signedIn
                    ? 'auth'
                    : account?.role === 'owner'
                      ? 'admin-owner'
                      : account?.role === 'staff'
                        ? 'admin-staff'
                        : 'cabinet',
                )
              }
              className="hidden rounded-lg bg-[#f5efe6] px-4 py-2 text-xs font-semibold text-[#0b0c0e] transition-colors hover:bg-white whitespace-nowrap shrink-0 md:inline-flex"
            >
              {!signedIn
                ? 'Kirish'
                : account?.role === 'owner'
                  ? 'Egasi paneli'
                  : account?.role === 'staff'
                    ? 'Admin panel'
                    : 'Kabinet'}
            </button>
            <button
              type="button"
              aria-label={mobileMenuOpen ? 'Menyuni yopish' : 'Menyuni ochish'}
              onClick={() => setMobileMenuOpen((v) => !v)}
              className="inline-flex h-10 w-10 items-center justify-center text-zinc-200 md:hidden"
            >
              {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {mobileMenuOpen && (
          <div className="border-b border-white/10 bg-[#0f1115] px-6 py-4 md:hidden">
            <div className="flex flex-col divide-y divide-white/10">
              {(
                [
                  { id: 'home', label: 'Mahsulot' },
                  { id: 'products', label: 'Profillar' },
                  { id: 'pricing', label: 'Tariflar' },
                  { id: 'downloads', label: 'Yuklab olish' },
                  { id: 'support', label: 'Yordam' },
                  {
                    id: !signedIn
                      ? 'auth'
                      : account?.role === 'owner'
                        ? 'admin-owner'
                        : account?.role === 'staff'
                          ? 'admin-staff'
                          : 'cabinet',
                    label: !signedIn
                      ? 'Kirish'
                      : account?.role === 'owner'
                        ? 'Egasi paneli'
                        : account?.role === 'staff'
                          ? 'Admin panel'
                          : 'Kabinet',
                  },
                ] as const
              ).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => navigate(item.id)}
                  className="py-3 text-left text-sm font-medium text-zinc-200 hover:text-[#f5efe6]"
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </header>

      <main>
        {loading && !overview ? (
          <div className="flex min-h-[60vh] items-center justify-center text-sm text-zinc-400">
            <Loader2 className="mr-2.5 h-4 w-4 animate-spin text-[#f5efe6]" />
            Yuklanmoqda...
          </div>
        ) : loadError || !overview ? (
          <div className="mx-auto max-w-xl px-6 py-24">
            <h1 className="text-xl font-semibold text-zinc-100">Sahifa ma’lumotlari yuklanmadi</h1>
            <p className="mt-2 text-sm text-red-400">{loadError}</p>
            <button
              type="button"
              onClick={() => void loadData()}
              className="mt-5 rounded-lg bg-[#f5efe6] px-5 py-2.5 text-sm font-semibold text-[#0b0c0e] hover:bg-white"
            >
              Qayta urinish
            </button>
          </div>
        ) : route === 'home' ? (
          <>
            {/* 1. Noir Atelier Hero Split */}
            <section className="mx-auto max-w-6xl px-6 pt-16 pb-20 md:pt-24 md:pb-24">
              <div className="grid items-center gap-12 lg:grid-cols-12">
                <div className="lg:col-span-5">
                  <p className="text-xs font-medium text-zinc-400">
                    Karimov Production · Adobe Premiere Pro
                  </p>
                  <h1 className="mt-4 text-[clamp(2.25rem,4vw,3.6rem)] font-bold leading-[1.08] tracking-tight text-white text-balance">
                    AI montaj. Soddalashtirilgan.
                  </h1>
                  <p className="mt-5 text-base leading-relaxed text-zinc-300">
                    Studio AI Premiere Pro loyihangizga ulanib, asl video fayllarga tegmasdan 8 ta
                    yo‘nalish bo‘yicha tahlil qiladi va tayyor tahrirlanadigan Sequence yaratadi.
                  </p>
                  <div className="mt-8 flex flex-wrap items-center gap-5">
                    <button
                      type="button"
                      onClick={() => navigate('pricing')}
                      className="inline-flex items-center gap-2 rounded-lg bg-[#f5efe6] px-6 py-3 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white whitespace-nowrap"
                    >
                      3 kunlik sinovni boshlash
                      <ArrowRight className="h-4 w-4" />
                    </button>
                    <button
                      type="button"
                      onClick={() => navigate('products')}
                      className="text-sm font-medium text-zinc-300 underline-offset-4 transition-colors hover:text-white hover:underline whitespace-nowrap"
                    >
                      8 ta AI profil
                    </button>
                  </div>
                </div>

                <div className="lg:col-span-7">
                  <div className="relative aspect-[16/9] w-full overflow-hidden rounded-2xl border border-white/10 bg-[#121419]">
                    {!failedImages['hero'] ? (
                      <img
                        src={heroSuiteImg}
                        alt="Studio AI bilan Adobe Premiere Pro qorong‘i montaj va rang berish xonasi"
                        referrerPolicy="no-referrer"
                        onError={() => setFailedImages((p) => ({ ...p, hero: true }))}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <div className="flex h-full w-full items-center justify-center text-sm text-zinc-500">
                        Studio AI · Adobe Premiere Pro
                      </div>
                    )}
                    <div className="pointer-events-none absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-[#0b0c0e] via-[#0b0c0e]/40 to-transparent" />
                  </div>
                  <p className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500">
                    <span>Asl media fayllar faqat o‘qish rejimida saqlanadi</span>
                    <span className="font-mono tabular-nums text-zinc-400">Premiere Pro 2022–2025</span>
                  </p>
                </div>
              </div>

              <dl className="mt-16 grid grid-cols-2 gap-x-8 gap-y-6 border-y border-white/10 py-6 md:grid-cols-4">
                <div>
                  <dt className="text-xs text-zinc-400">Montaj profillari</dt>
                  <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums text-white">
                    {overview.counts.profiles} ta
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-zinc-400">Yagona AI Core</dt>
                  <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums text-white">
                    10 modul
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-zinc-400">Bepul sinov davri</dt>
                  <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums text-white">
                    {overview.billing.trialDays} kun
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-zinc-400">Asosiy yillik obuna</dt>
                  <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums text-white">
                    ${overview.billing.yearlyPriceUsd} / yil
                  </dd>
                </div>
              </dl>
            </section>

            {/* 2. Featured Profiles Visual Showcase */}
            <section className="mx-auto max-w-6xl border-t border-white/10 px-6 py-20">
              <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
                <div className="max-w-xl">
                  <h2 className="text-2xl font-semibold tracking-tight text-white text-balance md:text-3xl">
                    {profileUi.homeSectionTitle}
                  </h2>
                  <p className="mt-2 text-sm leading-relaxed text-zinc-400">
                    {profileUi.homeSectionBody}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-4 shrink-0">
                  <ProfileLocaleSwitch
                    locale={profileLocale}
                    onChange={setProfileLocale}
                    variant="dark"
                  />
                  <button
                    type="button"
                    onClick={() => navigate('products')}
                    className="inline-flex items-center gap-1.5 text-sm font-medium text-[#f5efe6] hover:text-white whitespace-nowrap shrink-0"
                  >
                    {profileUi.homeAllLink}
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              </div>

              <div className="mt-10 grid gap-6 md:grid-cols-12">
                {featuredProfiles.map((profile, idx) => {
                  const spanClass =
                    idx === 0 || idx === 3 ? 'md:col-span-7' : 'md:col-span-5';
                  const loc = getLocalizedProfile(profile, profileLocale);
                  return (
                    <button
                      key={profile.id}
                      type="button"
                      onClick={() => openProfileDetail(profile.id)}
                      className={`group relative overflow-hidden rounded-xl border border-white/10 bg-[#121419] text-left focus-visible:outline-2 focus-visible:outline-[#f5efe6] ${spanClass}`}
                    >
                      <MediaFrame
                        profile={profile}
                        locale={profileLocale}
                        failed={Boolean(failedImages[profile.id])}
                        onFail={() => setFailedImages((p) => ({ ...p, [profile.id]: true }))}
                        heightClass="aspect-[4/3] md:h-[320px] md:aspect-auto"
                      />
                      <div className="absolute inset-x-0 bottom-0 p-6">
                        <p className="font-mono text-xs tabular-nums text-zinc-300">
                          {profile.aspectRatio} · {profile.fps} {profileUi.fpsUnit} · {profile.shotMin}–
                          {profile.shotMax} {profileUi.secShort}
                        </p>
                        <h3 className="mt-1 text-xl font-semibold text-zinc-50">{loc.name}</h3>
                        <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-zinc-300">
                          {loc.description}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* 3. Mechanism: Workflow & 10 AI Core Modules */}
            <section className="mx-auto max-w-6xl px-6 py-20 border-t border-zinc-800/80">
              <div className="grid gap-14 lg:grid-cols-12">
                <div className="lg:col-span-5">
                  <h2 className="text-2xl font-semibold tracking-tight text-zinc-50 text-balance md:text-3xl">
                    Universal START qanday ishlaydi
                  </h2>
                  <p className="mt-3 text-sm leading-relaxed text-zinc-400">
                    Asl loyiha va xomashyo fayllari himoyalanadi. Studio AI sizning qo‘lda qilgan
                    tahrirlaringizni qayta ishlash vaqtida yo‘qotmasdan saqlab qoladi.
                  </p>

                  <ol className="mt-10 divide-y divide-zinc-800 border-y border-zinc-800">
                    {WORKFLOW_STEPS.map((step) => (
                      <li key={step.num} className="py-5">
                        <h3 className="text-sm font-semibold text-zinc-100">
                          <span className="mr-2 font-mono tabular-nums text-amber-400">
                            {step.num}
                          </span>
                          {step.title}
                        </h3>
                        <p className="mt-1.5 text-sm leading-relaxed text-zinc-400">{step.body}</p>
                      </li>
                    ))}
                  </ol>
                </div>

                <div className="lg:col-span-7 lg:pl-6">
                  <h2 className="text-2xl font-semibold tracking-tight text-zinc-50 md:text-3xl">
                    Yagona AI Core modullari
                  </h2>
                  <p className="mt-3 text-sm leading-relaxed text-zinc-400">
                    Har bir profil uchun alohida dastur o‘rnatilmaydi — quyidagi 10 ta modul vazifa
                    murakkabligiga qarab avtomatik ishga tushadi.
                  </p>

                  <div className="mt-10 grid divide-y divide-zinc-800 border-y border-zinc-800 sm:grid-cols-2 sm:gap-x-8">
                    {CORE_MODULES.map((mod) => (
                      <div key={mod.num} className="py-4">
                        <div className="flex items-baseline gap-2.5">
                          <span className="font-mono text-xs tabular-nums text-zinc-500">
                            {mod.num}
                          </span>
                          <h3 className="text-sm font-semibold text-zinc-100">{mod.name}</h3>
                        </div>
                        <p className="mt-1 text-xs leading-relaxed text-zinc-400">{mod.desc}</p>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </section>

            {/* 4. Conversion Band */}
            <section className="mx-auto max-w-6xl px-6 py-20 border-t border-zinc-800/80">
              <div className="grid items-end gap-10 lg:grid-cols-12">
                <div className="lg:col-span-7">
                  <p className="text-sm text-zinc-400">Shaffof litsenziya modeli</p>
                  <h2 className="mt-3 text-3xl font-semibold tracking-tight text-zinc-50 text-balance md:text-4xl">
                    Yiliga ${overview.billing.yearlyPriceUsd} dan boshlang, faqat kerakli
                    funksiyalarni tanlang
                  </h2>
                  <p className="mt-3 max-w-xl text-sm leading-relaxed text-zinc-400">
                    Har bir hisobda {overview.billing.trialDays} kunlik bepul sinov mavjud. Asosiy
                    obunada {overview.billing.baseSlots} ta funksiya tanlanadi va +3 tadan{' '}
                    {overview.billing.maxSlots} tagacha kengaytiriladi. Qolgan AI kreditlar keyingi
                    davrga o‘tkaziladi.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-5 lg:col-span-5 lg:justify-end">
                  <button
                    type="button"
                    onClick={() => navigate('pricing')}
                    className="inline-flex items-center gap-2 rounded-lg bg-[#f5efe6] px-6 py-3 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white whitespace-nowrap"
                  >
                    Tarif va slotlarni tanlash
                    <ArrowRight className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    onClick={() => navigate('downloads')}
                    className="text-sm font-medium text-zinc-300 underline-offset-4 hover:text-zinc-50 hover:underline whitespace-nowrap"
                  >
                    Desktop yuklab olish
                  </button>
                </div>
              </div>
            </section>
          </>
        ) : route === 'products' ? (
          <div className="mx-auto max-w-6xl px-6 py-14 space-y-12">
            <div className="flex flex-col gap-6 border-b border-zinc-800 pb-8 md:flex-row md:items-end md:justify-between">
              <div className="max-w-xl">
                <h1 className="text-3xl font-semibold tracking-tight text-zinc-50 md:text-4xl">
                  {profileUi.productsTitle}
                </h1>
                <p className="mt-2.5 text-sm leading-relaxed text-zinc-400">
                  {profileUi.productsBody}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3 shrink-0">
                <ProfileLocaleSwitch
                  locale={profileLocale}
                  onChange={setProfileLocale}
                  variant="dark"
                />
                <div className="flex flex-wrap gap-1 rounded-lg border border-white/10 bg-[#121419] p-1">
                  {(
                    [
                      { id: 'all', label: profileUi.filterAll },
                      { id: 'horizontal', label: profileUi.filterHorizontal },
                      { id: 'vertical', label: profileUi.filterVertical },
                      { id: 'music', label: profileUi.filterMusic },
                    ] as const
                  ).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setProfileFilter(item.id)}
                      className={`rounded-md px-3.5 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                        profileFilter === item.id
                          ? 'bg-[#f5efe6] text-[#0b0c0e]'
                          : 'text-zinc-400 hover:text-zinc-100'
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {inspectedProfile && (() => {
              const loc = getLocalizedProfile(inspectedProfile, profileLocale);
              return (
                <section className="grid items-stretch gap-8 border-b border-white/10 pb-12 lg:grid-cols-12">
                  <div className="lg:col-span-6">
                    <MediaFrame
                      profile={inspectedProfile}
                      locale={profileLocale}
                      failed={Boolean(failedImages[inspectedProfile.id])}
                      onFail={() =>
                        setFailedImages((p) => ({ ...p, [inspectedProfile.id]: true }))
                      }
                      heightClass="aspect-[4/3] lg:h-full lg:aspect-auto"
                    />
                  </div>
                  <div className="flex flex-col justify-between space-y-6 lg:col-span-6">
                    <div>
                      <p className="text-xs font-medium text-[#f5efe6]">
                        {loc.projectType} · {loc.colorLook}
                      </p>
                      <h2 className="mt-2 text-3xl font-semibold text-white">
                        {loc.name}
                      </h2>
                      <p className="mt-3 text-sm leading-relaxed text-zinc-300">
                        {loc.description}
                      </p>

                      <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-4 border-y border-white/10 py-5 text-sm sm:grid-cols-3">
                        <div>
                          <dt className="text-xs text-zinc-500">{profileUi.fieldResolution}</dt>
                          <dd className="mt-1 font-mono tabular-nums text-zinc-100">
                            {inspectedProfile.resolution}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-zinc-500">{profileUi.fieldRatioFps}</dt>
                          <dd className="mt-1 font-mono tabular-nums text-zinc-100">
                            {inspectedProfile.aspectRatio} · {inspectedProfile.fps}{' '}
                            {profileUi.fpsUnit}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-zinc-500">{profileUi.fieldShotLen}</dt>
                          <dd className="mt-1 font-mono tabular-nums text-zinc-100">
                            {inspectedProfile.shotMin}–{inspectedProfile.shotMax}{' '}
                            {profileUi.secShort}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-zinc-500">{profileUi.fieldCutOn}</dt>
                          <dd className="mt-1 text-zinc-100">{loc.cutOn}</dd>
                        </div>
                        <div>
                          <dt className="text-xs text-zinc-500">{profileUi.fieldTransition}</dt>
                          <dd className="mt-1 text-zinc-100">{loc.transition}</dd>
                        </div>
                        <div>
                          <dt className="text-xs text-zinc-500">{profileUi.fieldMusicSync}</dt>
                          <dd className="mt-1 text-zinc-100">
                            {inspectedProfile.musicSync
                              ? profileUi.musicActive
                              : profileUi.musicOptional}
                          </dd>
                        </div>
                      </dl>

                      <div className="mt-5 space-y-2 text-xs text-zinc-400">
                        <p>
                          {profileUi.fieldAnalysisModules}:{' '}
                          <span className="text-zinc-200">{loc.analysisModules.join(' · ')}</span>
                        </p>
                        <p>
                          {profileUi.fieldTimelineTracks}:{' '}
                          <span className="text-zinc-200">{loc.timelineTracks.join(' · ')}</span>
                        </p>
                      </div>
                    </div>

                    <div>
                      <button
                        type="button"
                        onClick={() => navigate('workspace')}
                        className="inline-flex items-center gap-2 rounded-lg bg-[#f5efe6] px-5 py-2.5 text-sm font-semibold text-[#0b0c0e] hover:bg-white whitespace-nowrap"
                      >
                        {profileUi.calcCreditsBtn}
                        <ArrowRight className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                </section>
              );
            })()}

            <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
              {filteredProfiles.map((profile) => {
                const selected = inspectedProfile?.id === profile.id;
                const loc = getLocalizedProfile(profile, profileLocale);
                return (
                  <button
                    key={profile.id}
                    type="button"
                    onClick={() => setActiveProfileId(profile.id)}
                    className={`group overflow-hidden rounded-xl border text-left transition-colors ${
                      selected
                        ? 'border-[#f5efe6] bg-[#14171d]'
                        : 'border-white/10 bg-[#101217] hover:border-white/25'
                    }`}
                  >
                    <MediaFrame
                      profile={profile}
                      locale={profileLocale}
                      failed={Boolean(failedImages[profile.id])}
                      onFail={() => setFailedImages((p) => ({ ...p, [profile.id]: true }))}
                    />
                    <div className="p-4">
                      <p className="font-mono text-[11px] tabular-nums text-zinc-400">
                        {profile.aspectRatio} · {profile.fps} {profileUi.fpsUnit}
                      </p>
                      <h3 className="mt-1 text-base font-semibold text-zinc-100">{loc.name}</h3>
                      <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-zinc-400">
                        {loc.description}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        ) : route === 'pricing' ? (
          <div className="mx-auto max-w-6xl px-6 py-14 space-y-14">
            <div className="max-w-2xl border-b border-zinc-800 pb-8">
              <h1 className="text-3xl font-semibold tracking-tight text-zinc-50 md:text-4xl">
                Litsenziya va tariflar
              </h1>
              <p className="mt-2.5 text-sm leading-relaxed text-zinc-400">
                {overview.billing.trialDays} kunlik bir martalik sinov, $
                {overview.billing.yearlyPriceUsd} yillik asosiy obuna va qolgan AI kreditlarni
                keyingi davrga o‘tkazish.{' '}
                {overview.billing.onlinePaymentsEnabled
                  ? 'Barcha to‘lovlar server orqali imzo bilan tasdiqlanadi.'
                  : 'Hozircha 3 kunlik bepul sinov va administrator orqali kalit berish faol (onlayn to‘lov tizimlari vaqtinchalik to‘xtatilgan).'}
              </p>
            </div>

            <div className="grid gap-12 lg:grid-cols-12">
              <div className="space-y-8 lg:col-span-5">
                <div className="border-b border-zinc-800 pb-6">
                  <p className="text-xs text-zinc-400">Bepul sinov · {overview.billing.trialDays} kun</p>
                  <div className="mt-2 font-mono text-3xl font-semibold tabular-nums text-zinc-50">
                    $0
                  </div>
                  <p className="mt-2 text-sm text-zinc-400">
                    3 ta funksiya sloti va 10 AI kredit. Muddat tugagach tayyor Premiere
                    loyihalaringiz ochiq qoladi.
                  </p>
                </div>

                <div>
                  <p className="text-xs text-amber-400">Yillik asosiy obuna</p>
                  <div className="mt-2 flex items-baseline gap-2">
                    <span className="font-mono text-5xl font-bold tabular-nums text-zinc-50">
                      ${yearlyTotal}
                    </span>
                    <span className="text-sm text-zinc-400">/ yil</span>
                  </div>
                  <p className="mt-2 text-sm text-zinc-400">
                    {slotLimit} ta faol funksiya · AI kreditlar carry-over · 3 kunlik oflayn grace
                    davri.
                  </p>

                  <div className="mt-6 grid grid-cols-4 gap-2">
                    {[0, 1, 2, 3].map((packs) => {
                      const slots =
                        overview.billing.baseSlots + packs * overview.billing.addonIncrement;
                      return (
                        <button
                          key={packs}
                          type="button"
                          onClick={() => setAddonPacks(packs)}
                          className={`rounded-lg border py-2.5 font-mono text-xs font-medium tabular-nums transition-colors ${
                            addonPacks === packs
                              ? 'border-[#f5efe6] bg-[#f5efe6] text-[#0b0c0e]'
                              : 'border-white/10 bg-[#121419] text-zinc-300 hover:border-white/30'
                          }`}
                        >
                          {slots} slot
                        </button>
                      );
                    })}
                  </div>

                  <button
                    type="button"
                    onClick={() => {
                      if (signedIn) {
                        navigate('licenses');
                      } else {
                        setPendingPostAuthRoute('licenses');
                        navigate('auth');
                      }
                    }}
                    className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[#f5efe6] px-6 py-3 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white"
                  >
                    {signedIn ? 'Litsenziyalarga o‘tish va qo‘llash' : 'Hisob ochish va boshlash'}
                    <ArrowRight className="h-4 w-4" />
                  </button>
                </div>
              </div>

              <div className="lg:col-span-7">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-800 pb-3">
                  <h2 className="text-base font-semibold text-zinc-100">
                    {profileUi.pricingPickTitle}
                  </h2>
                  <div className="flex items-center gap-3 shrink-0">
                    <ProfileLocaleSwitch
                      locale={profileLocale}
                      onChange={setProfileLocale}
                      variant="dark"
                    />
                    <span className="font-mono text-xs tabular-nums text-zinc-400">
                      {pickedCaps.length} / {slotLimit}
                    </span>
                  </div>
                </div>
                <div className="divide-y divide-zinc-800 border-b border-zinc-800">
                  {overview.capabilities.map((cap) => {
                    const checked = pickedCaps.includes(cap.id);
                    const disabled = !checked && pickedCaps.length >= slotLimit;
                    const capLabel = getLocalizedCapabilityLabel(
                      cap.id,
                      cap.label,
                      profileLocale,
                    );
                    return (
                      <label
                        key={cap.id}
                        className={`flex items-center justify-between gap-4 py-3 text-sm ${
                          disabled ? 'cursor-not-allowed opacity-45' : 'cursor-pointer'
                        }`}
                      >
                        <span className="flex items-center gap-3 text-zinc-200">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={disabled}
                            onChange={() =>
                              setPickedCaps((prev) =>
                                prev.includes(cap.id)
                                  ? prev.filter((id) => id !== cap.id)
                                  : prev.length < slotLimit
                                    ? [...prev, cap.id]
                                    : prev,
                              )
                            }
                            className="h-4 w-4 accent-amber-500"
                          />
                          {capLabel}
                        </span>
                        <span className="text-xs text-zinc-500">
                          {cap.category === 'profile'
                            ? profileUi.capCategoryProfile
                            : profileUi.capCategoryEngine}
                        </span>
                      </label>
                    );
                  })}
                </div>
              </div>
            </div>

            <section className="border-t border-zinc-800 pt-10">
              {overview.billing.onlinePaymentsEnabled ? (
                <>
                  <h2 className="text-lg font-semibold text-zinc-100">
                    Qo‘llab-quvvatlanadigan to‘lovlar
                  </h2>
                  <div className="mt-4 divide-y divide-zinc-800 border-y border-zinc-800">
                    {overview.billing.providers.map((provider) => (
                      <div
                        key={provider.id}
                        className="flex flex-wrap items-center justify-between gap-4 py-4 text-sm"
                      >
                        <div>
                          <span className="font-medium text-zinc-100">{provider.name}</span>
                          <span className="ml-3 text-xs text-zinc-500">{provider.region}</span>
                        </div>
                        <div className="flex flex-wrap items-center gap-3 text-xs">
                          <span className="text-zinc-400">{provider.signatureMode}</span>
                          <span
                            className={
                              provider.checkoutReady
                                ? 'text-emerald-400 font-medium'
                                : 'text-zinc-500'
                            }
                          >
                            {provider.checkoutReady
                              ? 'Avtomatik to‘lov tayyor'
                              : 'Sozlanmoqda · admin orqali'}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              ) : (
                <div className="flex flex-wrap items-start justify-between gap-6 border border-zinc-800 bg-[#111318] p-6">
                  <div className="max-w-2xl space-y-2">
                    <h2 className="text-base font-semibold text-zinc-100">
                      Onlayn to‘lovlar vaqtinchalik to‘xtatilgan
                    </h2>
                    <p className="text-xs leading-relaxed text-zinc-400">
                      Click, Payme va Stripe orqali avtomatik onlayn to‘lov qabul qilish vaqtinchalik
                      ishlatilmaydi. Hozircha hisobingizda 3 kunlik bepul sinovni yoqishingiz yoki
                      Telegram botni ulab aktivatsiya kalitingizni bevosita Telegram orqali olishingiz
                      mumkin.
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2.5">
                    {overview.telegram?.botUrl && (
                      <a
                        href={overview.telegram.botUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="bg-amber-500 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-400"
                      >
                        Telegram bot (@{overview.telegram.botUsername})
                      </a>
                    )}
                    <a
                      href="mailto:karimov.video.edit@gmail.com"
                      className="border border-zinc-700 px-4 py-2 text-xs font-medium text-zinc-200 hover:border-amber-500 hover:text-amber-400"
                    >
                      karimov.video.edit@gmail.com
                    </a>
                  </div>
                </div>
              )}
            </section>
          </div>
        ) : route === 'downloads' ? (
          <div className="mx-auto max-w-6xl px-6 py-14 space-y-14">
            <div className="flex flex-wrap items-end justify-between gap-6 border-b border-zinc-800 pb-8">
              <div className="max-w-xl">
                <h1 className="text-3xl font-semibold tracking-tight text-zinc-50 md:text-4xl">
                  Studio AI Desktop (.exe)
                </h1>
                <p className="mt-2.5 text-sm leading-relaxed text-zinc-400">
                  Windows 10/11 (64-bit) uchun tayyor bitta o‘rnatuvchi fayl. Dastur bilan birga
                  Adobe Premiere Pro boshqaruv paneli ham avtomatik o‘rnatiladi.
                </p>
              </div>
              <div className="flex gap-1 border border-zinc-800 bg-[#111318] p-1">
                {(['stable', 'beta'] as const).map((ch) => (
                  <button
                    key={ch}
                    type="button"
                    onClick={() => setReleaseChannel(ch)}
                    className={`px-4 py-1.5 text-xs font-medium whitespace-nowrap ${
                      releaseChannel === ch
                        ? 'bg-zinc-100 text-zinc-950'
                        : 'text-zinc-400 hover:text-zinc-100'
                    }`}
                  >
                    {ch === 'stable' ? 'Barqaror' : 'Beta'}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid gap-12 lg:grid-cols-12">
              <div className="space-y-6 lg:col-span-6">
                <div>
                  <p className="font-mono text-xs text-amber-400">
                    v{releaseMeta.version} ·{' '}
                    {releaseChannel === 'stable' ? 'Barqaror reliz' : 'Sinov versiyasi'}
                  </p>
                  <h2 className="mt-2 break-all font-mono text-xl font-semibold text-zinc-50">
                    {releaseMeta.fileName || `StudioAI-Setup-${releaseMeta.version}-win64.exe`}
                  </h2>
                  <p className="mt-2 text-sm leading-relaxed text-zinc-400">
                    Hech qanday qo‘shimcha buyruq yoki qo‘lda sozlash talab etilmaydi — oddiy
                    Windows dasturi kabi bir necha bosishda o‘rnatiladi.
                  </p>
                </div>

                {releaseMeta.fileReady ? (
                  <div className="space-y-2.5">
                    <a
                      href={getSafeReleaseHref(releaseMeta.downloadUrl)}
                      download={releaseMeta.fileName || undefined}
                      rel="noopener noreferrer"
                      className="inline-flex w-full items-center justify-center gap-2.5 rounded-lg bg-[#f5efe6] px-6 py-3.5 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white sm:w-auto"
                    >
                      <Download className="h-4 w-4" />
                      Windows uchun yuklab olish (.exe)
                      {releaseMeta.sizeBytes > 0
                        ? ` · ${(releaseMeta.sizeBytes / 1048576).toFixed(1)} MB`
                        : ''}
                    </a>
                    <p className="text-xs text-zinc-500">
                      64-bit o‘rnatuvchi · Fayl yaxlitligi SHA-256 orqali tasdiqlangan
                    </p>
                  </div>
                ) : (
                  <div className="space-y-4 rounded-xl border border-white/10 bg-[#121419] p-5">
                    <div>
                      <p className="text-sm font-medium text-zinc-100">
                        {releaseChannel === 'stable' ? 'Barqaror' : 'Beta'} kanal uchun tayyor
                        .exe fayl hali joylanmagan
                      </p>
                      <p className="mt-1 text-xs leading-relaxed text-zinc-400">
                        {account?.role === 'owner'
                          ? 'Egasi panelidan tayyor StudioAI-Setup.exe faylini yuklashingiz bilan yuklab olish tugmasi shu yerda avtomatik faollashadi.'
                          : 'Yangi Windows o‘rnatuvchisi tez orada shu sahifada paydo bo‘ladi. Ungacha kabinetda hisobingizni ochib qo‘yishingiz mumkin.'}
                      </p>
                    </div>
                    {account?.role === 'owner' ? (
                      <button
                        type="button"
                        onClick={() => navigate('admin-owner')}
                        className="inline-flex items-center gap-2 rounded-lg bg-[#f5efe6] px-5 py-2.5 text-xs font-semibold text-[#0b0c0e] hover:bg-white"
                      >
                        .exe faylni yuklash (Egasi paneli)
                        <ArrowRight className="h-3.5 w-3.5" />
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => navigate(signedIn ? 'cabinet' : 'auth')}
                        className="inline-flex items-center gap-2 rounded-lg border border-white/15 px-4 py-2 text-xs font-medium text-zinc-100 hover:border-white/40"
                      >
                        {signedIn ? 'Kabinetga o‘tish' : 'Hisobga kirish'}
                        <ArrowRight className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                )}

                <dl className="divide-y divide-zinc-800 border-y border-zinc-800 text-sm">
                  <div className="flex justify-between py-3">
                    <dt className="text-zinc-400">Fayl turi</dt>
                    <dd className="text-zinc-100">Windows o‘rnatuvchi (.exe)</dd>
                  </div>
                  <div className="flex justify-between py-3">
                    <dt className="text-zinc-400">Adobe Premiere Pro</dt>
                    <dd className="font-mono tabular-nums text-zinc-100">
                      {overview.cep.premiereRange}
                    </dd>
                  </div>
                  <div className="flex justify-between py-3">
                    <dt className="text-zinc-400">Premiere panel nomi</dt>
                    <dd className="text-zinc-100">{overview.cep.menuTitle}</dd>
                  </div>
                  {releaseMeta.sizeBytes > 0 && (
                    <div className="flex justify-between py-3">
                      <dt className="text-zinc-400">Fayl hajmi</dt>
                      <dd className="font-mono tabular-nums text-zinc-100">
                        {(releaseMeta.sizeBytes / 1048576).toFixed(1)} MB
                      </dd>
                    </div>
                  )}
                  {releaseMeta.publishedAt && (
                    <div className="flex justify-between py-3">
                      <dt className="text-zinc-400">Nashr sanasi</dt>
                      <dd className="font-mono tabular-nums text-zinc-100">
                        {new Date(releaseMeta.publishedAt).toLocaleDateString('uz-UZ', {
                          year: 'numeric',
                          month: 'short',
                          day: 'numeric',
                        })}
                      </dd>
                    </div>
                  )}
                  {releaseMeta.sha256 && (
                    <div className="space-y-1.5 py-3">
                      <div className="flex items-center justify-between gap-4">
                        <dt className="text-zinc-400">SHA-256 tekshiruv kodi</dt>
                        <button
                          type="button"
                          onClick={() => void handleCopy('release-sha', releaseMeta.sha256)}
                          className="inline-flex items-center gap-1 text-xs font-medium text-amber-400 hover:text-amber-300"
                        >
                          {copiedId === 'release-sha' ? (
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
                      <dd className="break-all font-mono text-xs text-zinc-300">
                        {releaseMeta.sha256}
                      </dd>
                    </div>
                  )}
                </dl>
              </div>

              <div className="lg:col-span-6">
                <h2 className="border-b border-zinc-800 pb-3 text-base font-semibold text-zinc-100">
                  4 qadamda o‘rnatish tartibi
                </h2>
                <ol className="divide-y divide-zinc-800 border-b border-zinc-800">
                  {EXE_INSTALL_STEPS.map((step) => (
                    <li key={step.num} className="grid grid-cols-12 gap-4 py-5">
                      <span className="col-span-2 font-mono text-sm font-semibold tabular-nums text-amber-400">
                        {step.num}
                      </span>
                      <div className="col-span-10 space-y-1">
                        <h3 className="text-sm font-semibold text-zinc-100">{step.title}</h3>
                        <p className="text-sm leading-relaxed text-zinc-400">{step.body}</p>
                      </div>
                    </li>
                  ))}
                </ol>
              </div>
            </div>

            <section className="border-t border-zinc-800 pt-10">
              <h2 className="text-base font-semibold text-zinc-100">Kompyuter talablari</h2>
              <dl className="mt-5 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
                {SYSTEM_REQUIREMENTS.map((req) => (
                  <div key={req.label} className="border-l border-zinc-800 pl-4">
                    <dt className="text-xs text-zinc-500">{req.label}</dt>
                    <dd className="mt-1 text-sm font-medium text-zinc-100">{req.value}</dd>
                  </div>
                ))}
              </dl>
            </section>
          </div>
        ) : route === 'support' ? (
          <div className="mx-auto max-w-6xl px-6 py-14 space-y-14">
            <div className="flex flex-wrap items-end justify-between gap-6 border-b border-zinc-800 pb-8">
              <div className="max-w-xl">
                <h1 className="text-3xl font-semibold tracking-tight text-zinc-50 md:text-4xl">
                  Texnik yordam
                </h1>
                <p className="mt-2.5 text-sm leading-relaxed text-zinc-400">
                  Rasmiy murojaat manzili:{' '}
                  <a
                    href="mailto:karimov.video.edit@gmail.com"
                    className="text-amber-400 underline-offset-4 hover:underline"
                  >
                    karimov.video.edit@gmail.com
                  </a>
                  {overview.telegram?.botUrl && (
                    <>
                      {' '}
                      · Telegram bot:{' '}
                      <a
                        href={overview.telegram.botUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-amber-400 underline-offset-4 hover:underline"
                      >
                        @{overview.telegram.botUsername}
                      </a>
                    </>
                  )}
                </p>
              </div>
              {(account?.role === 'owner' || account?.role === 'staff') && (
                <button
                  type="button"
                  disabled={verifying}
                  onClick={() => void runDiagnostics()}
                  className="inline-flex items-center gap-2 bg-amber-500 px-5 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-amber-400 disabled:opacity-60 whitespace-nowrap"
                >
                  {verifying ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Play className="h-4 w-4" />
                  )}
                  Tizimni tekshirish
                </button>
              )}
            </div>

            {verifyError && <p className="text-sm text-red-400">{verifyError}</p>}
            {verifyResult && (
              <div className="divide-y divide-zinc-800 border-y border-zinc-800">
                {verifyResult.checks.map((check) => (
                  <div
                    key={check.name}
                    className="flex flex-col gap-1 py-3.5 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <span className="flex items-center gap-2.5 text-sm text-zinc-100">
                      {check.ok ? (
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                      ) : (
                        <XCircle className="h-4 w-4 shrink-0 text-red-400" />
                      )}
                      {check.name}
                    </span>
                    <span className="font-mono text-xs text-zinc-400">{check.detail}</span>
                  </div>
                ))}
              </div>
            )}

            <div className="max-w-3xl divide-y divide-zinc-800 border-y border-zinc-800">
              {FAQ_ITEMS.map((item, idx) => {
                const open = openFaq === idx;
                return (
                  <div key={item.q}>
                    <button
                      type="button"
                      onClick={() => setOpenFaq(open ? -1 : idx)}
                      className="flex w-full items-center justify-between gap-4 py-5 text-left text-base font-medium text-zinc-100 hover:text-amber-400"
                    >
                      <span>{item.q}</span>
                      <ChevronDown
                        className={`h-4 w-4 shrink-0 text-zinc-500 transition-transform ${
                          open ? 'rotate-180' : ''
                        }`}
                      />
                    </button>
                    {open && (
                      <p className="pb-5 text-sm leading-relaxed text-zinc-400">{item.a}</p>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        ) : route === 'design-preview' ? (
          <Suspense
            fallback={
              <div className="flex min-h-[50vh] items-center justify-center text-sm text-zinc-400">
                <Loader2 className="mr-2.5 h-4 w-4 animate-spin text-amber-500" />
                Yuklanmoqda...
              </div>
            }
          >
            <DesignPreviewGallery
              onBackHome={() => navigate('home')}
              onOpenAdminOwner={() => navigate('admin-owner')}
            />
          </Suspense>
        ) : isAccountRoute ? (
          <Suspense
            fallback={
              <div className="flex min-h-[50vh] items-center justify-center text-sm text-zinc-400">
                <Loader2 className="mr-2.5 h-4 w-4 animate-spin text-amber-500" />
                Yuklanmoqda...
              </div>
            }
          >
            <StudioAiAccountViews
              page={route}
              overview={overview}
              authReady={authReady}
              signedIn={signedIn}
              account={account}
              draftAddonPacks={addonPacks}
              draftPickedCaps={pickedCaps}
              draftProfileId={inspectedProfile?.id}
              pendingPostAuthRoute={pendingPostAuthRoute}
              onConsumePostAuthRoute={() => setPendingPostAuthRoute(null)}
              onAccountLoaded={setAccount}
              onNavigate={(next) => navigate(next)}
              onReleasePublished={() => setReleaseVersionTick((t) => t + 1)}
            />
          </Suspense>
        ) : null}
      </main>

      {/* Quiet Noir Atelier Footer */}
      <footer className="mt-16 border-t border-white/10 bg-[#08090b]">
        <div className="mx-auto max-w-6xl px-6 py-14">
          <div className="grid gap-10 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <div className="text-base font-bold text-white">Studio AI</div>
              <p className="mt-2 text-xs leading-relaxed text-zinc-500">
                Karimov Production · Adobe Premiere Pro bilan ishlaydigan intellektual montaj
                boshqaruv ekotizimi.
              </p>
            </div>
            <div>
              <div className="text-xs font-medium text-zinc-300">Mahsulot</div>
              <ul className="mt-3 space-y-2 text-xs text-zinc-500">
                <li>
                  <button type="button" onClick={() => navigate('home')} className="hover:text-zinc-200">
                    Bosh sahifa
                  </button>
                </li>
                <li>
                  <button type="button" onClick={() => navigate('products')} className="hover:text-zinc-200">
                    8 ta AI profil
                  </button>
                </li>
                <li>
                  <button type="button" onClick={() => navigate('pricing')} className="hover:text-zinc-200">
                    Tariflar va slotlar
                  </button>
                </li>
                <li>
                  <button type="button" onClick={() => navigate('downloads')} className="hover:text-zinc-200">
                    Desktop yuklab olish
                  </button>
                </li>
              </ul>
            </div>
            <div>
              <div className="text-xs font-medium text-zinc-300">Kabinet</div>
              <ul className="mt-3 space-y-2 text-xs text-zinc-500">
                <li>
                  <button type="button" onClick={() => navigate('auth')} className="hover:text-zinc-200">
                    Kirish / Ro‘yxatdan o‘tish
                  </button>
                </li>
                <li>
                  <button type="button" onClick={() => navigate('cabinet')} className="hover:text-zinc-200">
                    Foydalanuvchi kabineti
                  </button>
                </li>
                <li>
                  <button type="button" onClick={() => navigate('licenses')} className="hover:text-zinc-200">
                    Litsenziya markazi
                  </button>
                </li>
                <li>
                  <button type="button" onClick={() => navigate('devices')} className="hover:text-zinc-200">
                    Qurilmalar boshqaruvi
                  </button>
                </li>
                <li>
                  <button type="button" onClick={() => navigate('workspace')} className="hover:text-zinc-200">
                    AI ish maydoni
                  </button>
                </li>
              </ul>
            </div>
            <div>
              <div className="text-xs font-medium text-zinc-300">Boshqaruv va yordam</div>
              <ul className="mt-3 space-y-2 text-xs text-zinc-500">
                <li>
                  <button type="button" onClick={() => navigate('support')} className="hover:text-zinc-200">
                    Texnik yordam
                  </button>
                </li>
                <li>
                  <button
                    type="button"
                    onClick={() => navigate('design-preview')}
                    className="text-zinc-400 hover:text-[#f5efe6]"
                  >
                    Dizayn namunalari (JPEG)
                  </button>
                </li>
                {account?.role === 'owner' && (
                  <li>
                    <button type="button" onClick={() => navigate('admin-owner')} className="hover:text-zinc-200">
                      Egasi admin paneli
                    </button>
                  </li>
                )}
                {(account?.role === 'owner' || account?.role === 'staff') && (
                  <li>
                    <button type="button" onClick={() => navigate('admin-staff')} className="hover:text-zinc-200">
                      Xodim admin paneli
                    </button>
                  </li>
                )}
                {account?.role === 'owner' && (
                  <li>
                    <button
                      type="button"
                      onClick={() => onOpenCodeStudio()}
                      className="text-zinc-400 underline-offset-4 hover:text-zinc-100 hover:underline"
                    >
                      Loyiha kodlarini ochish
                    </button>
                  </li>
                )}
                {account?.role !== 'owner' && (
                  <li>
                    <a
                      href="mailto:karimov.video.edit@gmail.com"
                      className="hover:text-zinc-200"
                    >
                      Aloqa (Email)
                    </a>
                  </li>
                )}
              </ul>
            </div>
          </div>
          <div className="mt-12 flex flex-wrap items-center justify-between gap-4 border-t border-white/10 pt-6 text-xs text-zinc-600">
            <span>© 2026 Karimov Production. Studio AI 1.0</span>
            <span>karimov.video.edit@gmail.com</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
