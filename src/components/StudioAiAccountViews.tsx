import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import {
  Check,
  Copy,
  Download,
  ExternalLink,
  KeyRound,
  Link2,
  Loader2,
  LogOut,
  MessageSquare,
  RefreshCw,
  Send,
  Trash2,
  Unlink,
  Upload,
} from 'lucide-react';
import { authFetch, logOut, signInWithGoogle, uploadReleaseExeWithProgress } from '../lib/firebase';
import {
  getLocalizedCapabilityLabel,
  getLocalizedProfileName,
  getProfileUi,
  useProfileLocale,
} from '../lib/profileTranslations';
import { ProfileLocaleSwitch } from './ProfileLocaleSwitch';
import type { StudioAiOverview } from '../types/studio';

export type AccountRoute =
  | 'auth'
  | 'cabinet'
  | 'licenses'
  | 'devices'
  | 'workspace'
  | 'admin-owner'
  | 'admin-staff';

export interface StudioAccount {
  id: number;
  uid: string;
  email: string;
  fullName: string;
  role: 'customer' | 'staff' | 'owner' | string;
  emailVerified: boolean;
}

interface TrialRecord {
  deviceId: string;
  startedAt: number;
  expiresAt: number;
}

interface SubscriptionRecord {
  subscriptionId: string;
  plan: string;
  priceUsd: number;
  status: string;
  expiresAt: number;
  maxDevices: number;
  maxSlots: number;
  selectedFeatures: string[];
  aiCreditsRemaining: number;
  aiCreditsCarryover: boolean;
}

interface DeviceRecord {
  subscriptionId?: string;
  deviceId: string;
  deviceName: string;
  status: string;
  activatedAt: number;
  lastSeenAt: number;
}

interface PaymentOrderRecord {
  id: string;
  provider: string;
  plan: string;
  addonPacks: number;
  amountUsd: number;
  amountUzs: number;
  status: string;
  createdAt: string;
  paidAt: string | null;
}

interface WorkspaceEstimateRecord {
  id: string;
  projectTitle: string;
  profileId: string;
  clipCount: number;
  cameraCount: number;
  hasTranscript: boolean;
  executionTier: string;
  estimatedCredits: number;
  creditsReserved: boolean;
  createdAt: string;
}

interface AdminUserRow {
  id: number;
  email: string;
  fullName: string;
  role: string;
  emailVerified: boolean;
  telegramLinked?: boolean;
  telegramUsername?: string;
  createdAt: string;
}

interface AdminSubRow {
  subscriptionId: string;
  userId: number;
  userEmail: string;
  userName: string;
  plan: string;
  priceUsd: number;
  status: string;
  maxDevices: number;
  maxSlots: number;
  aiCreditsRemaining: number;
  paymentReference: string;
  expiresAt: number;
  telegramLinked?: boolean;
  telegramUsername?: string;
}

interface AdminDeviceRow {
  id: number;
  subscriptionId: string;
  deviceId: string;
  deviceName: string;
  status: string;
  activatedAt: number;
  lastSeenAt: number;
  userEmail: string;
  ownerRole: string;
  plan: string;
}

interface AdminAuditRow {
  id: string;
  actorEmail: string;
  action: string;
  targetId: string;
  createdAt: string;
}

interface TelegramLinkStatus {
  linked: boolean;
  telegramUsername: string;
  telegramFirstName: string;
  linkedAt: string;
}

interface TelegramBotDiagnostics {
  configured: boolean;
  botUsername: string | null;
  botName: string | null;
  botUrl: string | null;
  mode: 'webhook' | 'polling' | 'unconfigured';
  webhookUrl: string;
  pendingUpdates: number;
  lastError: string;
}

interface AdminOverviewData {
  role: string;
  linkedTelegramCount?: number;
  users: AdminUserRow[];
  subscriptions: AdminSubRow[];
  devices: AdminDeviceRow[];
  releases: Array<{
    id: string;
    channel: string;
    version: string;
    downloadUrl: string;
    sha256: string;
    sizeBytes: number;
    publishedAt: string;
  }>;
  auditEvents: AdminAuditRow[];
}

interface StudioAiAccountViewsProps {
  page: AccountRoute;
  overview: StudioAiOverview;
  authReady: boolean;
  signedIn: boolean;
  account: StudioAccount | null;
  draftAddonPacks?: number;
  draftPickedCaps?: string[];
  draftProfileId?: string;
  pendingPostAuthRoute?: AccountRoute | null;
  onConsumePostAuthRoute?: () => void;
  onAccountLoaded: (account: StudioAccount | null) => void;
  onNavigate: (page: AccountRoute) => void;
  onReleasePublished: () => void;
}

const ROLE_LABELS: Record<string, string> = {
  owner: 'Egasi',
  staff: 'Xodim',
  customer: 'Foydalanuvchi',
};

const PLAN_LABELS: Record<string, string> = {
  owner: 'Egasi (to‘liq)',
  yearly: 'Yillik',
  monthly: 'Oylik',
};

const STATUS_LABELS: Record<string, string> = {
  active: 'Faol',
  revoked: 'Bekor qilingan',
  expired: 'Muddati tugagan',
  deactivated: 'Uzilgan',
};

const AUDIT_ACTION_LABELS: Record<string, string> = {
  'owner.full_control_granted': 'Asosiy egasi vakolati berildi',
  'owner.upload_release_exe': 'Yangi .exe o‘rnatuvchi yuklandi',
  'owner.publish_release': 'Yangi reliz havolasi chiqarildi',
  'owner.delete_release': 'Reliz o‘chirildi',
  'owner.set_role': 'Foydalanuvchi roli o‘zgartirildi',
  'admin.create_subscription': 'Yangi obuna yaratildi',
  'admin.update_subscription': 'Obuna uzaytirildi yoki kredit qo‘shildi',
  'admin.rotate_key': 'Aktivatsiya kaliti yangilandi',
  'admin.revoke_subscription': 'Obuna bekor qilindi',
  'admin.deactivate_device': 'Qurilma admin tomonidan uzildi',
  'license.trial_claim': '3 kunlik sinov faollashtirildi',
  'license.activate': 'Qurilmada litsenziya faollashtirildi',
  'license.rotate_own_key': 'Foydalanuvchi desktop kalitini yangiladi',
  'desktop.activate': 'Windows dasturi faollashtirildi',
  'entitlement.select': 'Faol modullar yangilandi',
  'entitlements.select': 'Faol modullar yangilandi',
  'device.deactivate': 'Qurilma uzildi',
  'billing.checkout_created': 'To‘lov buyurtmasi yaratildi',
  'billing.payment_completed': 'Onlayn to‘lov tasdiqlandi',
  'workspace.estimate_saved': 'AI montaj rejasi saqlandi',
  'workspace.credits_reserved': 'AI kreditlar band qilindi',
  'telegram.account_linked': 'Telegram bot hisobga ulandi',
  'telegram.account_unlinked': 'Telegram bot hisobdan uzildi',
  'telegram.key_sent': 'Aktivatsiya kaliti Telegram botga yuborildi',
};

const ORDER_STATUS_LABELS: Record<string, string> = {
  pending: 'Kutilmoqda',
  prepared: 'Tasdiqlanmoqda',
  paid: 'To‘langan',
  cancelled: 'Bekor qilingan',
  failed: 'Xatolik',
};

const ALLOWED_CHECKOUT_HOSTS = new Set(['my.click.uz', 'checkout.paycom.uz', 'checkout.stripe.com']);

function getSafeCheckoutUrl(rawUrl: string): string | null {
  try {
    const parsed = new URL(rawUrl.trim());
    if (parsed.protocol === 'https:' && ALLOWED_CHECKOUT_HOSTS.has(parsed.hostname.toLowerCase())) {
      return parsed.toString();
    }
  } catch {
    // Reject malformed or untrusted redirect URLs.
  }
  return null;
}

function getSafeAdminDownloadHref(rawUrl: string): string {
  const cleaned = rawUrl.trim();
  if (cleaned.startsWith('/downloads/') && !cleaned.includes('..') && !cleaned.includes('//')) {
    return cleaned;
  }
  try {
    const parsed = new URL(cleaned);
    if (parsed.protocol === 'https:') return parsed.toString();
  } catch {
    // Reject unsafe URL schemes.
  }
  return '#';
}

function formatDateFromUnix(sec: number): string {
  if (!sec) return '—';
  return new Date(sec * 1000).toLocaleDateString('uz-UZ', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

function formatIsoDate(iso: string): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString('uz-UZ', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

async function apiJson<T>(url: string, init: RequestInit = {}): Promise<T> {
  const resp = await authFetch(url, init);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    throw new Error(data.detail || data.error || 'So‘rovni bajarib bo‘lmadi.');
  }
  return data as T;
}

export function StudioAiAccountViews({
  page,
  overview,
  authReady,
  signedIn,
  account,
  draftAddonPacks,
  draftPickedCaps,
  draftProfileId,
  pendingPostAuthRoute,
  onConsumePostAuthRoute,
  onAccountLoaded,
  onNavigate,
  onReleasePublished,
}: StudioAiAccountViewsProps) {
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [trial, setTrial] = useState<TrialRecord | null>(null);
  const [subscription, setSubscription] = useState<SubscriptionRecord | null>(null);
  const [devices, setDevices] = useState<DeviceRecord[]>([]);
  const [orders, setOrders] = useState<PaymentOrderRecord[]>([]);
  const [estimates, setEstimates] = useState<WorkspaceEstimateRecord[]>([]);
  const [selectedCaps, setSelectedCaps] = useState<string[]>([]);

  const [deviceId, setDeviceId] = useState('');
  const [deviceName, setDeviceName] = useState('Windows Workstation');
  const [activationKey, setActivationKey] = useState('');
  const [confirmRotateOwnKey, setConfirmRotateOwnKey] = useState(false);
  const [confirmRotateTelegram, setConfirmRotateTelegram] = useState(false);

  // Telegram user & owner state
  const [telegramLink, setTelegramLink] = useState<TelegramLinkStatus | null>(null);
  const [tgLinkCode, setTgLinkCode] = useState<{
    token: string;
    deepLink: string | null;
    botUsername: string | null;
  } | null>(null);
  const [copiedTgCode, setCopiedTgCode] = useState(false);
  const [tgDiag, setTgDiag] = useState<TelegramBotDiagnostics | null>(null);

  const [checkoutPlan, setCheckoutPlan] = useState<'yearly' | 'monthly'>('yearly');
  const [checkoutAddons, setCheckoutAddons] = useState(draftAddonPacks ?? 0);
  const [pendingCheckoutLink, setPendingCheckoutLink] = useState<{
    provider: string;
    url: string;
    orderId: string;
  } | null>(null);

  // Admin state
  type AdminTab = 'subs' | 'devices' | 'users' | 'releases' | 'telegram' | 'audit';
  const [adminTab, setAdminTab] = useState<AdminTab>('subs');
  const autoDownloadFiredRef = useRef<string | null>(null);
  const [adminSearch, setAdminSearch] = useState('');
  const [subStatusFilter, setSubStatusFilter] = useState<'all' | 'active' | 'revoked' | 'expired'>(
    'all',
  );
  const [confirmRevokeSubId, setConfirmRevokeSubId] = useState<string | null>(null);
  const [confirmDeactivateDevId, setConfirmDeactivateDevId] = useState<number | null>(null);
  const [confirmRoleUserId, setConfirmRoleUserId] = useState<number | null>(null);

  const [adminData, setAdminData] = useState<AdminOverviewData | null>(null);
  const [adminError, setAdminError] = useState('');
  const [issuedKey, setIssuedKey] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState(false);

  const [subTargetEmail, setSubTargetEmail] = useState('');
  const [subPlan, setSubPlan] = useState<'yearly' | 'monthly'>('yearly');
  const [subDays, setSubDays] = useState(365);
  const [subDevices, setSubDevices] = useState(2);
  const [subAddonPacks, setSubAddonPacks] = useState(0);
  const [subCredits, setSubCredits] = useState(200);
  const [subPayRef, setSubPayRef] = useState('');
  const [subSendTelegram, setSubSendTelegram] = useState(true);

  const [relMode, setRelMode] = useState<'upload' | 'url'>('upload');
  const [relChannel, setRelChannel] = useState<'stable' | 'beta'>('stable');
  const [relVersion, setRelVersion] = useState('1.0.0');
  const [relFile, setRelFile] = useState<File | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [confirmDeleteRelId, setConfirmDeleteRelId] = useState<string | null>(null);
  const [relUrl, setRelUrl] = useState('');
  const [relSha256, setRelSha256] = useState('');
  const [relSizeMb, setRelSizeMb] = useState('0');

  // AI Workspace estimator
  const [profileLocale, setProfileLocale] = useProfileLocale();
  const profileUi = useMemo(() => getProfileUi(profileLocale), [profileLocale]);
  const [projectTitle, setProjectTitle] = useState('');
  const [routeProfile, setRouteProfile] = useState(draftProfileId || overview.defaultProfile);
  const [clipCount, setClipCount] = useState(18);
  const [cameraCount, setCameraCount] = useState(2);
  const [hasTranscript, setHasTranscript] = useState(true);

  useEffect(() => {
    if (draftProfileId && overview.profiles.some((p) => p.id === draftProfileId)) {
      setRouteProfile(draftProfileId);
    }
  }, [draftProfileId, overview.profiles]);

  useEffect(() => {
    if (typeof draftAddonPacks === 'number') {
      setCheckoutAddons(Math.max(0, Math.min(3, draftAddonPacks)));
    }
  }, [draftAddonPacks]);

  const isStaff = account?.role === 'staff' || account?.role === 'owner';
  const isOwner = account?.role === 'owner';

  const visibleTabs = useMemo(() => {
    const base: Array<{ id: AccountRoute; label: string }> = [
      { id: 'cabinet', label: 'Kabinet' },
      { id: 'licenses', label: 'Litsenziyalar' },
      { id: 'devices', label: 'Qurilmalar' },
      { id: 'workspace', label: 'AI ish maydoni' },
    ];
    if (isStaff || page === 'admin-staff') {
      base.push({ id: 'admin-staff', label: 'Xodim paneli' });
    }
    if (isOwner || page === 'admin-owner') {
      base.push({ id: 'admin-owner', label: 'Egasi paneli' });
    }
    return base;
  }, [isOwner, isStaff, page]);

  const loadAccountData = useCallback(async () => {
    if (!signedIn) {
      setTrial(null);
      setSubscription(null);
      setDevices([]);
      setOrders([]);
      setEstimates([]);
      setAdminData(null);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const me = await apiJson<{
        account: StudioAccount;
        telegramLink?: TelegramLinkStatus | null;
        trial: TrialRecord | null;
        subscription: SubscriptionRecord | null;
        devices: DeviceRecord[];
        orders?: PaymentOrderRecord[];
        estimates?: WorkspaceEstimateRecord[];
      }>('/api/studio/me');
      onAccountLoaded(me.account);
      setTelegramLink(me.telegramLink ?? null);
      if (me.telegramLink?.linked) {
        setTgLinkCode(null);
      }
      setTrial(me.trial);
      setSubscription(me.subscription);
      setDevices(me.devices);
      setOrders(Array.isArray(me.orders) ? me.orders : []);
      setEstimates(Array.isArray(me.estimates) ? me.estimates : []);
      setSelectedCaps(me.subscription?.selectedFeatures ?? []);
      setSubTargetEmail((prev) => prev || me.account.email);

      if (
        (page === 'admin-owner' || page === 'admin-staff') &&
        (me.account.role === 'owner' || me.account.role === 'staff')
      ) {
        setAdminError('');
        const adminRes = await apiJson<AdminOverviewData>('/api/studio/admin/overview');
        setAdminData(adminRes);
        if (page === 'admin-owner' && me.account.role === 'owner') {
          try {
            const diagRes = await apiJson<TelegramBotDiagnostics>(
              '/api/studio/admin/telegram/status',
            );
            setTgDiag(diagRes);
          } catch {
            setTgDiag(null);
          }
        }
      } else {
        setAdminData(null);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Ma’lumotlarni yuklab bo‘lmadi.';
      if (page === 'admin-owner' || page === 'admin-staff') {
        setAdminError(msg);
      } else {
        setError(msg);
      }
    } finally {
      setLoading(false);
    }
  }, [onAccountLoaded, page, signedIn]);

  useEffect(() => {
    if (authReady && signedIn && page !== 'auth') {
      void loadAccountData();
    }
  }, [authReady, loadAccountData, page, signedIn]);

  useEffect(() => {
    if (page !== 'admin-owner' || typeof window === 'undefined') return;
    const [, queryStr = ''] = window.location.hash.split('?');
    if (!queryStr) return;
    const params = new URLSearchParams(queryStr);
    const requestedTab = params.get('tab');
    const validTabs: AdminTab[] = ['subs', 'devices', 'users', 'releases', 'telegram', 'audit'];
    if (requestedTab && validTabs.includes(requestedTab as AdminTab)) {
      setAdminTab(requestedTab as AdminTab);
    }
    const requestedDownload = params.get('download');
    if (
      (requestedDownload === 'full' || requestedDownload === 'desktop') &&
      isOwner &&
      adminData &&
      autoDownloadFiredRef.current !== window.location.hash
    ) {
      autoDownloadFiredRef.current = window.location.hash;
      void handleOwnerDownloadSourceBundle(requestedDownload);
    }
  }, [adminData, isOwner, page]);

  const estimatedCredits = clipCount < 15 ? 2 : 6;
  const routeDecision = useMemo(() => {
    const profileObj = overview.profiles.find((p) => p.id === routeProfile);
    const available = subscription?.aiCreditsRemaining ?? null;
    const useHybrid = available === null || available >= estimatedCredits;
    return {
      profileName: getLocalizedProfileName(
        routeProfile,
        profileObj?.name || routeProfile,
        profileLocale,
      ),
      tierLabel: useHybrid ? 'Gibrid AI (Cloud + mahalliy)' : 'Faqat mahalliy montaj yadrosi',
      cost: useHybrid ? estimatedCredits : 0,
      syncEnabled: cameraCount > 1,
      transcriptNote: hasTranscript
        ? 'Nutq pauzalari va subtitr qatlami hisobga olinadi'
        : 'Faqat vizual sahna va musiqa ritmi tahlil qilinadi',
    };
  }, [
    cameraCount,
    estimatedCredits,
    hasTranscript,
    overview.profiles,
    profileLocale,
    routeProfile,
    subscription,
  ]);

  async function handleGoogleSignIn() {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await signInWithGoogle();
      const me = await apiJson<{ account: StudioAccount }>('/api/studio/me');
      onAccountLoaded(me.account);
      if (page === 'auth') {
        if (pendingPostAuthRoute) {
          const target = pendingPostAuthRoute;
          onConsumePostAuthRoute?.();
          onNavigate(target);
        } else {
          onNavigate(me.account.role === 'owner' ? 'admin-owner' : 'cabinet');
        }
      } else {
        await loadAccountData();
      }
    } catch (err) {
      const code = (err as { code?: string })?.code;
      if (code === 'auth/popup-closed-by-user') {
        setError('Kirish oynasi yopildi. Qayta urinib ko‘ring.');
      } else if (code === 'auth/popup-blocked') {
        setError('Brauzer kirish oynasini blokladi. Pop-up oynalarga ruxsat bering.');
      } else {
        setError(err instanceof Error ? err.message : 'Google orqali kirib bo‘lmadi.');
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleLogout() {
    setBusy(true);
    try {
      await logOut();
      onAccountLoaded(null);
      setTrial(null);
      setTelegramLink(null);
      setTgLinkCode(null);
      setTgDiag(null);
      setSubscription(null);
      setDevices([]);
      setOrders([]);
      setEstimates([]);
      setAdminData(null);
      setIssuedKey(null);
      setPendingCheckoutLink(null);
      setConfirmRotateOwnKey(false);
      setConfirmRotateTelegram(false);
      onNavigate('auth');
    } finally {
      setBusy(false);
    }
  }

  async function handleClaimTrial() {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson('/api/studio/trial/claim', {
        method: 'POST',
        body: JSON.stringify({ deviceId }),
      });
      setNotice('3 kunlik bepul sinov muvaffaqiyatli faollashtirildi.');
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sinovni faollashtirib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleActivateKey(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson('/api/studio/licenses/activate', {
        method: 'POST',
        body: JSON.stringify({ activationKey, deviceId, deviceName }),
      });
      setActivationKey('');
      setNotice('Litsenziya kaliti qurilmaga muvaffaqiyatli bog‘landi.');
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Aktivatsiya bajarilmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveCapabilities() {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson('/api/studio/entitlements/selection', {
        method: 'PUT',
        body: JSON.stringify({ features: selectedCaps }),
      });
      setNotice('Tanlangan funksiyalar saqlandi.');
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Tanlovni saqlab bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleDeactivateDevice(id: string) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson(`/api/studio/devices/${encodeURIComponent(id)}/deactivate`, {
        method: 'POST',
      });
      setNotice('Qurilma hisobdan uzildi.');
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Qurilmani uzib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  const checkoutSlots = Math.min(
    overview.billing.maxSlots,
    overview.billing.baseSlots + checkoutAddons * overview.billing.addonIncrement,
  );
  const checkoutPriceUsd =
    checkoutPlan === 'yearly'
      ? overview.billing.yearlyPriceUsd + checkoutAddons * overview.billing.addonPackPriceUsd
      : (overview.billing.monthlyPriceUsd ?? 5) +
        checkoutAddons * (overview.billing.monthlyAddonPackPriceUsd ?? 2);
  const checkoutPriceUzs = Math.round(checkoutPriceUsd * (overview.billing.usdToUzsRate ?? 12200));

  const hasActiveUnexpiredSub = Boolean(
    subscription && subscription.status === 'active' && subscription.expiresAt > Date.now() / 1000,
  );

  const normalizedDraftCaps = useMemo(() => {
    if (!subscription || !draftPickedCaps || draftPickedCaps.length === 0) return [];
    return draftPickedCaps.slice(0, subscription.maxSlots);
  }, [draftPickedCaps, subscription]);

  const draftDiffersFromSaved = useMemo(() => {
    if (!hasActiveUnexpiredSub || normalizedDraftCaps.length === 0) return false;
    if (normalizedDraftCaps.length !== selectedCaps.length) return true;
    const savedSet = new Set(selectedCaps);
    return normalizedDraftCaps.some((id) => !savedSet.has(id));
  }, [hasActiveUnexpiredSub, normalizedDraftCaps, selectedCaps]);

  async function handleStartCheckout(provider: 'click' | 'payme' | 'stripe') {
    setBusy(true);
    setError('');
    setNotice('');
    setPendingCheckoutLink(null);
    try {
      const featuresToCarry = (
        draftPickedCaps && draftPickedCaps.length > 0 ? draftPickedCaps : selectedCaps
      ).slice(0, checkoutSlots);
      const res = await apiJson<{
        orderId: string;
        checkoutUrl: string;
        provider: string;
      }>('/api/studio/billing/checkout', {
        method: 'POST',
        body: JSON.stringify({
          provider,
          plan: checkoutPlan,
          addonPacks: checkoutAddons,
          selectedFeatures: featuresToCarry,
        }),
      });
      const safeUrl = getSafeCheckoutUrl(res.checkoutUrl);
      if (!safeUrl) {
        throw new Error('To‘lov sahifasi manzili tasdiqlanmadi.');
      }
      setPendingCheckoutLink({ provider: res.provider, url: safeUrl, orderId: res.orderId });
      setNotice('To‘lov buyurtmasi yaratildi. Davom etish uchun to‘lov sahifasiga o‘ting.');
      await loadAccountData();
      if (window.self === window.top) {
        window.location.assign(safeUrl);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'To‘lovni boshlab bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleRotateOwnKey(sendToTelegram = false) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const res = await apiJson<{
        subscriptionId: string;
        activationKey: string;
        telegramDelivered?: boolean;
        telegramError?: string;
      }>('/api/studio/licenses/rotate-own-key', {
        method: 'POST',
        body: JSON.stringify({ sendToTelegram }),
      });
      setIssuedKey(res.activationKey);
      setConfirmRotateOwnKey(false);
      setConfirmRotateTelegram(false);
      if (sendToTelegram) {
        if (res.telegramDelivered) {
          setNotice(
            'Yangi desktop aktivatsiya kaliti yaratildi va Telegram botingizga yuborildi!',
          );
        } else {
          setNotice(
            `Yangi kalit yaratildi (yuqoridan nusxalang). Telegramga yuborilmadi: ${res.telegramError || 'ulanmagan'}.`,
          );
        }
      } else {
        setNotice(
          'Yangi desktop aktivatsiya kaliti yaratildi. Uni nusxalab Studio AI ilovasiga kiriting.',
        );
      }
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Aktivatsiya kalitini yaratib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleGenerateTelegramLink() {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const res = await apiJson<{
        token: string;
        deepLink: string | null;
        botUsername: string | null;
      }>('/api/studio/telegram/link-token', { method: 'POST' });
      setTgLinkCode({
        token: res.token,
        deepLink: res.deepLink,
        botUsername: res.botUsername,
      });
      setNotice(
        '15 daqiqalik ulash kodi yaratildi. Telegram botda /start buyrug‘i bilan yuboring.',
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Telegram ulash kodini yaratib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleUnlinkTelegram() {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson('/api/studio/telegram/unlink', { method: 'POST' });
      setTelegramLink(null);
      setTgLinkCode(null);
      setNotice('Telegram hisobi Studio AI kabinetidan uzildi.');
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Telegramni uzib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function copyTelegramStartCommand() {
    if (!tgLinkCode) return;
    try {
      await navigator.clipboard.writeText(`/start ${tgLinkCode.token}`);
      setCopiedTgCode(true);
      window.setTimeout(() => setCopiedTgCode(false), 1800);
    } catch {
      setCopiedTgCode(false);
    }
  }

  async function handleSaveEstimate(reserveCredits: boolean) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson('/api/studio/workspace/estimates', {
        method: 'POST',
        body: JSON.stringify({
          projectTitle: projectTitle.trim(),
          profileId: routeProfile,
          clipCount,
          cameraCount,
          hasTranscript,
          reserveCredits,
        }),
      });
      setProjectTitle('');
      setNotice(
        reserveCredits
          ? `Loyiha rejasi saqlandi va ${estimatedCredits} AI kredit band qilindi.`
          : 'Loyiha rejasi va hisob-kitob saqlandi.',
      );
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rejani saqlab bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleAdminCreateSub(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    setIssuedKey(null);
    try {
      const res = await apiJson<{
        subscriptionId: string;
        activationKey: string;
        telegramDelivered?: boolean;
        telegramUsername?: string;
        telegramError?: string;
      }>('/api/studio/admin/subscriptions', {
        method: 'POST',
        body: JSON.stringify({
          targetEmail: subTargetEmail,
          plan: subPlan,
          days: subDays,
          maxDevices: subDevices,
          addonPacks: subAddonPacks,
          aiCredits: subCredits,
          paymentReference: subPayRef,
          sendToTelegram: subSendTelegram,
        }),
      });
      setIssuedKey(res.activationKey);
      setSubPayRef('');
      if (res.telegramDelivered) {
        setNotice(
          `Yangi obuna yaratildi va aktivatsiya kaliti Telegram orqali (${res.telegramUsername ? `@${res.telegramUsername}` : 'ulangan chatga'}) yuborildi.`,
        );
      } else if (subSendTelegram && res.telegramError) {
        setNotice(
          `Obuna yaratildi va kalit tayyor (Telegramga yuborilmadi: ${res.telegramError}).`,
        );
      } else {
        setNotice('Yangi obuna yaratildi. Quyidagi aktivatsiya kalitini nusxalab oling.');
      }
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Obuna yaratib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleAdminRotateKey(subscriptionId: string) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const res = await apiJson<{ activationKey: string }>(
        `/api/studio/admin/subscriptions/${encodeURIComponent(subscriptionId)}/rotate-key`,
        { method: 'POST' },
      );
      setIssuedKey(res.activationKey);
      setNotice('Aktivatsiya kaliti yangilandi.');
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Kalitni yangilab bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleAdminSendTelegramKey(subscriptionId: string) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const res = await apiJson<{
        activationKey: string;
        telegramUsername?: string;
      }>(
        `/api/studio/admin/subscriptions/${encodeURIComponent(subscriptionId)}/send-telegram-key`,
        { method: 'POST' },
      );
      setIssuedKey(res.activationKey);
      setNotice(
        `Yangi aktivatsiya kaliti yaratildi va Telegramga (${res.telegramUsername ? `@${res.telegramUsername}` : 'ulangan chatga'}) yuborildi.`,
      );
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Kalitni Telegramga yuborib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleOwnerTelegramAction(
    action: 'status' | 'webhook' | 'polling' | 'sync-commands',
  ) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      if (action === 'status') {
        const diag = await apiJson<TelegramBotDiagnostics>('/api/studio/admin/telegram/status');
        setTgDiag(diag);
        setNotice('Telegram bot holati yangilandi.');
      } else if (action === 'webhook') {
        const res = await apiJson<{ webhookUrl: string }>(
          '/api/studio/admin/telegram/webhook',
          { method: 'POST' },
        );
        setNotice(`Telegram webhook ulandi: ${res.webhookUrl}`);
        const diag = await apiJson<TelegramBotDiagnostics>('/api/studio/admin/telegram/status');
        setTgDiag(diag);
      } else if (action === 'polling') {
        await apiJson('/api/studio/admin/telegram/polling', { method: 'POST' });
        setNotice('Telegram bot Polling (avtonom tinglash) rejimiga o‘tkazildi.');
        const diag = await apiJson<TelegramBotDiagnostics>('/api/studio/admin/telegram/status');
        setTgDiag(diag);
      } else {
        await apiJson('/api/studio/admin/telegram/sync-commands', { method: 'POST' });
        setNotice('Telegram bot buyruqlari (/start, /status, /key...) yangilandi.');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Telegram bot amalini bajarib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleAdminRevokeSub(subscriptionId: string) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson(
        `/api/studio/admin/subscriptions/${encodeURIComponent(subscriptionId)}/revoke`,
        { method: 'POST' },
      );
      setConfirmRevokeSubId(null);
      setNotice('Obuna bekor qilindi.');
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Obunani bekor qilib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleOwnerSetRole(targetUserId: number, role: 'customer' | 'staff') {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson('/api/studio/admin/staff/role', {
        method: 'POST',
        body: JSON.stringify({ targetUserId, role }),
      });
      setConfirmRoleUserId(null);
      setNotice('Foydalanuvchi roli yangilandi.');
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rolni o‘zgartirib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleAdminUpdateSub(
    subscriptionId: string,
    patch: { addDays?: number; addCredits?: number; reactivate?: boolean },
    successText: string,
  ) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson(`/api/studio/admin/subscriptions/${encodeURIComponent(subscriptionId)}`, {
        method: 'PATCH',
        body: JSON.stringify(patch),
      });
      setNotice(successText);
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Obunani yangilab bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleAdminDeactivateDevice(deviceRowId: number) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson(`/api/studio/admin/devices/${deviceRowId}/deactivate`, {
        method: 'POST',
      });
      setConfirmDeactivateDevId(null);
      setNotice('Qurilma masofadan uzildi.');
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Qurilmani uzib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleOwnerUploadExe(e: FormEvent) {
    e.preventDefault();
    if (!relFile) {
      setError('Avval Windows uchun tayyor .exe o‘rnatuvchi faylini tanlang.');
      return;
    }
    if (!relFile.name.toLowerCase().endsWith('.exe')) {
      setError('Faqat .exe kengaytmali Windows o‘rnatuvchi fayli yuklanadi.');
      return;
    }
    setBusy(true);
    setUploadProgress(0);
    setError('');
    setNotice('');
    try {
      const saved = await uploadReleaseExeWithProgress({
        channel: relChannel,
        version: relVersion,
        file: relFile,
        onProgress: setUploadProgress,
      });
      setRelFile(null);
      setNotice(
        `${saved.fileName} (${(saved.sizeBytes / 1048576).toFixed(1)} MB) muvaffaqiyatli yuklandi va Yuklab olish sahifasiga chiqarildi.`,
      );
      onReleasePublished();
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : '.exe faylni yuklab bo‘lmadi.');
    } finally {
      setBusy(false);
      setUploadProgress(null);
    }
  }

  async function handleOwnerPublishRelease(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const mb = Math.max(0, Number(relSizeMb) || 0);
      await apiJson('/api/studio/admin/releases', {
        method: 'POST',
        body: JSON.stringify({
          channel: relChannel,
          version: relVersion,
          downloadUrl: relUrl,
          sha256: relSha256,
          sizeBytes: Math.round(mb * 1048576),
        }),
      });
      setRelUrl('');
      setRelSha256('');
      setNotice(`v${relVersion.trim()} relizi yuklab olish sahifasiga chiqarildi.`);
      onReleasePublished();
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Relizni e’lon qilib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleOwnerDownloadSourceBundle(scope: 'full' | 'desktop' = 'full') {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const resp = await authFetch(`/api/studio/admin/owner/source-bundle?scope=${scope}`);
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        throw new Error(errData.detail || 'Loyiha arxivini yuklab bo‘lmadi.');
      }
      const filename =
        scope === 'desktop' ? 'studio-AI-windows-builder.zip' : 'StudioAI-Full-Project-1.0.0.zip';
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(
        scope === 'desktop'
          ? 'studio-AI-windows-builder.zip yuklab olindi. Arxivni ochib installer\\BUILD_EXE.bat ni ishga tushiring.'
          : 'StudioAI-Full-Project-1.0.0.zip (butun veb + server + Telegram bot + desktop loyiha) yuklab olindi.',
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Loyiha arxivini yuklab bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function handleOwnerDeleteRelease(releaseId: string) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiJson(`/api/studio/admin/releases/${encodeURIComponent(releaseId)}`, {
        method: 'DELETE',
      });
      setConfirmDeleteRelId(null);
      setNotice('Reliz va uning fayli o‘chirildi.');
      onReleasePublished();
      await loadAccountData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Relizni o‘chirib bo‘lmadi.');
    } finally {
      setBusy(false);
    }
  }

  async function copyIssuedKey() {
    if (!issuedKey) return;
    try {
      await navigator.clipboard.writeText(issuedKey);
      setCopiedKey(true);
      window.setTimeout(() => setCopiedKey(false), 1800);
    } catch {
      setCopiedKey(false);
    }
  }

  if (!authReady) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center text-sm text-zinc-400">
        <Loader2 className="mr-2.5 h-4 w-4 animate-spin text-amber-500" />
        Tekshirilmoqda...
      </div>
    );
  }

  if (page === 'auth') {
    return (
      <div className="mx-auto max-w-md px-6 py-20">
        <h1 className="text-3xl font-semibold tracking-tight text-zinc-50 text-balance">
          Studio AI hisobiga kirish
        </h1>
        <p className="mt-3 text-sm leading-relaxed text-zinc-400">
          3 kunlik sinov, 3–12 slotli litsenziya boshqaruvi, qurilmalar va admin panellariga kirish
          uchun Google hisobingiz bilan davom eting.
        </p>

        {error && (
          <p role="alert" className="mt-6 text-xs leading-relaxed text-red-400">
            {error}
          </p>
        )}

        <div className="mt-8 space-y-3">
          {signedIn && account ? (
            <button
              type="button"
              onClick={() => {
                if (pendingPostAuthRoute) {
                  const target = pendingPostAuthRoute;
                  onConsumePostAuthRoute?.();
                  onNavigate(target);
                } else {
                  onNavigate(account.role === 'owner' ? 'admin-owner' : 'cabinet');
                }
              }}
              className="w-full rounded-lg bg-[#f5efe6] px-5 py-3 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white"
            >
              {account.role === 'owner' ? 'Egasi paneliga o‘tish' : 'Kabinetga o‘tish'}
            </button>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleGoogleSignIn()}
              className="inline-flex w-full items-center justify-center gap-2.5 rounded-lg bg-[#f5efe6] px-5 py-3 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white disabled:opacity-60"
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" />}
              Google orqali kirish
            </button>
          )}
        </div>

        <p className="mt-6 border-t border-white/10 pt-5 text-xs leading-relaxed text-zinc-500">
          Loyiha egasi hisobi bilan kirilganda Egasi admin paneli avtomatik ochiladi.
        </p>
      </div>
    );
  }

  const activeTabLabel = visibleTabs.find((t) => t.id === page)?.label ?? 'Kabinet';

  return (
    <div className="mx-auto max-w-6xl px-6 py-12">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-white/10 pb-6">
        <div>
          <p className="text-xs text-zinc-400">
            {account
              ? `${account.fullName} · ${account.email} · ${ROLE_LABELS[account.role] || account.role}`
              : 'Studio AI boshqaruv bo‘limi'}
          </p>
          <h1 className="mt-1.5 text-3xl font-semibold tracking-tight text-white">
            {activeTabLabel}
          </h1>
        </div>
        <div className="flex items-center gap-3">
          {signedIn && (
            <>
              <button
                type="button"
                disabled={loading}
                onClick={() => void loadAccountData()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 px-3.5 py-2 text-xs font-medium text-zinc-300 hover:border-white/30 hover:text-white whitespace-nowrap"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
                Yangilash
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleLogout()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 px-3.5 py-2 text-xs font-medium text-zinc-200 hover:border-white/35 whitespace-nowrap"
              >
                <LogOut className="h-3.5 w-3.5" />
                Chiqish
              </button>
            </>
          )}
        </div>
      </div>

      <nav
        aria-label="Kabinet bo‘limlari"
        className="flex gap-6 overflow-x-auto border-b border-white/10"
      >
        {visibleTabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => {
              setError('');
              setNotice('');
              onNavigate(tab.id);
            }}
            className={`border-b-2 py-3 text-sm font-medium transition-colors whitespace-nowrap shrink-0 ${
              page === tab.id
                ? 'border-[#f5efe6] text-white'
                : 'border-transparent text-zinc-400 hover:text-zinc-200'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      {error && (
        <p role="alert" className="mt-6 text-sm text-red-400">
          {error}
        </p>
      )}
      {notice && <p className="mt-6 text-sm text-emerald-400">{notice}</p>}

      {issuedKey && (
        <div className="mt-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[#f5efe6]/30 bg-[#121419] px-5 py-4">
          <div>
            <p className="text-xs text-[#f5efe6]">Aktivatsiya kaliti (faqat bir marta ko‘rsatiladi)</p>
            <p className="mt-1 font-mono text-sm font-semibold text-white">{issuedKey}</p>
          </div>
          <button
            type="button"
            onClick={() => void copyIssuedKey()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#f5efe6] px-3.5 py-2 text-xs font-semibold text-[#0b0c0e] hover:bg-white"
          >
            {copiedKey ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
            {copiedKey ? 'Nusxalandi' : 'Nusxalash'}
          </button>
        </div>
      )}

      {page === 'workspace' ? (
        <div className="mt-10 space-y-12">
          <div className="grid gap-10 lg:grid-cols-12">
            <div className="space-y-6 lg:col-span-6">
              <div>
                <h2 className="text-xl font-semibold text-white">AI model yo‘naltirgichi</h2>
                <p className="mt-1 text-sm text-zinc-400">
                  Loyiha hajmiga qarab Studio AI vazifani mahalliy yadroda yoki gibrid AI orqali
                  bajarishini hisoblang va kabinetingizga saqlang.
                </p>
              </div>
              <div>
                <label htmlFor="ws-title" className="block text-xs text-zinc-400">
                  Loyiha nomi (ixtiyoriy)
                </label>
                <input
                  id="ws-title"
                  type="text"
                  maxLength={120}
                  value={projectTitle}
                  onChange={(e) => setProjectTitle(e.target.value)}
                  placeholder="Masalan: Jasur va Madina to‘y filmi"
                  className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#121419] px-3.5 py-2.5 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-[#f5efe6] focus:outline-none"
                />
              </div>
              <div>
                <div className="flex items-center justify-between gap-3">
                  <label htmlFor="ws-profile" className="block text-xs text-zinc-400">
                    {profileUi.workspaceProfileLabel}
                  </label>
                  <ProfileLocaleSwitch
                    locale={profileLocale}
                    onChange={setProfileLocale}
                    variant="dark"
                  />
                </div>
                <select
                  id="ws-profile"
                  value={routeProfile}
                  onChange={(e) => setRouteProfile(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#121419] px-3.5 py-2.5 text-sm text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                >
                  {overview.profiles.map((p) => (
                    <option key={p.id} value={p.id}>
                      {getLocalizedProfileName(p.id, p.name, profileLocale)} ({p.aspectRatio} ·{' '}
                      {p.fps} {profileUi.fpsUnit})
                    </option>
                  ))}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label htmlFor="ws-clips" className="block text-xs text-zinc-400">
                    Kliplar soni
                  </label>
                  <input
                    id="ws-clips"
                    type="number"
                    min={1}
                    max={2000}
                    value={clipCount}
                    onChange={(e) => setClipCount(Math.max(1, Number(e.target.value) || 1))}
                    className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#121419] px-3.5 py-2.5 font-mono text-sm tabular-nums text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                  />
                </div>
                <div>
                  <label htmlFor="ws-cams" className="block text-xs text-zinc-400">
                    Kameralar soni
                  </label>
                  <input
                    id="ws-cams"
                    type="number"
                    min={1}
                    max={16}
                    value={cameraCount}
                    onChange={(e) => setCameraCount(Math.max(1, Number(e.target.value) || 1))}
                    className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#121419] px-3.5 py-2.5 font-mono text-sm tabular-nums text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                  />
                </div>
              </div>
              <label className="flex cursor-pointer items-center gap-3 text-sm text-zinc-300">
                <input
                  type="checkbox"
                  checked={hasTranscript}
                  onChange={(e) => setHasTranscript(e.target.checked)}
                  className="h-4 w-4 accent-[#f5efe6]"
                />
                Video ichida nutq va subtitr tahlili (UZ / RU / EN) kerak
              </label>
            </div>
            <div className="rounded-xl border border-white/10 bg-[#121419] p-6 lg:col-span-6">
              <p className="text-xs font-medium text-[#f5efe6]">Hisoblangan reja</p>
              <h3 className="mt-2 text-2xl font-semibold text-white">
                {routeDecision.tierLabel}
              </h3>
              <dl className="mt-6 divide-y divide-white/10 border-y border-white/10 text-sm">
                <div className="flex justify-between py-3">
                  <dt className="text-zinc-400">{profileUi.workspaceSelectedProfile}</dt>
                  <dd className="text-zinc-100">{routeDecision.profileName}</dd>
                </div>
                <div className="flex justify-between py-3">
                  <dt className="text-zinc-400">Taxminiy AI kredit sarfi</dt>
                  <dd className="font-mono tabular-nums text-zinc-100">
                    {routeDecision.cost} kredit
                  </dd>
                </div>
                {subscription && (
                  <div className="flex justify-between py-3">
                    <dt className="text-zinc-400">Hisobingizdagi qoldiq</dt>
                    <dd className="font-mono tabular-nums text-[#f5efe6]">
                      {subscription.aiCreditsRemaining} kredit
                    </dd>
                  </div>
                )}
                <div className="flex justify-between py-3">
                  <dt className="text-zinc-400">Ko‘p kamerali sinxronlash</dt>
                  <dd className="text-zinc-100">
                    {routeDecision.syncEnabled ? `${cameraCount} ta kamera` : 'Bir kamerali'}
                  </dd>
                </div>
                <div className="flex justify-between gap-4 py-3">
                  <dt className="text-zinc-400">Audio va nutq</dt>
                  <dd className="text-right text-zinc-300">{routeDecision.transcriptNote}</dd>
                </div>
              </dl>

              {signedIn ? (
                <div className="mt-6 flex flex-wrap gap-3">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSaveEstimate(false)}
                    className="rounded-lg border border-white/15 px-4 py-2.5 text-sm font-medium text-zinc-100 transition-colors hover:border-white/35 disabled:opacity-50"
                  >
                    Rejani saqlash
                  </button>
                  <button
                    type="button"
                    disabled={
                      busy ||
                      !hasActiveUnexpiredSub ||
                      (subscription?.aiCreditsRemaining ?? 0) < estimatedCredits
                    }
                    onClick={() => void handleSaveEstimate(true)}
                    className="rounded-lg bg-[#f5efe6] px-4 py-2.5 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white disabled:opacity-50"
                  >
                    Saqlash va kredit band qilish ({estimatedCredits})
                  </button>
                </div>
              ) : (
                <p className="mt-5 text-xs text-zinc-500">
                  Hisob-kitoblarni saqlash va AI kredit band qilish uchun{' '}
                  <button
                    type="button"
                    onClick={() => onNavigate('auth')}
                    className="text-[#f5efe6] underline-offset-4 hover:underline"
                  >
                    hisobingizga kiring
                  </button>
                  .
                </p>
              )}
            </div>
          </div>

          {signedIn && estimates.length > 0 && (
            <section>
              <h3 className="text-lg font-semibold text-white">Saqlangan hisob-kitoblar</h3>
              <div className="mt-4 overflow-x-auto border-y border-white/10">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-white/10 text-zinc-400">
                      <th className="py-3 pr-4 font-medium">Loyiha</th>
                      <th className="py-3 pr-4 font-medium">{profileUi.workspaceColProfile}</th>
                      <th className="py-3 pr-4 font-medium">Klip / Kamera</th>
                      <th className="py-3 pr-4 font-medium">Kredit</th>
                      <th className="py-3 pr-4 font-medium">Holat</th>
                      <th className="py-3 text-right font-medium">Sana</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/10">
                    {estimates.map((est) => {
                      const rawProfName =
                        overview.profiles.find((p) => p.id === est.profileId)?.name ||
                        est.profileId;
                      const profName = getLocalizedProfileName(
                        est.profileId,
                        rawProfName,
                        profileLocale,
                      );
                      return (
                        <tr key={est.id} className="hover:bg-white/[0.02]">
                          <td className="py-3 pr-4 text-zinc-100">
                            {est.projectTitle || 'Nomsiz loyiha'}
                          </td>
                          <td className="py-3 pr-4 text-zinc-300">{profName}</td>
                          <td className="py-3 pr-4 font-mono tabular-nums text-zinc-300">
                            {est.clipCount} / {est.cameraCount}
                          </td>
                          <td className="py-3 pr-4 font-mono tabular-nums text-zinc-200">
                            {est.estimatedCredits}
                          </td>
                          <td className="py-3 pr-4 text-zinc-300">
                            {est.creditsReserved ? (
                              <span className="text-[#f5efe6]">Kredit band qilingan</span>
                            ) : (
                              'Qoralama'
                            )}
                          </td>
                          <td className="py-3 text-right font-mono tabular-nums text-zinc-400">
                            {formatIsoDate(est.createdAt)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </div>
      ) : !signedIn ? (
        <div className="mt-12 max-w-lg rounded-xl border border-white/10 bg-[#121419] p-6 space-y-4">
          <h2 className="text-lg font-medium text-white">Davom etish uchun hisobingizga kiring</h2>
          <p className="text-sm leading-relaxed text-zinc-400">
            Kabinet, litsenziyalar, ulangan qurilmalar hamda Egasi/Xodim admin panellari Google
            orqali tasdiqlangan hisoblar uchun ochiq.
          </p>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleGoogleSignIn()}
            className="inline-flex items-center gap-2 rounded-lg bg-[#f5efe6] px-5 py-2.5 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white disabled:opacity-60"
          >
            {busy && <Loader2 className="h-4 w-4 animate-spin" />}
            Google orqali kirish
          </button>
        </div>
      ) : loading && !account ? (
        <div className="flex py-16 items-center text-sm text-zinc-400">
          <Loader2 className="mr-2.5 h-4 w-4 animate-spin text-[#f5efe6]" />
          Ma’lumotlar yuklanmoqda...
        </div>
      ) : page === 'cabinet' ? (
        <div className="mt-10 space-y-10">
          <dl className="grid gap-8 border-b border-white/10 pb-10 sm:grid-cols-3">
            <div>
              <dt className="text-xs text-zinc-400">Obuna holati</dt>
              <dd className="mt-2 text-2xl font-semibold text-white">
                {subscription
                  ? `${PLAN_LABELS[subscription.plan] || subscription.plan} · ${STATUS_LABELS[subscription.status] || subscription.status}`
                  : trial
                    ? '3 kunlik sinov faol'
                    : 'Faol obuna yo‘q'}
              </dd>
              <p className="mt-1 font-mono text-xs tabular-nums text-zinc-500">
                {subscription
                  ? `Tugash sanasi: ${formatDateFromUnix(subscription.expiresAt)}`
                  : trial
                    ? `Tugash sanasi: ${formatDateFromUnix(trial.expiresAt)}`
                    : 'Litsenziyalar bo‘limidan sinov oling'}
              </p>
            </div>
            <div>
              <dt className="text-xs text-zinc-400">Funksiya slotlari / qurilmalar</dt>
              <dd className="mt-2 font-mono text-2xl font-semibold tabular-nums text-white">
                {subscription?.maxSlots ?? 3} slot · {subscription?.maxDevices ?? 1} qurilma
              </dd>
              <p className="mt-1 font-mono text-xs tabular-nums text-zinc-500">
                Tanlangan: {subscription?.selectedFeatures.length ?? 0} · Ulangan:{' '}
                {devices.filter((d) => d.status === 'active').length}
              </p>
            </div>
            <div>
              <dt className="text-xs text-zinc-400">Qolgan AI kreditlar (carry-over)</dt>
              <dd className="mt-2 font-mono text-2xl font-semibold tabular-nums text-[#f5efe6]">
                {(subscription?.aiCreditsRemaining ?? (trial ? 10 : 0)).toLocaleString('uz-UZ')}
              </dd>
              <p className="mt-1 text-xs text-zinc-500">
                Yangilanganda qolgan kreditlar saqlanib qoladi
              </p>
            </div>
          </dl>

          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={() => onNavigate('licenses')}
              className="rounded-lg bg-[#f5efe6] px-5 py-2.5 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white"
            >
              Litsenziya markazi
            </button>
            <button
              type="button"
              onClick={() => onNavigate('devices')}
              className="rounded-lg border border-white/15 px-5 py-2.5 text-sm font-medium text-zinc-200 transition-colors hover:border-white/35 hover:text-white"
            >
              Qurilmalar boshqaruvi
            </button>
            {overview.telegram?.botUrl && (
              <a
                href={overview.telegram.botUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 rounded-lg border border-white/15 px-5 py-2.5 text-sm font-medium text-zinc-200 transition-colors hover:border-[#f5efe6] hover:text-white"
              >
                <Send className="h-4 w-4" />
                Telegram bot (@{overview.telegram.botUsername})
              </a>
            )}
            {isOwner && (
              <button
                type="button"
                onClick={() => onNavigate('admin-owner')}
                className="rounded-lg border border-white/15 px-5 py-2.5 text-sm font-medium text-zinc-200 transition-colors hover:border-white/35 hover:text-white"
              >
                Egasi admin paneli
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-white/10 bg-[#121419] p-5">
            <div className="space-y-1">
              <h2 className="text-sm font-semibold text-white">
                Telegram bot bilan bog‘lanish
              </h2>
              <p className="text-xs text-zinc-400">
                {telegramLink?.linked
                  ? `Ulangan hisob: ${telegramLink.telegramUsername ? `@${telegramLink.telegramUsername}` : telegramLink.telegramFirstName || 'Telegram foydalanuvchi'}`
                  : 'Aktivatsiya kalitlarini bevosita Telegramga olish uchun hisobingizni ulang.'}
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('licenses')}
              className="rounded-lg border border-white/15 px-4 py-2 text-xs font-medium text-zinc-200 transition-colors hover:border-[#f5efe6] hover:text-white"
            >
              {telegramLink?.linked ? 'Telegram sozlamalari' : 'Telegramni ulash →'}
            </button>
          </div>
        </div>
      ) : page === 'licenses' ? (
        <div className="mt-10 space-y-14">
          <div className="grid gap-12 lg:grid-cols-12">
            <div className="space-y-6 lg:col-span-5">
              <div>
                <h2 className="text-lg font-semibold text-white">
                  Sinov yoki kalit aktivatsiyasi
                </h2>
                <p className="mt-1 text-xs text-zinc-400">
                  Desktop ilovasida ko‘rsatilgan qurilma identifikatorini kiriting.
                </p>
              </div>

              <div className="space-y-3 border-b border-white/10 pb-6">
                <label htmlFor="lic-dev-id" className="block text-xs text-zinc-400">
                  Qurilma ID
                </label>
                <input
                  id="lic-dev-id"
                  type="text"
                  value={deviceId}
                  onChange={(e) => setDeviceId(e.target.value)}
                  placeholder="WIN11-STUDIO-01"
                  className="w-full rounded-lg border border-white/10 bg-[#121419] px-3.5 py-2.5 font-mono text-sm text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                />
                {trial ? (
                  <p className="font-mono text-xs text-zinc-400">
                    3 kunlik sinov olingan ({trial.deviceId} · {formatDateFromUnix(trial.expiresAt)})
                  </p>
                ) : (
                  <button
                    type="button"
                    disabled={busy || deviceId.trim().length < 8}
                    onClick={() => void handleClaimTrial()}
                    className="w-full rounded-lg border border-white/15 py-2.5 text-sm font-medium text-zinc-100 transition-colors hover:border-white/35 disabled:opacity-50"
                  >
                    3 kunlik bepul sinovni olish
                  </button>
                )}
              </div>

              <form onSubmit={handleActivateKey} className="space-y-3 border-b border-white/10 pb-6">
                <label htmlFor="lic-dev-name" className="block text-xs text-zinc-400">
                  Kompyuter nomi
                </label>
                <input
                  id="lic-dev-name"
                  type="text"
                  value={deviceName}
                  onChange={(e) => setDeviceName(e.target.value)}
                  className="w-full rounded-lg border border-white/10 bg-[#121419] px-3.5 py-2.5 text-sm text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                />
                <label htmlFor="lic-key" className="block text-xs text-zinc-400">
                  Aktivatsiya kaliti
                </label>
                <input
                  id="lic-key"
                  type="text"
                  value={activationKey}
                  onChange={(e) => setActivationKey(e.target.value)}
                  placeholder="KP-XXXXX-XXXXX-XXXXX-XXXXX-XXXXX"
                  className="w-full rounded-lg border border-white/10 bg-[#121419] px-3.5 py-2.5 font-mono text-sm text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={busy || activationKey.trim().length < 10 || deviceId.trim().length < 8}
                  className="w-full rounded-lg bg-[#f5efe6] py-2.5 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white disabled:opacity-50"
                >
                  Kalitni faollashtirish
                </button>
              </form>

              {hasActiveUnexpiredSub && (
                <div className="space-y-4 border-b border-white/10 pb-6">
                  <div>
                    <h3 className="text-sm font-semibold text-white">
                      Desktop aktivatsiya kaliti olish
                    </h3>
                    <p className="mt-1 text-xs leading-relaxed text-zinc-400">
                      Windows ilovasiga kirish uchun yangi bir martalik kalit yarating. Eski kalit
                      bekor qilinadi, ulangan qurilmalar esa faol qoladi.
                    </p>
                  </div>
                  {confirmRotateOwnKey ? (
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleRotateOwnKey(false)}
                        className="rounded-lg bg-[#f5efe6] px-4 py-2 text-xs font-semibold text-[#0b0c0e] hover:bg-white disabled:opacity-50"
                      >
                        Ha, yangi kalit yaratish
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setConfirmRotateOwnKey(false)}
                        className="rounded-lg border border-white/15 px-4 py-2 text-xs text-zinc-300 hover:border-white/35"
                      >
                        Bekor qilish
                      </button>
                    </div>
                  ) : confirmRotateTelegram ? (
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleRotateOwnKey(true)}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-[#f5efe6] px-4 py-2 text-xs font-semibold text-[#0b0c0e] hover:bg-white disabled:opacity-50"
                      >
                        <Send className="h-3.5 w-3.5" />
                        Ha, Telegramga yuborish
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setConfirmRotateTelegram(false)}
                        className="rounded-lg border border-white/15 px-4 py-2 text-xs text-zinc-300 hover:border-white/35"
                      >
                        Bekor qilish
                      </button>
                    </div>
                  ) : (
                    <div className="flex flex-wrap gap-2.5">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setConfirmRotateOwnKey(true)}
                        className="inline-flex items-center gap-2 rounded-lg border border-white/15 px-4 py-2 text-xs font-medium text-zinc-100 hover:border-[#f5efe6] hover:text-white"
                      >
                        <KeyRound className="h-3.5 w-3.5" />
                        Yangi desktop kalit olish
                      </button>
                      {telegramLink?.linked && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => setConfirmRotateTelegram(true)}
                          className="inline-flex items-center gap-2 rounded-lg border border-[#f5efe6]/40 bg-[#f5efe6]/10 px-4 py-2 text-xs font-medium text-[#f5efe6] hover:bg-[#f5efe6]/20"
                        >
                          <Send className="h-3.5 w-3.5" />
                          Kalitni Telegramga yuborish
                        </button>
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* Telegram Bot Account Linking */}
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="inline-flex items-center gap-2 text-sm font-semibold text-white">
                    <MessageSquare className="h-4 w-4 text-[#f5efe6]" />
                    Telegram bot orqali kalit olish
                  </h3>
                  {telegramLink?.linked && (
                    <span className="font-mono text-[11px] text-emerald-400">Ulangan</span>
                  )}
                </div>

                {telegramLink?.linked ? (
                  <div className="space-y-3 rounded-xl border border-white/10 bg-[#121419] p-4 text-xs">
                    <p className="text-zinc-300">
                      Ulangan chat:{' '}
                      <span className="font-mono font-semibold text-white">
                        {telegramLink.telegramUsername
                          ? `@${telegramLink.telegramUsername}`
                          : telegramLink.telegramFirstName || 'Telegram hisob'}
                      </span>
                    </p>
                    <p className="leading-relaxed text-zinc-400">
                      Admin obuna ochganda yoki bot ichida <span className="font-mono text-zinc-200">/key</span>{' '}
                      yozganingizda aktivatsiya kalitingiz bevosita Telegramingizga keladi.
                    </p>
                    <div className="flex flex-wrap gap-2.5 pt-1">
                      {overview.telegram?.botUrl && (
                        <a
                          href={overview.telegram.botUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 px-3 py-1.5 font-medium text-zinc-200 hover:border-[#f5efe6] hover:text-white"
                        >
                          <Send className="h-3.5 w-3.5" />
                          Botni ochish
                        </a>
                      )}
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleUnlinkTelegram()}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 px-3 py-1.5 text-zinc-400 hover:border-red-500/50 hover:text-red-400"
                      >
                        <Unlink className="h-3.5 w-3.5" />
                        Telegramni uzish
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-3 rounded-xl border border-white/10 bg-[#121419] p-4 text-xs">
                    <p className="leading-relaxed text-zinc-400">
                      Telegram botni ulasangiz, yangi obuna va aktivatsiya kalitlari darhol Telegram
                      shaxsiy xabaringizga yuboriladi.
                    </p>
                    <div className="flex flex-wrap gap-2.5">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleGenerateTelegramLink()}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-[#f5efe6] px-3.5 py-2 font-semibold text-[#0b0c0e] hover:bg-white disabled:opacity-50"
                      >
                        <Link2 className="h-3.5 w-3.5" />
                        Telegram botni ulash
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void loadAccountData()}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 px-3 py-2 text-zinc-300 hover:border-white/35"
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                        Tekshirish
                      </button>
                    </div>

                    {tgLinkCode && (
                      <div className="mt-2 space-y-2.5 border-t border-white/10 pt-3">
                        <p className="text-zinc-300">
                          15 daqiqalik ulash buyrug‘i (Telegram botga yuboring):
                        </p>
                        <div className="flex items-center justify-between gap-2 rounded-lg border border-white/10 bg-[#0b0c0e] px-3 py-2">
                          <code className="font-mono text-xs text-[#f5efe6]">
                            /start {tgLinkCode.token}
                          </code>
                          <button
                            type="button"
                            onClick={() => void copyTelegramStartCommand()}
                            className="inline-flex items-center gap-1 text-[11px] font-medium text-zinc-300 hover:text-white"
                          >
                            {copiedTgCode ? (
                              <>
                                <Check className="h-3 w-3" />
                                Nusxalandi
                              </>
                            ) : (
                              <>
                                <Copy className="h-3 w-3" />
                                Nusxalash
                              </>
                            )}
                          </button>
                        </div>
                        {tgLinkCode.deepLink ? (
                          <a
                            href={tgLinkCode.deepLink}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1.5 rounded-lg bg-[#f5efe6] px-3.5 py-2 font-semibold text-[#0b0c0e] hover:bg-white"
                          >
                            <Send className="h-3.5 w-3.5" />
                            Telegramda @{tgLinkCode.botUsername} ni ochish
                          </a>
                        ) : (
                          <p className="text-zinc-500">
                            Telegram bot tokeni server sozlamalariga qo‘shilgach bir bosishda ochiladigan
                            havola paydo bo‘ladi.
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>

            <div className="lg:col-span-7">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 pb-3">
                <h2 className="text-lg font-semibold text-white">
                  {profileUi.licensesCapsTitle}
                </h2>
                <div className="flex items-center gap-3 shrink-0">
                  <ProfileLocaleSwitch
                    locale={profileLocale}
                    onChange={setProfileLocale}
                    variant="dark"
                  />
                  <span className="font-mono text-xs tabular-nums text-zinc-400">
                    {selectedCaps.length} / {subscription?.maxSlots ?? 3}
                  </span>
                </div>
              </div>
              {draftDiffersFromSaved && (
                <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#f5efe6]/30 bg-[#121419] px-4 py-3 text-xs">
                  <span className="text-zinc-200">
                    Tariflar sahifasida tanlangan {normalizedDraftCaps.length} ta modul tayyor.
                  </span>
                  <button
                    type="button"
                    onClick={() => setSelectedCaps(normalizedDraftCaps)}
                    className="rounded-lg bg-[#f5efe6] px-3 py-1.5 font-semibold text-[#0b0c0e] hover:bg-white"
                  >
                    Tarifdagi tanlovni qo‘llash
                  </button>
                </div>
              )}
              <div className="divide-y divide-white/10 border-b border-white/10">
                {overview.capabilities.map((cap) => {
                  const limit = subscription?.maxSlots ?? 3;
                  const checked = selectedCaps.includes(cap.id);
                  const disabled = !hasActiveUnexpiredSub || (!checked && selectedCaps.length >= limit);
                  const capLabel = getLocalizedCapabilityLabel(
                    cap.id,
                    cap.label,
                    profileLocale,
                  );
                  return (
                    <label
                      key={cap.id}
                      className={`flex items-center justify-between py-2.5 text-sm ${
                        disabled ? 'cursor-not-allowed opacity-45' : 'cursor-pointer'
                      }`}
                    >
                      <span className="flex items-center gap-3 text-zinc-200">
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={disabled}
                          onChange={() =>
                            setSelectedCaps((prev) =>
                              prev.includes(cap.id)
                                ? prev.filter((id) => id !== cap.id)
                                : [...prev, cap.id],
                            )
                          }
                          className="h-4 w-4 accent-[#f5efe6]"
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
              <button
                type="button"
                disabled={busy || !hasActiveUnexpiredSub}
                onClick={() => void handleSaveCapabilities()}
                className="mt-5 rounded-lg bg-[#f5efe6] px-5 py-2.5 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white disabled:opacity-50"
              >
                Tanlovni saqlash
              </button>
            </div>
          </div>

          {/* Online Billing Checkout */}
          {overview.billing.onlinePaymentsEnabled ? (
            <section className="border-t border-white/10 pt-10 space-y-6">
              <div className="flex flex-wrap items-end justify-between gap-4">
                <div>
                  <h2 className="text-lg font-semibold text-white">
                    Obuna sotib olish (Click / Payme / Stripe)
                  </h2>
                  <p className="mt-1 text-xs text-zinc-400">
                    To‘lov tasdiqlangach obuna avtomatik faollashadi va qolgan AI kreditlar saqlanib
                    qoladi.
                  </p>
                </div>
                <div className="flex rounded-lg border border-white/10 bg-[#121419] p-1 text-xs">
                  {(
                    [
                      { id: 'yearly', label: 'Yillik' },
                      { id: 'monthly', label: 'Oylik' },
                    ] as const
                  ).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setCheckoutPlan(item.id)}
                      className={`rounded-md px-4 py-1.5 font-medium transition-colors ${
                        checkoutPlan === item.id
                          ? 'bg-[#f5efe6] text-[#0b0c0e]'
                          : 'text-zinc-400 hover:text-zinc-100'
                      }`}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="grid gap-8 lg:grid-cols-12">
                <div className="space-y-4 lg:col-span-5">
                  <div className="grid grid-cols-4 gap-2">
                    {[0, 1, 2, 3].map((packs) => {
                      const slots =
                        overview.billing.baseSlots + packs * overview.billing.addonIncrement;
                      return (
                        <button
                          key={packs}
                          type="button"
                          onClick={() => setCheckoutAddons(packs)}
                          className={`rounded-lg border py-2 font-mono text-xs font-medium tabular-nums transition-colors ${
                            checkoutAddons === packs
                              ? 'border-[#f5efe6] bg-[#f5efe6] text-[#0b0c0e]'
                              : 'border-white/10 bg-[#121419] text-zinc-300 hover:border-white/30'
                          }`}
                        >
                          {slots} slot
                        </button>
                      );
                    })}
                  </div>
                  <div className="border-y border-white/10 py-4">
                    <div className="flex items-baseline gap-2">
                      <span className="font-mono text-3xl font-bold tabular-nums text-white">
                        ${checkoutPriceUsd}
                      </span>
                      <span className="text-xs text-zinc-400">
                        / {checkoutPlan === 'yearly' ? 'yil' : 'oy'} · {checkoutSlots} ta faol slot
                      </span>
                    </div>
                    <p className="mt-1 font-mono text-xs tabular-nums text-zinc-500">
                      ≈ {checkoutPriceUzs.toLocaleString('uz-UZ')} so‘m
                    </p>
                  </div>
                </div>

                <div className="space-y-3 lg:col-span-7">
                  <div className="grid gap-3 sm:grid-cols-3">
                    {overview.billing.providers.map((provider) => {
                      const ready = Boolean(provider.checkoutReady);
                      return (
                        <button
                          key={provider.id}
                          type="button"
                          disabled={busy || !ready}
                          onClick={() => void handleStartCheckout(provider.id)}
                          className={`flex flex-col items-start justify-between gap-2 rounded-xl border p-4 text-left transition-colors ${
                            ready
                              ? 'border-white/15 bg-[#121419] hover:border-[#f5efe6]'
                              : 'cursor-not-allowed border-white/10 bg-[#0e1014] opacity-55'
                          }`}
                        >
                          <span className="text-sm font-semibold text-white">{provider.name}</span>
                          <span className="text-[11px] text-zinc-400">{provider.region}</span>
                          <span
                            className={`text-[11px] font-medium ${
                              ready ? 'text-[#f5efe6]' : 'text-zinc-500'
                            }`}
                          >
                            {ready ? 'To‘lovga o‘tish →' : 'Sozlanmoqda'}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                  {pendingCheckoutLink && (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#f5efe6]/35 bg-[#121419] px-4 py-3 text-xs">
                      <div>
                        <p className="font-medium text-white">
                          Buyurtma #{pendingCheckoutLink.orderId} tayyor (
                          {pendingCheckoutLink.provider.toUpperCase()})
                        </p>
                        <p className="mt-0.5 text-zinc-400">
                          Agar sahifa avtomatik ochilmasa, quyidagi havolani bosing.
                        </p>
                      </div>
                      <a
                        href={pendingCheckoutLink.url}
                        target="_top"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1.5 rounded-lg bg-[#f5efe6] px-3.5 py-2 font-semibold text-[#0b0c0e] hover:bg-white"
                      >
                        To‘lov sahifasini ochish
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    </div>
                  )}
                </div>
              </div>
            </section>
          ) : (
            <section className="border-t border-white/10 pt-10">
              <div className="flex flex-wrap items-start justify-between gap-6 rounded-xl border border-white/10 bg-[#121419] p-6">
                <div className="max-w-2xl space-y-2">
                  <h2 className="text-base font-semibold text-white">
                    Obuna faollashtirish (onlayn to‘lov vaqtinchalik to‘xtatilgan)
                  </h2>
                  <p className="text-xs leading-relaxed text-zinc-400">
                    Hozircha Click, Payme va Stripe orqali onlayn to‘lov tizimlari vaqtinchalik
                    ishlatilmaydi. Dasturdan foydalanish uchun yuqoridagi{' '}
                    <span className="text-zinc-200">3 kunlik bepul sinov</span>ni yoqing yoki
                    Telegram botni ulang — administrator bergan aktivatsiya kaliti bevosita Telegram
                    botingizga yuboriladi.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2.5">
                  {overview.telegram?.botUrl && (
                    <a
                      href={overview.telegram.botUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-lg bg-[#f5efe6] px-4 py-2 text-xs font-semibold text-[#0b0c0e] hover:bg-white"
                    >
                      <Send className="h-3.5 w-3.5" />
                      Telegram bot (@{overview.telegram.botUsername})
                    </a>
                  )}
                  <a
                    href="mailto:karimov.video.edit@gmail.com"
                    className="rounded-lg border border-white/15 px-4 py-2 text-xs font-medium text-zinc-200 hover:border-[#f5efe6] hover:text-white"
                  >
                    karimov.video.edit@gmail.com
                  </a>
                </div>
              </div>
            </section>
          )}

          {orders.length > 0 && (
            <section>
              <h3 className="text-lg font-semibold text-white">Buyurtmalar tarixi</h3>
              <div className="mt-4 overflow-x-auto border-y border-white/10">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-white/10 text-zinc-400">
                      <th className="py-3 pr-4 font-medium">Buyurtma</th>
                      <th className="py-3 pr-4 font-medium">Usul</th>
                      <th className="py-3 pr-4 font-medium">Tarif</th>
                      <th className="py-3 pr-4 font-medium">Summa</th>
                      <th className="py-3 pr-4 font-medium">Holat</th>
                      <th className="py-3 text-right font-medium">Sana</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/10">
                    {orders.map((ord) => (
                      <tr key={ord.id} className="hover:bg-white/[0.02]">
                        <td className="py-3 pr-4 font-mono text-zinc-300">{ord.id}</td>
                        <td className="py-3 pr-4 uppercase text-zinc-200">{ord.provider}</td>
                        <td className="py-3 pr-4 text-zinc-300">
                          {PLAN_LABELS[ord.plan] || ord.plan} ·{' '}
                          {overview.billing.baseSlots +
                            ord.addonPacks * overview.billing.addonIncrement}{' '}
                          slot
                        </td>
                        <td className="py-3 pr-4 font-mono tabular-nums text-zinc-100">
                          ${ord.amountUsd} ({ord.amountUzs.toLocaleString('uz-UZ')} so‘m)
                        </td>
                        <td className="py-3 pr-4 text-zinc-300">
                          {ORDER_STATUS_LABELS[ord.status] || ord.status}
                        </td>
                        <td className="py-3 text-right font-mono tabular-nums text-zinc-400">
                          {formatIsoDate(ord.paidAt || ord.createdAt)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </div>
      ) : page === 'devices' ? (
        <div className="mt-10 divide-y divide-white/10 border-y border-white/10">
          {devices.length === 0 ? (
            <p className="py-8 text-sm text-zinc-400">
              Hozircha faollashtirilgan qurilma yo‘q. Litsenziyalar bo‘limida kalit kiriting.
            </p>
          ) : (
            devices.map((dev) => (
              <div
                key={`${dev.subscriptionId ?? 'sub'}-${dev.deviceId}`}
                className="flex flex-wrap items-center justify-between gap-4 py-4"
              >
                <div>
                  <div className="text-sm font-medium text-white">{dev.deviceName}</div>
                  <div className="mt-0.5 font-mono text-xs tabular-nums text-zinc-500">
                    {dev.deviceId} · {STATUS_LABELS[dev.status] || dev.status} ·{' '}
                    {formatDateFromUnix(dev.activatedAt)}
                  </div>
                </div>
                {dev.status === 'active' && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDeactivateDevice(dev.deviceId)}
                    className="rounded-lg border border-white/15 px-3.5 py-1.5 text-xs text-zinc-200 transition-colors hover:border-red-400/50 hover:text-red-300"
                  >
                    Uzish
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      ) : !signedIn && (page === 'admin-owner' || page === 'admin-staff') ? (
        <div className="mt-12 max-w-lg space-y-4 rounded-xl border border-white/10 bg-[#121419] p-6">
          <h2 className="text-lg font-medium text-zinc-100">
            {page === 'admin-owner' ? 'Egasi paneliga kirish' : 'Xodim paneliga kirish'}
          </h2>
          <p className="text-sm text-zinc-400">
            Loyiha arxivini yuklab olish va boshqaruv bo‘limini ochish uchun loyiha egasi Google
            hisobi bilan kiring.
          </p>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleGoogleSignIn()}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-[#f5efe6] px-5 py-2.5 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white disabled:opacity-60"
          >
            {busy && <Loader2 className="h-4 w-4 animate-spin" />}
            Google orqali kirish
          </button>
        </div>
      ) : !isStaff || (page === 'admin-owner' && !isOwner) ? (
        <div className="mt-12 max-w-lg space-y-2">
          <h2 className="text-lg font-medium text-zinc-100">Ruxsat yetarli emas</h2>
          <p className="text-sm text-zinc-400">
            {adminError ||
              (page === 'admin-owner'
                ? 'Bu sahifa faqat loyiha egasi (owner) uchun ochiq.'
                : 'Bu sahifa faqat xodimlar va loyiha egasi uchun ochiq.')}
          </p>
        </div>
      ) : (
        (() => {
          const query = adminSearch.trim().toLowerCase();
          const allSubs = adminData?.subscriptions ?? [];
          const filteredSubs = allSubs.filter((s) => {
            if (subStatusFilter !== 'all' && s.status !== subStatusFilter) return false;
            if (!query) return true;
            return (
              s.userEmail.toLowerCase().includes(query) ||
              s.userName.toLowerCase().includes(query) ||
              (s.telegramUsername || '').toLowerCase().includes(query) ||
              s.subscriptionId.toLowerCase().includes(query)
            );
          });
          const allDevices = adminData?.devices ?? [];
          const filteredDevices = allDevices.filter((d) => {
            if (!query) return true;
            return (
              d.userEmail.toLowerCase().includes(query) ||
              d.deviceName.toLowerCase().includes(query) ||
              d.deviceId.toLowerCase().includes(query)
            );
          });
          const allUsers = adminData?.users ?? [];
          const filteredUsers = allUsers.filter((u) => {
            if (!query) return true;
            return (
              u.fullName.toLowerCase().includes(query) ||
              u.email.toLowerCase().includes(query) ||
              (u.telegramUsername || '').toLowerCase().includes(query)
            );
          });
          const allAudit = adminData?.auditEvents ?? [];
          const filteredAudit = allAudit.filter((ev) => {
            if (!query) return true;
            const label = AUDIT_ACTION_LABELS[ev.action] || ev.action;
            return (
              label.toLowerCase().includes(query) ||
              ev.actorEmail.toLowerCase().includes(query) ||
              ev.targetId.toLowerCase().includes(query)
            );
          });

          const adminSections: Array<{ id: typeof adminTab; label: string }> =
            page === 'admin-owner' && isOwner
              ? [
                  { id: 'subs', label: `Obunalar (${allSubs.length})` },
                  { id: 'devices', label: `Qurilmalar (${allDevices.length})` },
                  { id: 'users', label: `Foydalanuvchilar (${allUsers.length})` },
                  { id: 'releases', label: `Relizlar (.exe) (${adminData?.releases.length ?? 0})` },
                  { id: 'telegram', label: 'Telegram bot' },
                  { id: 'audit', label: `So‘nggi amallar (${allAudit.length})` },
                ]
              : [
                  { id: 'subs', label: `Obunalar (${allSubs.length})` },
                  { id: 'devices', label: `Qurilmalar (${allDevices.length})` },
                ];

          const effectiveTab = adminSections.some((sec) => sec.id === adminTab)
            ? adminTab
            : 'subs';

          return (
            <div className="mt-10 space-y-10">
              {/* Noir Atelier Clean Summary Metrics */}
              <dl className="grid grid-cols-2 gap-8 border-b border-white/10 pb-8 sm:grid-cols-4">
                <div>
                  <dt className="text-xs text-zinc-400">Foydalanuvchilar</dt>
                  <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums text-white">
                    {allUsers.length}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-zinc-400">Faol obunalar</dt>
                  <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#f5efe6]">
                    {allSubs.filter((s) => s.status === 'active').length}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-zinc-400">Faol qurilmalar</dt>
                  <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums text-white">
                    {allDevices.filter((d) => d.status === 'active').length}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-zinc-400">E’lon qilingan relizlar</dt>
                  <dd className="mt-1 font-mono text-2xl font-semibold tabular-nums text-white">
                    {adminData?.releases.length ?? 0}
                  </dd>
                </div>
              </dl>

              {/* Section Navigation & Live Search */}
              <div className="flex flex-col gap-4 border-b border-white/10 pb-4 lg:flex-row lg:items-center lg:justify-between">
                <div className="flex flex-wrap gap-1.5">
                  {adminSections.map((sec) => (
                    <button
                      key={sec.id}
                      type="button"
                      onClick={() => setAdminTab(sec.id)}
                      className={`rounded-lg px-3.5 py-2 text-xs font-medium transition-colors whitespace-nowrap ${
                        effectiveTab === sec.id
                          ? 'bg-[#f5efe6] text-[#0b0c0e]'
                          : 'border border-white/10 bg-[#121419] text-zinc-300 hover:border-white/25 hover:text-white'
                      }`}
                    >
                      {sec.label}
                    </button>
                  ))}
                </div>
                {effectiveTab !== 'releases' && effectiveTab !== 'telegram' && (
                  <input
                    type="search"
                    value={adminSearch}
                    onChange={(e) => setAdminSearch(e.target.value)}
                    placeholder="Email, ism, Telegram yoki ID bo‘yicha qidirish..."
                    className="w-full rounded-lg border border-white/10 bg-[#121419] px-3.5 py-2 text-xs text-zinc-100 placeholder:text-zinc-500 focus:border-[#f5efe6] focus:outline-none lg:w-72"
                  />
                )}
              </div>

              {effectiveTab === 'subs' && (
                <div className="space-y-12">
                  {/* Balanced 4-Column Create Subscription Form */}
                  <section className="rounded-xl border border-white/10 bg-[#121419] p-6">
                    <h2 className="text-base font-semibold text-white">Yangi obuna berish</h2>
                    <form
                      onSubmit={handleAdminCreateSub}
                      className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
                    >
                      <div>
                        <label htmlFor="adm-email" className="block text-xs text-zinc-400">
                          Foydalanuvchi emaili
                        </label>
                        <input
                          id="adm-email"
                          type="email"
                          list="studio-users-list"
                          required
                          value={subTargetEmail}
                          onChange={(e) => setSubTargetEmail(e.target.value)}
                          className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#0b0c0e] px-3 py-2 text-sm text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                        />
                        <datalist id="studio-users-list">
                          {allUsers.map((u) => (
                            <option key={u.id} value={u.email} />
                          ))}
                        </datalist>
                      </div>
                      <div>
                        <label htmlFor="adm-plan" className="block text-xs text-zinc-400">
                          Tarif
                        </label>
                        <select
                          id="adm-plan"
                          value={subPlan}
                          onChange={(e) => {
                            const next = e.target.value === 'monthly' ? 'monthly' : 'yearly';
                            setSubPlan(next);
                            setSubDays(next === 'yearly' ? 365 : 30);
                          }}
                          className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#0b0c0e] px-3 py-2 text-sm text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                        >
                          <option value="yearly">Yillik ($19 + paket)</option>
                          <option value="monthly">Oylik ($5 + paket)</option>
                        </select>
                      </div>
                      <div>
                        <label htmlFor="adm-addons" className="block text-xs text-zinc-400">
                          Qo‘shimcha slot paketlari
                        </label>
                        <select
                          id="adm-addons"
                          value={subAddonPacks}
                          onChange={(e) => setSubAddonPacks(Number(e.target.value))}
                          className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#0b0c0e] px-3 py-2 font-mono text-sm text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                        >
                          <option value={0}>0 paket (3 slot)</option>
                          <option value={1}>+1 paket (6 slot)</option>
                          <option value={2}>+2 paket (9 slot)</option>
                          <option value={3}>+3 paket (12 slot)</option>
                        </select>
                      </div>
                      <div>
                        <label htmlFor="adm-days" className="block text-xs text-zinc-400">
                          Muddat (kun)
                        </label>
                        <input
                          id="adm-days"
                          type="number"
                          min={1}
                          max={1825}
                          value={subDays}
                          onChange={(e) => setSubDays(Number(e.target.value) || 365)}
                          className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#0b0c0e] px-3 py-2 font-mono text-sm tabular-nums text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                        />
                      </div>
                      <div>
                        <label htmlFor="adm-devs" className="block text-xs text-zinc-400">
                          Maksimal qurilmalar
                        </label>
                        <input
                          id="adm-devs"
                          type="number"
                          min={1}
                          max={10}
                          value={subDevices}
                          onChange={(e) => setSubDevices(Number(e.target.value) || 2)}
                          className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#0b0c0e] px-3 py-2 font-mono text-sm tabular-nums text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                        />
                      </div>
                      <div>
                        <label htmlFor="adm-credits" className="block text-xs text-zinc-400">
                          AI kreditlar
                        </label>
                        <input
                          id="adm-credits"
                          type="number"
                          min={0}
                          max={10000}
                          value={subCredits}
                          onChange={(e) => setSubCredits(Number(e.target.value) || 0)}
                          className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#0b0c0e] px-3 py-2 font-mono text-sm tabular-nums text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label htmlFor="adm-ref" className="block text-xs text-zinc-400">
                          To‘lov raqami
                        </label>
                        <input
                          id="adm-ref"
                          type="text"
                          required
                          minLength={3}
                          placeholder="MANUAL-2026-001"
                          value={subPayRef}
                          onChange={(e) => setSubPayRef(e.target.value)}
                          className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#0b0c0e] px-3 py-2 font-mono text-sm text-zinc-100 focus:border-[#f5efe6] focus:outline-none"
                        />
                      </div>
                      <div className="sm:col-span-2 lg:col-span-3 flex items-center">
                        <label className="flex cursor-pointer items-center gap-2.5 text-xs text-zinc-300">
                          <input
                            type="checkbox"
                            checked={subSendTelegram}
                            onChange={(e) => setSubSendTelegram(e.target.checked)}
                            className="h-4 w-4 accent-[#f5efe6]"
                          />
                          Aktivatsiya kalitini Telegram botiga ham yuborish
                          {(() => {
                            const matched = allUsers.find(
                              (u) => u.email.toLowerCase() === subTargetEmail.trim().toLowerCase(),
                            );
                            if (!matched) return null;
                            return matched.telegramLinked ? (
                              <span className="font-mono text-emerald-400">
                                ({matched.telegramUsername ? `@${matched.telegramUsername}` : 'ulangan'})
                              </span>
                            ) : (
                              <span className="text-zinc-500">(hali Telegram ulamagan)</span>
                            );
                          })()}
                        </label>
                      </div>
                      <div className="flex items-end">
                        <button
                          type="submit"
                          disabled={busy}
                          className="w-full rounded-lg bg-[#f5efe6] px-4 py-2.5 text-sm font-semibold text-[#0b0c0e] transition-colors hover:bg-white disabled:opacity-60"
                        >
                          Obuna yaratish
                        </button>
                      </div>
                    </form>
                  </section>

                  {/* Subscriptions Table */}
                  <section>
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <h2 className="text-lg font-semibold text-white">Obunalar ro‘yxati</h2>
                      <div className="flex flex-wrap gap-1 rounded-lg border border-white/10 bg-[#121419] p-1 text-xs">
                        {(
                          [
                            { id: 'all', label: 'Barchasi' },
                            { id: 'active', label: 'Faol' },
                            { id: 'revoked', label: 'Bekor qilingan' },
                            { id: 'expired', label: 'Tugagan' },
                          ] as const
                        ).map((f) => (
                          <button
                            key={f.id}
                            type="button"
                            onClick={() => setSubStatusFilter(f.id)}
                            className={`rounded-md px-3 py-1 transition-colors ${
                              subStatusFilter === f.id
                                ? 'bg-[#f5efe6] font-medium text-[#0b0c0e]'
                                : 'text-zinc-400 hover:text-zinc-100'
                            }`}
                          >
                            {f.label}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="mt-4 overflow-x-auto border-y border-white/10">
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="border-b border-white/10 text-zinc-400">
                            <th className="py-3 pr-4 font-medium">Foydalanuvchi</th>
                            <th className="py-3 pr-4 font-medium">Tarif</th>
                            <th className="py-3 pr-4 font-medium">Slot / Qurilma</th>
                            <th className="py-3 pr-4 font-medium">Kredit</th>
                            <th className="py-3 pr-4 font-medium">Holat</th>
                            <th className="py-3 pr-4 font-medium">Tugash</th>
                            <th className="py-3 text-right font-medium">Amallar</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/10">
                          {filteredSubs.length === 0 ? (
                            <tr>
                              <td colSpan={7} className="py-6 text-zinc-500">
                                Mos obuna topilmadi.
                              </td>
                            </tr>
                          ) : (
                            filteredSubs.map((s) => (
                              <tr key={s.subscriptionId} className="hover:bg-white/[0.02]">
                                <td className="py-3.5 pr-4">
                                  <div className="text-zinc-100">{s.userEmail}</div>
                                  <div className="mt-0.5 text-[11px]">
                                    {s.telegramLinked ? (
                                      <span className="font-mono text-emerald-400">
                                        Telegram: {s.telegramUsername ? `@${s.telegramUsername}` : 'ulangan'}
                                      </span>
                                    ) : (
                                      <span className="text-zinc-500">Telegram ulanmagan</span>
                                    )}
                                  </div>
                                </td>
                                <td className="py-3.5 pr-4 font-mono tabular-nums text-zinc-300">
                                  {PLAN_LABELS[s.plan] || s.plan} · ${s.priceUsd}
                                </td>
                                <td className="py-3.5 pr-4 font-mono tabular-nums text-zinc-300">
                                  {s.maxSlots} / {s.maxDevices}
                                </td>
                                <td className="py-3.5 pr-4 font-mono tabular-nums text-zinc-300">
                                  {s.aiCreditsRemaining.toLocaleString('uz-UZ')}
                                </td>
                                <td className="py-3.5 pr-4 text-zinc-300">
                                  {STATUS_LABELS[s.status] || s.status}
                                </td>
                                <td className="py-3.5 pr-4 font-mono tabular-nums text-zinc-400">
                                  {formatDateFromUnix(s.expiresAt)}
                                </td>
                                <td className="py-3.5 text-right whitespace-nowrap">
                                  {(isOwner || s.subscriptionId !== 'owner-master-studio-ai') && (
                                    <>
                                      {s.subscriptionId !== 'owner-master-studio-ai' && (
                                        <>
                                          <button
                                            type="button"
                                            disabled={busy}
                                            onClick={() =>
                                              void handleAdminUpdateSub(
                                                s.subscriptionId,
                                                { addDays: 30 },
                                                'Obuna muddati 30 kunga uzaytirildi.',
                                              )
                                            }
                                            className="mr-3 text-zinc-300 hover:text-white"
                                          >
                                            +30 kun
                                          </button>
                                          <button
                                            type="button"
                                            disabled={busy}
                                            onClick={() =>
                                              void handleAdminUpdateSub(
                                                s.subscriptionId,
                                                { addCredits: 200 },
                                                'Hisobga 200 AI kredit qo‘shildi.',
                                              )
                                            }
                                            className="mr-3 text-zinc-300 hover:text-white"
                                          >
                                            +200 kredit
                                          </button>
                                        </>
                                      )}
                                      {s.telegramLinked && (
                                        <button
                                          type="button"
                                          disabled={busy}
                                          onClick={() =>
                                            void handleAdminSendTelegramKey(s.subscriptionId)
                                          }
                                          className="mr-3 text-emerald-400 hover:text-emerald-300"
                                        >
                                          Telegramga yuborish
                                        </button>
                                      )}
                                      <button
                                        type="button"
                                        disabled={busy}
                                        onClick={() => void handleAdminRotateKey(s.subscriptionId)}
                                        className="mr-3 text-[#f5efe6] hover:text-white"
                                      >
                                        Kalitni yangilash
                                      </button>
                                    </>
                                  )}
                                  {s.status === 'active' &&
                                    s.subscriptionId !== 'owner-master-studio-ai' &&
                                    (confirmRevokeSubId === s.subscriptionId ? (
                                      <span className="inline-flex items-center gap-2">
                                        <button
                                          type="button"
                                          disabled={busy}
                                          onClick={() => void handleAdminRevokeSub(s.subscriptionId)}
                                          className="font-semibold text-red-400 hover:text-red-300"
                                        >
                                          Tasdiqlash
                                        </button>
                                        <button
                                          type="button"
                                          disabled={busy}
                                          onClick={() => setConfirmRevokeSubId(null)}
                                          className="text-zinc-400 hover:text-zinc-200"
                                        >
                                          Yo‘q
                                        </button>
                                      </span>
                                    ) : (
                                      <button
                                        type="button"
                                        disabled={busy}
                                        onClick={() => setConfirmRevokeSubId(s.subscriptionId)}
                                        className="text-red-400 hover:text-red-300"
                                      >
                                        Bekor qilish
                                      </button>
                                    ))}
                                  {s.status !== 'active' &&
                                    (isOwner || s.subscriptionId !== 'owner-master-studio-ai') && (
                                      <button
                                        type="button"
                                        disabled={busy}
                                        onClick={() =>
                                          void handleAdminUpdateSub(
                                            s.subscriptionId,
                                            { reactivate: true },
                                            'Obuna qayta faollashtirildi.',
                                          )
                                        }
                                        className="text-emerald-400 hover:text-emerald-300"
                                      >
                                        Faollashtirish
                                      </button>
                                    )}
                                  {!isOwner && s.subscriptionId === 'owner-master-studio-ai' && (
                                    <span className="text-zinc-500">Himoyalangan</span>
                                  )}
                                </td>
                              </tr>
                            ))
                          )}
                        </tbody>
                      </table>
                    </div>
                  </section>
                </div>
              )}

              {effectiveTab === 'devices' && (
                <section>
                  <h2 className="text-lg font-semibold text-white">Ulangan qurilmalar</h2>
                  <div className="mt-4 overflow-x-auto border-y border-white/10">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-white/10 text-zinc-400">
                          <th className="py-3 pr-4 font-medium">Foydalanuvchi</th>
                          <th className="py-3 pr-4 font-medium">Qurilma</th>
                          <th className="py-3 pr-4 font-medium">Tarif</th>
                          <th className="py-3 pr-4 font-medium">Holat</th>
                          <th className="py-3 pr-4 font-medium">So‘nggi faollik</th>
                          <th className="py-3 text-right font-medium">Boshqaruv</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/10">
                        {filteredDevices.length === 0 ? (
                          <tr>
                            <td colSpan={6} className="py-6 text-zinc-500">
                              Mos Windows qurilmasi topilmadi.
                            </td>
                          </tr>
                        ) : (
                          filteredDevices.map((dev) => (
                            <tr key={dev.id} className="hover:bg-white/[0.02]">
                              <td className="py-3.5 pr-4 text-zinc-100">{dev.userEmail}</td>
                              <td className="py-3.5 pr-4">
                                <span className="text-zinc-200">{dev.deviceName}</span>
                                <span className="ml-2 font-mono text-zinc-500">{dev.deviceId}</span>
                              </td>
                              <td className="py-3.5 pr-4 text-zinc-300">
                                {PLAN_LABELS[dev.plan] || dev.plan}
                              </td>
                              <td className="py-3.5 pr-4 text-zinc-300">
                                {STATUS_LABELS[dev.status] || dev.status}
                              </td>
                              <td className="py-3.5 pr-4 font-mono tabular-nums text-zinc-400">
                                {formatDateFromUnix(dev.lastSeenAt)}
                              </td>
                              <td className="py-3.5 text-right whitespace-nowrap">
                                {dev.status === 'active' ? (
                                  isOwner || dev.ownerRole !== 'owner' ? (
                                    confirmDeactivateDevId === dev.id ? (
                                      <span className="inline-flex items-center gap-2">
                                        <button
                                          type="button"
                                          disabled={busy}
                                          onClick={() => void handleAdminDeactivateDevice(dev.id)}
                                          className="font-semibold text-red-400 hover:text-red-300"
                                        >
                                          Tasdiqlash
                                        </button>
                                        <button
                                          type="button"
                                          disabled={busy}
                                          onClick={() => setConfirmDeactivateDevId(null)}
                                          className="text-zinc-400 hover:text-zinc-200"
                                        >
                                          Yo‘q
                                        </button>
                                      </span>
                                    ) : (
                                      <button
                                        type="button"
                                        disabled={busy}
                                        onClick={() => setConfirmDeactivateDevId(dev.id)}
                                        className="text-red-400 hover:text-red-300"
                                      >
                                        Uzish
                                      </button>
                                    )
                                  ) : (
                                    <span className="text-zinc-500">Himoyalangan</span>
                                  )
                                ) : (
                                  <span className="text-zinc-600">—</span>
                                )}
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}

              {page === 'admin-owner' && isOwner && effectiveTab === 'telegram' && (
                <section className="rounded-xl border border-white/10 bg-[#121419] p-6 space-y-5">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <h2 className="inline-flex items-center gap-2 text-lg font-semibold text-white">
                        <Send className="h-4 w-4 text-[#f5efe6]" />
                        Studio AI Telegram Bot boshqaruvi
                      </h2>
                      <p className="mt-1 text-xs text-zinc-400">
                        Aktivatsiya kalitlarini bot orqali yuborish, buyruqlar (/start, /status,
                        /key, /download) va ulanish rejimini boshqarish.
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleOwnerTelegramAction('status')}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-white/15 px-3 py-1.5 text-xs text-zinc-200 hover:border-white/40"
                      >
                        <RefreshCw className="h-3.5 w-3.5" />
                        Holatni yangilash
                      </button>
                      {tgDiag?.botUrl && (
                        <a
                          href={tgDiag.botUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 rounded-lg bg-[#f5efe6] px-3 py-1.5 text-xs font-semibold text-[#0b0c0e] hover:bg-white"
                        >
                          <Send className="h-3.5 w-3.5" />
                          @{tgDiag.botUsername} ni ochish
                        </a>
                      )}
                    </div>
                  </div>

                  {tgDiag?.configured ? (
                    <>
                      <dl className="grid gap-4 border-y border-white/10 py-4 text-xs sm:grid-cols-4">
                        <div>
                          <dt className="text-zinc-500">Bot username</dt>
                          <dd className="mt-1 font-mono font-medium text-emerald-400">
                            {tgDiag.botUsername ? `@${tgDiag.botUsername}` : 'Aniqlanmoqda'}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-zinc-500">Ishlash rejimi</dt>
                          <dd className="mt-1 font-mono text-zinc-100">
                            {tgDiag.mode === 'webhook' ? 'Webhook (Push)' : 'Polling (Avtonom)'}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-zinc-500">Ulangan foydalanuvchilar</dt>
                          <dd className="mt-1 font-mono tabular-nums text-zinc-100">
                            {adminData?.linkedTelegramCount ?? 0} ta hisob
                          </dd>
                        </div>
                        <div>
                          <dt className="text-zinc-500">Navbatdagi xabarlar</dt>
                          <dd className="mt-1 font-mono tabular-nums text-zinc-100">
                            {tgDiag.pendingUpdates}
                          </dd>
                        </div>
                      </dl>
                      {tgDiag.webhookUrl && (
                        <p className="font-mono text-[11px] text-zinc-400 break-all">
                          Webhook: {tgDiag.webhookUrl}
                        </p>
                      )}
                      {tgDiag.lastError && (
                        <p className="text-xs text-red-400">So‘nggi xabar: {tgDiag.lastError}</p>
                      )}
                      <div className="flex flex-wrap gap-2.5">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleOwnerTelegramAction('sync-commands')}
                          className="rounded-lg border border-white/15 px-3.5 py-2 text-xs font-medium text-zinc-200 hover:border-[#f5efe6] hover:text-white"
                        >
                          Buyruqlarni yangilash (/start, /key...)
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleOwnerTelegramAction('polling')}
                          className="rounded-lg border border-white/15 px-3.5 py-2 text-xs font-medium text-zinc-200 hover:border-[#f5efe6] hover:text-white"
                        >
                          Polling rejimini yoqish
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleOwnerTelegramAction('webhook')}
                          className="rounded-lg border border-white/15 px-3.5 py-2 text-xs font-medium text-zinc-200 hover:border-[#f5efe6] hover:text-white"
                        >
                          HTTPS Webhook ulash
                        </button>
                      </div>
                    </>
                  ) : (
                    <div className="border-t border-white/10 pt-4 space-y-2 text-xs text-zinc-400">
                      <p className="font-medium text-zinc-200">
                        Botni ishga tushirish uchun 2 qadam:
                      </p>
                      <ol className="list-decimal pl-5 space-y-1">
                        <li>
                          Telegramda <span className="font-mono text-zinc-200">@BotFather</span> ga
                          kirib <span className="font-mono text-zinc-200">/newbot</span> yarating va
                          bot tokenini oling.
                        </li>
                        <li>
                          Loyihaning server maxfiy sozlamalariga (Secrets) bot tokenini{' '}
                          <span className="font-mono text-[#f5efe6]">TELEGRAM_BOT_TOKEN</span> nomi
                          bilan kiriting — bot avtomatik ishga tushadi va kalitlarni yubora boshlaydi.
                        </li>
                      </ol>
                    </div>
                  )}
                </section>
              )}

              {page === 'admin-owner' && isOwner && effectiveTab === 'users' && (
                <section>
                  <h2 className="text-lg font-semibold text-white">Foydalanuvchilar va rollar</h2>
                  <div className="mt-4 overflow-x-auto border-y border-white/10">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-white/10 text-zinc-400">
                          <th className="py-3 pr-4 font-medium">Ism</th>
                          <th className="py-3 pr-4 font-medium">Email</th>
                          <th className="py-3 pr-4 font-medium">Telegram</th>
                          <th className="py-3 pr-4 font-medium">Rol</th>
                          <th className="py-3 pr-4 font-medium">Sana</th>
                          <th className="py-3 text-right font-medium">Boshqaruv</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/10">
                        {filteredUsers.length === 0 ? (
                          <tr>
                            <td colSpan={6} className="py-6 text-zinc-500">
                              Mos foydalanuvchi topilmadi.
                            </td>
                          </tr>
                        ) : (
                          filteredUsers.map((u) => (
                            <tr key={u.id} className="hover:bg-white/[0.02]">
                              <td className="py-3.5 pr-4 text-zinc-100">{u.fullName}</td>
                              <td className="py-3.5 pr-4 font-mono text-zinc-300">{u.email}</td>
                              <td className="py-3.5 pr-4 font-mono text-zinc-400">
                                {u.telegramLinked ? (
                                  <span className="text-emerald-400">
                                    {u.telegramUsername ? `@${u.telegramUsername}` : 'Ulangan'}
                                  </span>
                                ) : (
                                  '—'
                                )}
                              </td>
                              <td className="py-3.5 pr-4 text-zinc-300">
                                {ROLE_LABELS[u.role] || u.role}
                              </td>
                              <td className="py-3.5 pr-4 font-mono tabular-nums text-zinc-400">
                                {formatIsoDate(u.createdAt)}
                              </td>
                              <td className="py-3.5 text-right whitespace-nowrap">
                                {u.role === 'owner' ? (
                                  <span className="text-zinc-500">Asosiy egasi</span>
                                ) : confirmRoleUserId === u.id ? (
                                  <span className="inline-flex items-center gap-2">
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={() =>
                                        void handleOwnerSetRole(
                                          u.id,
                                          u.role === 'staff' ? 'customer' : 'staff',
                                        )
                                      }
                                      className="font-semibold text-[#f5efe6] hover:text-white"
                                    >
                                      Tasdiqlash
                                    </button>
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={() => setConfirmRoleUserId(null)}
                                      className="text-zinc-400 hover:text-zinc-200"
                                    >
                                      Yo‘q
                                    </button>
                                  </span>
                                ) : u.role === 'staff' ? (
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => setConfirmRoleUserId(u.id)}
                                    className="text-zinc-300 hover:text-white"
                                  >
                                    Xodimlikdan olish
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => setConfirmRoleUserId(u.id)}
                                    className="text-[#f5efe6] hover:text-white"
                                  >
                                    Xodim qilish
                                  </button>
                                )}
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}

              {page === 'admin-owner' && isOwner && effectiveTab === 'releases' && (
                <div className="space-y-8">
                  <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-[#f5efe6]/25 bg-[#121419] p-5">
                    <div className="max-w-2xl space-y-1.5">
                      <h3 className="text-sm font-semibold text-white">
                        1-qadam: Butun loyihani yoki desktop yig‘uvchini yuklab oling (.zip)
                      </h3>
                      <p className="text-xs leading-relaxed text-zinc-400">
                        To‘liq arxivda veb-platforma, admin panel, Telegram bot, GitHub Actions
                        (<span className="font-mono text-zinc-200">build-windows-exe.yml</span>)
                        hamda Minimal Cinema Stage Windows desktop ilovasi (<span className="font-mono text-zinc-200">studio-AI</span>)
                        to‘liq jamlangan. Windows 11 da <span className="font-mono text-zinc-200">studio-AI\installer\BUILD_EXE.bat</span>{' '}
                        orqali tayyor <span className="font-mono text-zinc-200">.exe</span> yig‘ishingiz mumkin.
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2.5">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleOwnerDownloadSourceBundle('full')}
                        className="inline-flex items-center gap-2 rounded-lg bg-[#f5efe6] px-4 py-2.5 text-xs font-semibold text-[#0b0c0e] transition-colors hover:bg-white disabled:opacity-60 whitespace-nowrap"
                      >
                        <Download className="h-3.5 w-3.5" />
                        To‘liq loyiha (.zip)
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleOwnerDownloadSourceBundle('desktop')}
                        className="inline-flex items-center gap-2 rounded-lg border border-white/15 px-4 py-2.5 text-xs font-medium text-zinc-200 transition-colors hover:border-[#f5efe6] hover:text-white disabled:opacity-60 whitespace-nowrap"
                      >
                        <Download className="h-3.5 w-3.5" />
                        Faqat Desktop (.zip)
                      </button>
                    </div>
                  </div>

                <section className="grid gap-10 lg:grid-cols-12">
                  <div className="lg:col-span-6 space-y-5">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <h2 className="text-lg font-semibold text-white">
                        Windows .exe o‘rnatuvchi yuklash
                      </h2>
                      <div className="flex rounded-lg border border-white/10 bg-[#121419] p-0.5 text-xs">
                        <button
                          type="button"
                          onClick={() => setRelMode('upload')}
                          className={`rounded-md px-3 py-1 font-medium ${
                            relMode === 'upload'
                              ? 'bg-[#f5efe6] text-[#0b0c0e]'
                              : 'text-zinc-400 hover:text-zinc-100'
                          }`}
                        >
                          .exe fayl
                        </button>
                        <button
                          type="button"
                          onClick={() => setRelMode('url')}
                          className={`rounded-md px-3 py-1 font-medium ${
                            relMode === 'url'
                              ? 'bg-[#f5efe6] text-[#0b0c0e]'
                              : 'text-zinc-400 hover:text-zinc-100'
                          }`}
                        >
                          HTTPS havola
                        </button>
                      </div>
                    </div>

                    {relMode === 'upload' ? (
                      <form onSubmit={handleOwnerUploadExe} className="space-y-3">
                        <div className="grid grid-cols-2 gap-3">
                          <div>
                            <label htmlFor="rel-ch-up" className="block text-xs text-zinc-400">
                              Kanal
                            </label>
                            <select
                              id="rel-ch-up"
                              value={relChannel}
                              onChange={(e) =>
                                setRelChannel(e.target.value === 'beta' ? 'beta' : 'stable')
                              }
                              className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#121419] px-3 py-2 text-sm text-zinc-100"
                            >
                              <option value="stable">Barqaror</option>
                              <option value="beta">Beta</option>
                            </select>
                          </div>
                          <div>
                            <label htmlFor="rel-ver-up" className="block text-xs text-zinc-400">
                              Versiya
                            </label>
                            <input
                              id="rel-ver-up"
                              type="text"
                              required
                              placeholder="1.0.0"
                              value={relVersion}
                              onChange={(e) => setRelVersion(e.target.value)}
                              className="mt-1.5 w-full rounded-lg border border-white/10 bg-[#121419] px-3 py-2 font-mono text-sm text-zinc-100"
                            />
                          </div>
                        </div>

                        <label className="flex cursor-pointer flex-col items-start gap-1.5 rounded-xl border border-dashed border-white/20 bg-[#121419] px-4 py-5 transition-colors hover:border-[#f5efe6]">
                          <span className="inline-flex items-center gap-2 text-sm font-medium text-zinc-100">
                            <Upload className="h-4 w-4 text-[#f5efe6]" />
                            {relFile ? relFile.name : 'StudioAI-Setup-1.0.0-win64.exe faylini tanlang'}
                          </span>
                          <span className="text-xs text-zinc-500">
                            {relFile
                              ? `Hajmi: ${(relFile.size / 1048576).toFixed(1)} MB · SHA-256 avtomatik hisoblanadi`
                              : 'Server 350 MB gacha bo‘lgan haqiqiy Windows .exe faylni qabul qiladi va SHA-256 imzosini tekshiradi.'}
                          </span>
                          <input
                            type="file"
                            accept=".exe"
                            className="sr-only"
                            onChange={(e) => {
                              const picked = e.target.files?.[0] ?? null;
                              setRelFile(picked);
                              if (picked) {
                                const verMatch = /(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)/.exec(
                                  picked.name,
                                );
                                if (verMatch) setRelVersion(verMatch[1]);
                              }
                            }}
                          />
                        </label>

                        {relFile && relFile.size > 350 * 1024 * 1024 && (
                          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-500/45 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-200">
                            <span>
                              Tanlangan fayl 350 MB limitidan katta ({(relFile.size / 1048576).toFixed(1)}{' '}
                              MB). Uni GitHub Releases’ga joylab HTTPS havola orqali chiqaring.
                            </span>
                            <button
                              type="button"
                              onClick={() => setRelMode('url')}
                              className="rounded-md bg-[#f5efe6] px-3 py-1 font-semibold text-[#0b0c0e] hover:bg-white whitespace-nowrap"
                            >
                              HTTPS havola bo‘limiga o‘tish
                            </button>
                          </div>
                        )}

                        {uploadProgress !== null && (
                          <div className="space-y-1.5">
                            <div className="flex justify-between font-mono text-xs tabular-nums text-zinc-400">
                              <span>Yuklanmoqda...</span>
                              <span>{uploadProgress}%</span>
                            </div>
                            <progress
                              value={uploadProgress}
                              max={100}
                              aria-label="Yuklash jarayoni"
                              className="block h-1.5 w-full appearance-none bg-zinc-800 accent-[#f5efe6] [&::-moz-progress-bar]:bg-[#f5efe6] [&::-webkit-progress-bar]:bg-zinc-800 [&::-webkit-progress-value]:bg-[#f5efe6]"
                            />
                          </div>
                        )}

                        <button
                          type="submit"
                          disabled={busy || !relFile || relFile.size > 350 * 1024 * 1024}
                          className="inline-flex items-center gap-2 rounded-lg bg-[#f5efe6] px-5 py-2.5 text-sm font-semibold text-[#0b0c0e] hover:bg-white disabled:opacity-50"
                        >
                          {busy && uploadProgress !== null && (
                            <Loader2 className="h-4 w-4 animate-spin" />
                          )}
                          .exe faylni yuklash va chiqarish
                        </button>
                      </form>
                    ) : (
                      <form onSubmit={handleOwnerPublishRelease} className="space-y-3">
                        <div className="grid grid-cols-3 gap-3">
                          <select
                            value={relChannel}
                            onChange={(e) =>
                              setRelChannel(e.target.value === 'beta' ? 'beta' : 'stable')
                            }
                            className="rounded-lg border border-white/10 bg-[#121419] px-3 py-2 text-sm text-zinc-100"
                          >
                            <option value="stable">Barqaror</option>
                            <option value="beta">Beta</option>
                          </select>
                          <input
                            type="text"
                            required
                            placeholder="1.0.0"
                            value={relVersion}
                            onChange={(e) => setRelVersion(e.target.value)}
                            className="rounded-lg border border-white/10 bg-[#121419] px-3 py-2 font-mono text-sm text-zinc-100"
                          />
                          <input
                            type="number"
                            min={0}
                            step="0.1"
                            placeholder="Hajmi (MB)"
                            value={relSizeMb}
                            onChange={(e) => setRelSizeMb(e.target.value)}
                            className="rounded-lg border border-white/10 bg-[#121419] px-3 py-2 font-mono text-sm text-zinc-100"
                          />
                        </div>
                        <input
                          type="url"
                          required
                          placeholder="https://github.com/.../StudioAI-Setup-1.0.0-win64.exe"
                          value={relUrl}
                          onChange={(e) => setRelUrl(e.target.value)}
                          className="w-full rounded-lg border border-white/10 bg-[#121419] px-3 py-2 font-mono text-xs text-zinc-100"
                        />
                        <input
                          type="text"
                          required
                          minLength={64}
                          maxLength={64}
                          placeholder="SHA-256 (64 ta belgi)"
                          value={relSha256}
                          onChange={(e) => setRelSha256(e.target.value)}
                          className="w-full rounded-lg border border-white/10 bg-[#121419] px-3 py-2 font-mono text-xs text-zinc-100"
                        />
                        <button
                          type="submit"
                          disabled={busy}
                          className="rounded-lg bg-[#f5efe6] px-5 py-2.5 text-sm font-semibold text-[#0b0c0e] hover:bg-white disabled:opacity-60"
                        >
                          Havolani e’lon qilish
                        </button>
                      </form>
                    )}
                  </div>

                  <div className="lg:col-span-6">
                    <h3 className="text-base font-semibold text-white">E’lon qilingan relizlar</h3>
                    <div className="mt-4 divide-y divide-white/10 border-y border-white/10 text-xs">
                      {(adminData?.releases ?? []).length === 0 ? (
                        <p className="py-6 text-zinc-500">Hali .exe reliz yuklanmagan.</p>
                      ) : (
                        (adminData?.releases ?? []).map((rel) => (
                          <div
                            key={rel.id}
                            className="flex flex-wrap items-center justify-between gap-3 py-3.5"
                          >
                            <div>
                              <span className="font-mono font-medium text-zinc-100">
                                v{rel.version}
                              </span>
                              <span className="ml-2 text-zinc-400">
                                {rel.channel === 'beta' ? 'Beta' : 'Barqaror'}
                              </span>
                              {rel.sizeBytes > 0 && (
                                <span className="ml-2 font-mono tabular-nums text-zinc-500">
                                  {(rel.sizeBytes / 1048576).toFixed(1)} MB
                                </span>
                              )}
                              <span className="ml-2 font-mono tabular-nums text-zinc-500">
                                {formatIsoDate(rel.publishedAt)}
                              </span>
                            </div>
                            <div className="flex items-center gap-3">
                              <a
                                href={getSafeAdminDownloadHref(rel.downloadUrl)}
                                download
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-[#f5efe6] hover:text-white"
                              >
                                <Download className="h-3.5 w-3.5" />
                                Yuklash
                              </a>
                              {confirmDeleteRelId === rel.id ? (
                                <span className="inline-flex items-center gap-2">
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => void handleOwnerDeleteRelease(rel.id)}
                                    className="font-semibold text-red-400 hover:text-red-300"
                                  >
                                    Tasdiqlash
                                  </button>
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => setConfirmDeleteRelId(null)}
                                    className="text-zinc-400 hover:text-zinc-200"
                                  >
                                    Bekor
                                  </button>
                                </span>
                              ) : (
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() => setConfirmDeleteRelId(rel.id)}
                                  className="inline-flex items-center gap-1 text-zinc-400 hover:text-red-400"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                  O‘chirish
                                </button>
                              )}
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  </div>
                </section>
                </div>
              )}

              {page === 'admin-owner' && isOwner && effectiveTab === 'audit' && (
                <section>
                  <h2 className="text-lg font-semibold text-white">So‘nggi amallar jurnali</h2>
                  <div className="mt-4 divide-y divide-white/10 border-y border-white/10 text-xs">
                    {filteredAudit.length === 0 ? (
                      <p className="py-6 text-zinc-500">Mos amal qayd etilmagan.</p>
                    ) : (
                      filteredAudit.map((ev) => (
                        <div key={ev.id} className="flex items-baseline justify-between gap-3 py-3">
                          <div className="min-w-0">
                            <span className="text-zinc-100">
                              {AUDIT_ACTION_LABELS[ev.action] || ev.action}
                            </span>
                            <span className="ml-2 font-mono text-zinc-500">{ev.actorEmail}</span>
                          </div>
                          <span className="shrink-0 font-mono tabular-nums text-zinc-500">
                            {formatIsoDate(ev.createdAt)}
                          </span>
                        </div>
                      ))
                    )}
                  </div>
                </section>
              )}
            </div>
          );
        })()
      )}
    </div>
  );
}
