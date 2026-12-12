import crypto from 'node:crypto';
import {
  consumeTelegramLinkToken,
  getLatestRelease,
  getTelegramLinkByChatId,
  getUserDashboardState,
  recordTelegramKeyDeliveryAudit,
  unlinkTelegramByChatId,
  userRotateOwnSubscriptionKey,
} from '../src/db/studioStore.ts';

interface TelegramUser {
  id: number;
  is_bot?: boolean;
  first_name?: string;
  username?: string;
}

interface TelegramChat {
  id: number;
  type: 'private' | 'group' | 'supergroup' | 'channel';
  username?: string;
  first_name?: string;
}

interface TelegramMessage {
  message_id: number;
  from?: TelegramUser;
  chat: TelegramChat;
  text?: string;
}

interface TelegramCallbackQuery {
  id: string;
  from: TelegramUser;
  message?: TelegramMessage;
  data?: string;
}

export interface TelegramUpdate {
  update_id: number;
  message?: TelegramMessage;
  callback_query?: TelegramCallbackQuery;
}

interface TelegramBotProfile {
  id: number;
  username: string;
  firstName: string;
}

interface TelegramWebhookInfo {
  url: string;
  pending_update_count: number;
  last_error_message?: string;
  last_error_date?: number;
}

const TELEGRAM_API_BASE = 'https://api.telegram.org';
const PLAN_LABELS: Record<string, string> = {
  owner: 'Egasi (cheksiz boshqaruv)',
  yearly: 'Yillik obuna',
  monthly: 'Oylik obuna',
};

let cachedProfile: { tokenHash: string; fetchedAt: number; profile: TelegramBotProfile } | null =
  null;
let pollingTimer: ReturnType<typeof setTimeout> | null = null;
let pollingActive = false;
let pollingOffset = 0;
let lastPollError = '';
let cachedPublicBaseUrl = '';

const botActionBuckets = new Map<string, number[]>();

function allowBotRateLimit(key: string, maxRequests: number, windowMs: number): boolean {
  const now = Date.now();
  const cutoff = now - windowMs;
  if (botActionBuckets.size > 2000) {
    for (const [bucketKey, times] of botActionBuckets.entries()) {
      const fresh = times.filter((t) => t > cutoff);
      if (fresh.length === 0) botActionBuckets.delete(bucketKey);
      else botActionBuckets.set(bucketKey, fresh);
    }
  }
  const existing = (botActionBuckets.get(key) ?? []).filter((t) => t > cutoff);
  if (existing.length >= maxRequests) {
    botActionBuckets.set(key, existing);
    return false;
  }
  existing.push(now);
  botActionBuckets.set(key, existing);
  return true;
}

export function getTelegramBotToken(): string {
  return (process.env['TELEGRAM_BOT_TOKEN'] || '').trim();
}

export function getTelegramBotMode(): 'auto' | 'webhook' | 'polling' {
  const raw = (process.env['TELEGRAM_BOT_MODE'] || 'auto').trim().toLowerCase();
  if (raw === 'webhook' || raw === 'polling') return raw;
  return 'auto';
}

export function getTelegramWebhookSecret(): string {
  const explicit = (process.env['TELEGRAM_WEBHOOK_SECRET'] || '').trim();
  if (explicit) return explicit;
  const token = getTelegramBotToken();
  if (!token) return '';
  return crypto
    .createHmac('sha256', token)
    .update('studio-ai-telegram-webhook-v1', 'utf8')
    .digest('hex')
    .slice(0, 48);
}

export function verifyTelegramWebhookSecretHeader(headerVal: string | undefined): boolean {
  const expected = getTelegramWebhookSecret();
  const supplied = (headerVal || '').trim();
  if (!expected || !supplied) return false;
  const bufA = Buffer.from(expected, 'utf8');
  const bufB = Buffer.from(supplied, 'utf8');
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatUzUnixDate(sec: number): string {
  if (!sec) return '—';
  return new Date(sec * 1000).toLocaleDateString('uz-UZ', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

function resolvePublicSiteUrl(overrideUrl?: string): string {
  const candidate = (
    overrideUrl ||
    cachedPublicBaseUrl ||
    process.env['APP_URL'] ||
    ''
  )
    .trim()
    .replace(/\/+$/, '');
  if (candidate.startsWith('https://')) {
    try {
      return new URL(candidate).origin;
    } catch {
      return '';
    }
  }
  return '';
}

async function callTelegramApi<T>(
  method: string,
  payload?: Record<string, unknown>,
  timeoutMs = 15_000,
): Promise<T> {
  const token = getTelegramBotToken();
  if (!token) {
    throw new Error('TELEGRAM_BOT_TOKEN server sozlamalariga kiritilmagan.');
  }
  const resp = await fetch(`${TELEGRAM_API_BASE}/bot${token}/${method}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload ?? {}),
    signal: AbortSignal.timeout(timeoutMs),
  });
  const data = (await resp.json().catch(() => ({}))) as {
    ok?: boolean;
    result?: T;
    description?: string;
    error_code?: number;
  };
  if (!resp.ok || !data.ok) {
    const err = new Error(data.description || `Telegram API xatosi (${resp.status})`);
    (err as { statusCode?: number }).statusCode = data.error_code ?? resp.status;
    throw err;
  }
  return data.result as T;
}

export async function resolveTelegramBotProfile(forceRefresh = false): Promise<{
  configured: boolean;
  botUsername: string | null;
  botName: string | null;
  botUrl: string | null;
}> {
  const token = getTelegramBotToken();
  const envUsername = (process.env['TELEGRAM_BOT_USERNAME'] || '')
    .trim()
    .replace(/^@/, '');
  if (!token) {
    return {
      configured: false,
      botUsername: envUsername || null,
      botName: null,
      botUrl: envUsername ? `https://t.me/${envUsername}` : null,
    };
  }

  const tokenHash = crypto.createHash('sha256').update(token, 'utf8').digest('hex');
  if (
    !forceRefresh &&
    cachedProfile &&
    cachedProfile.tokenHash === tokenHash &&
    Date.now() - cachedProfile.fetchedAt < 10 * 60 * 1000
  ) {
    return {
      configured: true,
      botUsername: cachedProfile.profile.username,
      botName: cachedProfile.profile.firstName,
      botUrl: `https://t.me/${cachedProfile.profile.username}`,
    };
  }

  try {
    const me = await callTelegramApi<TelegramUser>('getMe', {}, 8_000);
    const username = (me.username || envUsername || '').trim();
    const firstName = (me.first_name || 'Studio AI Bot').trim();
    if (username) {
      cachedProfile = {
        tokenHash,
        fetchedAt: Date.now(),
        profile: { id: me.id, username, firstName },
      };
    }
    return {
      configured: true,
      botUsername: username || null,
      botName: firstName,
      botUrl: username ? `https://t.me/${username}` : null,
    };
  } catch {
    return {
      configured: true,
      botUsername: envUsername || null,
      botName: null,
      botUrl: envUsername ? `https://t.me/${envUsername}` : null,
    };
  }
}

export async function syncTelegramBotCommands(): Promise<void> {
  await callTelegramApi('setMyCommands', {
    commands: [
      { command: 'start', description: 'Botni boshlash va hisobni ulash' },
      { command: 'status', description: 'Obuna, slot va AI kredit holati' },
      { command: 'key', description: 'Yangi desktop aktivatsiya kaliti olish' },
      { command: 'download', description: 'Windows (.exe) o‘rnatuvchini yuklash' },
      { command: 'plans', description: 'Tariflar va funksiyalar haqida' },
      { command: 'help', description: 'Yordam va buyruqlar ro‘yxati' },
      { command: 'unlink', description: 'Telegram hisobni uzish' },
    ],
  });
}

async function sendTelegramMessage(params: {
  chatId: string | number;
  text: string;
  inlineKeyboard?: Array<Array<{ text: string; callback_data?: string; url?: string }>>;
}): Promise<void> {
  await callTelegramApi('sendMessage', {
    chat_id: String(params.chatId),
    text: params.text,
    parse_mode: 'HTML',
    disable_web_page_preview: true,
    reply_markup: params.inlineKeyboard
      ? { inline_keyboard: params.inlineKeyboard }
      : undefined,
  });
}

async function answerCallback(callbackQueryId: string, text?: string): Promise<void> {
  try {
    await callTelegramApi('answerCallbackQuery', {
      callback_query_id: callbackQueryId,
      text,
    });
  } catch {
    // Ignore expired callback query timeouts.
  }
}

export async function sendTelegramActivationKey(params: {
  chatId: string;
  email: string;
  fullName: string;
  plan: string;
  activationKey: string;
  maxDevices: number;
  maxSlots: number;
  aiCreditsRemaining: number;
  expiresAt: number;
  reason: 'created' | 'rotated' | 'self_service';
  publicBaseUrl?: string;
}): Promise<void> {
  const siteUrl = resolvePublicSiteUrl(params.publicBaseUrl);
  const title =
    params.reason === 'created'
      ? '🎉 <b>Studio AI 1.0 — Yangi obuna faollashtirildi</b>'
      : '🔑 <b>Studio AI 1.0 — Yangi desktop aktivatsiya kaliti</b>';

  const note =
    params.reason === 'created'
      ? 'Administrator tomonidan hisobingizga yangi obuna rasmiylashtirildi.'
      : 'Yangi bir martalik aktivatsiya kaliti yaratildi (avvalgi ishlatilmagan kalit bekor qilindi, ulangan qurilmalar faol qoladi).';

  const lines = [
    title,
    '',
    note,
    '',
    `👤 <b>Hisob:</b> ${escapeHtml(params.fullName)} (${escapeHtml(params.email)})`,
    `📦 <b>Tarif:</b> ${escapeHtml(PLAN_LABELS[params.plan] || params.plan)}`,
    `🧩 <b>Modullar / Qurilmalar:</b> ${params.maxSlots} slot · ${params.maxDevices} ta kompyuter`,
    `⚡ <b>AI kreditlar:</b> ${params.aiCreditsRemaining.toLocaleString('uz-UZ')}`,
    `📅 <b>Amal qilish muddati:</b> ${escapeHtml(formatUzUnixDate(params.expiresAt))}`,
    '',
    '<b>Aktivatsiya kalitingiz (nusxalash uchun bosing):</b>',
    `<code>${escapeHtml(params.activationKey)}</code>`,
    '',
    '<b>Qanday ulash kerak:</b>',
    '1. Windows’da <b>Studio AI</b> dasturini oching.',
    '2. <b>Bulut litsenziyasi</b> bo‘limiga email va yuqoridagi kalitni kiriting.',
    '3. Yoki saytdagi Litsenziyalar bo‘limida Qurilma ID bilan faollashtiring.',
  ];

  const buttons: Array<Array<{ text: string; url?: string; callback_data?: string }>> = [];
  if (siteUrl) {
    buttons.push([
      { text: '🌐 Litsenziyalar kabineti', url: `${siteUrl}/#/licenses` },
      { text: '⬇️ Windows .exe', url: `${siteUrl}/#/downloads` },
    ]);
  }
  buttons.push([{ text: '📊 Obuna holatim', callback_data: 'status' }]);

  await sendTelegramMessage({
    chatId: params.chatId,
    text: lines.join('\n'),
    inlineKeyboard: buttons,
  });
}

function buildLinkedMenuKeyboard(siteUrl: string) {
  const rows: Array<Array<{ text: string; callback_data?: string; url?: string }>> = [
    [
      { text: '📊 Obuna holati', callback_data: 'status' },
      { text: '🔑 Yangi kalit olish', callback_data: 'key_prompt' },
    ],
    [
      { text: '⬇️ Windows .exe', callback_data: 'download' },
      { text: '📋 Tariflar', callback_data: 'plans' },
    ],
  ];
  if (siteUrl) {
    rows.push([{ text: '🌐 Saytdagi kabinet', url: `${siteUrl}/#/cabinet` }]);
  }
  return rows;
}

function buildGuestMenuKeyboard(siteUrl: string) {
  const rows: Array<Array<{ text: string; callback_data?: string; url?: string }>> = [
    [
      { text: '⬇️ Windows .exe', callback_data: 'download' },
      { text: '📋 Tariflar', callback_data: 'plans' },
    ],
    [{ text: '❓ Qanday ulanaman?', callback_data: 'help' }],
  ];
  if (siteUrl) {
    rows.push([{ text: '🔗 Saytda hisobni ulash', url: `${siteUrl}/#/licenses` }]);
  }
  return rows;
}

async function sendStatusReply(chatId: string, linked: NonNullable<Awaited<ReturnType<typeof getTelegramLinkByChatId>>>) {
  const siteUrl = resolvePublicSiteUrl();
  const dash = await getUserDashboardState(linked.userId);
  const sub = dash.subscription;
  const trial = dash.trial;
  const activeDevices = dash.devices.filter((d) => d.status === 'active').length;

  const lines = [
    '📊 <b>Studio AI — Hisob holati</b>',
    '',
    `👤 <b>Foydalanuvchi:</b> ${escapeHtml(linked.fullName)} (${escapeHtml(linked.email)})`,
  ];

  if (sub) {
    const statusLabel =
      sub.status === 'active'
        ? 'Faol'
        : sub.status === 'revoked'
          ? 'Bekor qilingan'
          : 'Muddati tugagan';
    lines.push(
      `📦 <b>Obuna:</b> ${escapeHtml(PLAN_LABELS[sub.plan] || sub.plan)} · <b>${statusLabel}</b>`,
      `🧩 <b>Faol funksiyalar:</b> ${sub.selectedFeatures.length} / ${sub.maxSlots} slot`,
      `💻 <b>Ulangan kompyuterlar:</b> ${activeDevices} / ${sub.maxDevices}`,
      `⚡ <b>Qolgan AI kreditlar:</b> ${sub.aiCreditsRemaining.toLocaleString('uz-UZ')}`,
      `📅 <b>Tugash sanasi:</b> ${escapeHtml(formatUzUnixDate(sub.expiresAt))}`,
    );
  } else if (trial) {
    lines.push(
      '🎁 <b>Tarif:</b> 3 kunlik bepul sinov',
      `💻 <b>Qurilma ID:</b> <code>${escapeHtml(trial.deviceId)}</code>`,
      `📅 <b>Tugash sanasi:</b> ${escapeHtml(formatUzUnixDate(trial.expiresAt))}`,
    );
  } else {
    lines.push(
      '📦 <b>Obuna:</b> Hozircha faol obuna yo‘q.',
      'Saytdan 3 kunlik bepul sinov olishingiz yoki administratorga murojaat qilishingiz mumkin.',
    );
  }

  await sendTelegramMessage({
    chatId,
    text: lines.join('\n'),
    inlineKeyboard: buildLinkedMenuKeyboard(siteUrl),
  });
}

async function sendDownloadReply(chatId: string) {
  const siteUrl = resolvePublicSiteUrl();
  const rel = await getLatestRelease('stable');
  const lines = ['⬇️ <b>Studio AI Desktop (Windows 64-bit)</b>', ''];
  if (rel) {
    const sizeText = rel.sizeBytes > 0 ? `${(rel.sizeBytes / 1048576).toFixed(1)} MB` : 'Tayyor';
    const fullUrl =
      rel.downloadUrl.startsWith('https://')
        ? rel.downloadUrl
        : siteUrl
          ? `${siteUrl}${rel.downloadUrl}`
          : rel.downloadUrl;
    lines.push(
      `📌 <b>Versiya:</b> v${escapeHtml(rel.version)} (Barqaror)`,
      `💾 <b>Hajmi:</b> ${escapeHtml(sizeText)}`,
      `🔐 <b>SHA-256:</b> <code>${escapeHtml(rel.sha256)}</code>`,
      '',
      siteUrl
        ? `Yuklab olish sahifasi: ${escapeHtml(siteUrl)}/#/downloads`
        : 'Saytdagi Yuklab olish bo‘limidan .exe faylni oling.',
    );
    const buttons: Array<Array<{ text: string; url?: string; callback_data?: string }>> = [];
    if (fullUrl.startsWith('https://')) {
      buttons.push([{ text: '⬇️ .exe faylni yuklab olish', url: fullUrl }]);
    }
    if (siteUrl) {
      buttons.push([{ text: '🌐 Yuklab olish sahifasi', url: `${siteUrl}/#/downloads` }]);
    }
    await sendTelegramMessage({
      chatId,
      text: lines.join('\n'),
      inlineKeyboard: buttons.length > 0 ? buttons : undefined,
    });
    return;
  }

  lines.push(
    'Yangi Windows .exe o‘rnatuvchi hali e’lon qilinmagan.',
    siteUrl ? `Tekshirish: ${escapeHtml(siteUrl)}/#/downloads` : '',
  );
  await sendTelegramMessage({
    chatId,
    text: lines.filter(Boolean).join('\n'),
    inlineKeyboard: siteUrl
      ? [[{ text: '🌐 Yuklab olish sahifasi', url: `${siteUrl}/#/downloads` }]]
      : undefined,
  });
}

async function sendPlansReply(chatId: string) {
  const siteUrl = resolvePublicSiteUrl();
  const lines = [
    '📋 <b>Studio AI 1.0 — Tarif va imkoniyatlar</b>',
    '',
    '• <b>3 kunlik bepul sinov ($0):</b> 3 ta modul va 10 AI kredit.',
    '• <b>Oylik obuna ($5/oy dan):</b> 3–12 ta modul, 60+ AI kredit.',
    '• <b>Yillik obuna ($19/yil dan):</b> 3–12 ta modul, 200+ AI kredit, kreditlar keyingi davrga o‘tadi (carry-over).',
    '',
    'ℹ️ <i>Onlayn to‘lovlar vaqtinchalik to‘xtatilgan. Obuna va kalitlar admin orqali rasmiylashtirilib ushbu Telegram bot orqali yuboriladi.</i>',
    '',
    '📩 Aloqa: karimov.video.edit@gmail.com',
  ];
  await sendTelegramMessage({
    chatId,
    text: lines.join('\n'),
    inlineKeyboard: siteUrl
      ? [[{ text: '🌐 Tariflar sahifasi', url: `${siteUrl}/#/pricing` }]]
      : undefined,
  });
}

async function sendHelpReply(chatId: string, isLinked: boolean) {
  const siteUrl = resolvePublicSiteUrl();
  const lines = [
    '🎬 <b>Studio AI 1.0 — Telegram bot</b>',
    '',
    '<b>Buyruqlar:</b>',
    '/start — Botni ishga tushirish',
    '/status — Obuna va AI kredit holatini tekshirish',
    '/key — Yangi desktop aktivatsiya kalitini olish',
    '/download — Windows (.exe) o‘rnatuvchini yuklash',
    '/plans — Tariflar haqida ma’lumot',
    '/unlink — Hisobni Telegramdan uzish',
    '',
    isLinked
      ? '✅ Hisobingiz ulangan. Admin yangi obuna yaratganda kalit avtomatik shu chatga keladi.'
      : '🔗 Hisobingizni ulash uchun saytdagi Kabinet → Litsenziyalar bo‘limidan «Telegram botni ulash» tugmasini bosing.',
  ];
  await sendTelegramMessage({
    chatId,
    text: lines.join('\n'),
    inlineKeyboard: isLinked ? buildLinkedMenuKeyboard(siteUrl) : buildGuestMenuKeyboard(siteUrl),
  });
}

async function handleKeyPrompt(chatId: string) {
  const linked = await getTelegramLinkByChatId(chatId);
  if (!linked) {
    await sendHelpReply(chatId, false);
    return;
  }
  const dash = await getUserDashboardState(linked.userId);
  const nowSec = Math.floor(Date.now() / 1000);
  if (!dash.subscription || dash.subscription.status !== 'active' || dash.subscription.expiresAt <= nowSec) {
    await sendTelegramMessage({
      chatId,
      text:
        '⚠️ Sizda hozircha faol obuna mavjud emas.\n\n' +
        'Avval saytdan 3 kunlik sinov oling yoki karimov.video.edit@gmail.com orqali obuna rasmiylashtiring.',
    });
    return;
  }

  await sendTelegramMessage({
    chatId,
    text:
      '🔑 <b>Yangi desktop aktivatsiya kalitini yaratish</b>\n\n' +
      'Tasdiqlasangiz, yangi bir martalik <code>KP-...</code> kalit yaratilib shu yerga yuboriladi. ' +
      'Eski ishlatilmagan kalit bekor qilinadi, ulangan kompyuterlaringiz esa faol qoladi.',
    inlineKeyboard: [
      [{ text: '🔄 Ha, yangi kalit yaratib yuborish', callback_data: 'key_confirm' }],
      [{ text: '📊 Holatni ko‘rish', callback_data: 'status' }],
    ],
  });
}

async function handleKeyConfirm(chatId: string) {
  if (!allowBotRateLimit(`tg-rotate:${chatId}`, 4, 15 * 60 * 1000)) {
    await sendTelegramMessage({
      chatId,
      text: '⏳ Juda ko‘p kalit so‘rovi yuborildi. 15 daqiqadan so‘ng qayta urinib ko‘ring.',
    });
    return;
  }
  const linked = await getTelegramLinkByChatId(chatId);
  if (!linked) {
    await sendHelpReply(chatId, false);
    return;
  }
  try {
    const rotated = await userRotateOwnSubscriptionKey(linked.userId, linked.email);
    await sendTelegramActivationKey({
      chatId,
      email: linked.email,
      fullName: linked.fullName,
      plan: rotated.plan,
      activationKey: rotated.activationKey,
      maxDevices: rotated.maxDevices,
      maxSlots: rotated.maxSlots,
      aiCreditsRemaining: rotated.aiCreditsRemaining,
      expiresAt: rotated.expiresAt,
      reason: 'self_service',
    });
    await recordTelegramKeyDeliveryAudit({
      actorUserId: linked.userId,
      actorEmail: linked.email,
      subscriptionId: rotated.subscriptionId,
      recipientEmail: linked.email,
      telegramUsername: linked.telegramUsername,
    });
  } catch (err) {
    await sendTelegramMessage({
      chatId,
      text: `⚠️ ${escapeHtml(err instanceof Error ? err.message : 'Kalit yaratib bo‘lmadi.')}`,
    });
  }
}

export async function processTelegramUpdate(update: TelegramUpdate): Promise<void> {
  if (update.callback_query) {
    const cq = update.callback_query;
    const chatId = cq.message?.chat.id ? String(cq.message.chat.id) : '';
    const action = (cq.data || '').trim();
    if (!chatId || cq.message?.chat.type !== 'private') {
      await answerCallback(cq.id, 'Faqat shaxsiy chatda ishlaydi.');
      return;
    }
    if (action === 'status') {
      await answerCallback(cq.id);
      const linked = await getTelegramLinkByChatId(chatId);
      if (linked) await sendStatusReply(chatId, linked);
      else await sendHelpReply(chatId, false);
      return;
    }
    if (action === 'key_prompt') {
      await answerCallback(cq.id);
      await handleKeyPrompt(chatId);
      return;
    }
    if (action === 'key_confirm') {
      await answerCallback(cq.id, 'Kalit tayyorlanmoqda...');
      await handleKeyConfirm(chatId);
      return;
    }
    if (action === 'download') {
      await answerCallback(cq.id);
      await sendDownloadReply(chatId);
      return;
    }
    if (action === 'plans') {
      await answerCallback(cq.id);
      await sendPlansReply(chatId);
      return;
    }
    if (action === 'help') {
      await answerCallback(cq.id);
      const linked = await getTelegramLinkByChatId(chatId);
      await sendHelpReply(chatId, Boolean(linked));
      return;
    }
    await answerCallback(cq.id);
    return;
  }

  const msg = update.message;
  if (!msg || !msg.text) return;
  const chatId = String(msg.chat.id);
  if (msg.chat.type !== 'private') {
    await sendTelegramMessage({
      chatId,
      text: 'Iltimos, Studio AI botiga shaxsiy xabar (DM) orqali yozing — aktivatsiya kalitlari xavfsizlik uchun guruhlarga yuborilmaydi.',
    });
    return;
  }

  const text = msg.text.trim();
  const [rawCmd, ...restParts] = text.split(/\s+/);
  const cmd = rawCmd.toLowerCase().split('@')[0];
  const arg = restParts.join(' ').trim();
  const siteUrl = resolvePublicSiteUrl();

  if (cmd === '/start') {
    if (arg) {
      const consumed = await consumeTelegramLinkToken({
        token: arg,
        chatId,
        username: msg.from?.username || '',
        firstName: msg.from?.first_name || msg.chat.first_name || '',
      });
      if (!consumed.ok) {
        const reasonMsg =
          consumed.reason === 'expired'
            ? '⏳ Ulash kodining muddati tugagan (15 daqiqa). Saytdagi Litsenziyalar bo‘limidan yangi kod oling.'
            : consumed.reason === 'used'
              ? '⚠️ Bu ulash kodi avval ishlatilgan. Yangi kod oling.'
              : '❌ Ulash kodi noto‘g‘ri. Saytdagi Kabinet → Litsenziyalar bo‘limidan «Telegram botni ulash» tugmasini bosing.';
        await sendTelegramMessage({
          chatId,
          text: reasonMsg,
          inlineKeyboard: buildGuestMenuKeyboard(siteUrl),
        });
        return;
      }

      const accText = consumed.account
        ? `${escapeHtml(consumed.account.fullName)} (${escapeHtml(consumed.account.email)})`
        : 'Studio AI hisobingiz';
      await sendTelegramMessage({
        chatId,
        text:
          `✅ <b>Telegram muvaffaqiyatli ulandi!</b>\n\n` +
          `👤 <b>Hisob:</b> ${accText}\n` +
          `Endi admin tomonidan berilgan yoki o‘zingiz yangilagan barcha aktivatsiya kalitlari bevosita shu chatga yuboriladi.`,
        inlineKeyboard: buildLinkedMenuKeyboard(siteUrl),
      });
      return;
    }

    const linked = await getTelegramLinkByChatId(chatId);
    if (linked) {
      await sendTelegramMessage({
        chatId,
        text:
          `👋 Xush kelibsiz, <b>${escapeHtml(linked.fullName)}</b>!\n\n` +
          `Sizning Studio AI hisobingiz (<code>${escapeHtml(linked.email)}</code>) ushbu botga ulangan.`,
        inlineKeyboard: buildLinkedMenuKeyboard(siteUrl),
      });
    } else {
      await sendTelegramMessage({
        chatId,
        text:
          '🎬 <b>Studio AI 1.0 — Karimov Production</b> rasmiy Telegram botiga xush kelibsiz!\n\n' +
          'Aktivatsiya kalitlarini shu yerdan olish va obuna holatini kuzatish uchun saytdagi Kabinet → Litsenziyalar bo‘limida «Telegram botni ulash» tugmasini bosing.',
        inlineKeyboard: buildGuestMenuKeyboard(siteUrl),
      });
    }
    return;
  }

  if (cmd === '/status') {
    const linked = await getTelegramLinkByChatId(chatId);
    if (!linked) {
      await sendHelpReply(chatId, false);
      return;
    }
    await sendStatusReply(chatId, linked);
    return;
  }

  if (cmd === '/key') {
    await handleKeyPrompt(chatId);
    return;
  }

  if (cmd === '/download') {
    await sendDownloadReply(chatId);
    return;
  }

  if (cmd === '/plans') {
    await sendPlansReply(chatId);
    return;
  }

  if (cmd === '/unlink') {
    const removed = await unlinkTelegramByChatId(chatId);
    await sendTelegramMessage({
      chatId,
      text: removed
        ? '🔓 Studio AI hisobingiz ushbu Telegram chatdan uzildi.'
        : 'ℹ️ Ushbu Telegram chat hech qanday Studio AI hisobiga ulanmagan.',
      inlineKeyboard: buildGuestMenuKeyboard(siteUrl),
    });
    return;
  }

  if (cmd === '/help') {
    const linked = await getTelegramLinkByChatId(chatId);
    await sendHelpReply(chatId, Boolean(linked));
    return;
  }

  // Fallback for plain text messages or manual STG-... token paste
  if (/^STG-[A-Z0-9]{6,20}$/i.test(text)) {
    const consumed = await consumeTelegramLinkToken({
      token: text,
      chatId,
      username: msg.from?.username || '',
      firstName: msg.from?.first_name || msg.chat.first_name || '',
    });
    if (consumed.ok) {
      await sendTelegramMessage({
        chatId,
        text: '✅ <b>Hisobingiz muvaffaqiyatli ulandi!</b> Endi aktivatsiya kalitlarini shu chatga yuborishingiz mumkin.',
        inlineKeyboard: buildLinkedMenuKeyboard(siteUrl),
      });
      return;
    }
  }

  const linked = await getTelegramLinkByChatId(chatId);
  await sendHelpReply(chatId, Boolean(linked));
}

export function stopTelegramPolling(): void {
  pollingActive = false;
  if (pollingTimer) {
    clearTimeout(pollingTimer);
    pollingTimer = null;
  }
}

async function runPollTick(): Promise<void> {
  if (!pollingActive || !getTelegramBotToken()) return;
  let nextDelayMs = 800;
  try {
    const updates = await callTelegramApi<TelegramUpdate[]>(
      'getUpdates',
      {
        offset: pollingOffset,
        timeout: 20,
        limit: 25,
        allowed_updates: ['message', 'callback_query'],
      },
      28_000,
    );
    lastPollError = '';
    for (const upd of updates) {
      if (upd.update_id >= pollingOffset) {
        pollingOffset = upd.update_id + 1;
      }
      try {
        await processTelegramUpdate(upd);
      } catch (err) {
        console.error('Telegram update processing error:', err);
      }
    }
  } catch (err) {
    const code = (err as { statusCode?: number }).statusCode;
    const msg = err instanceof Error ? err.message : 'Polling xatosi';
    lastPollError = msg;
    if (code === 409) {
      // Webhook or another poller is active; stop local polling to prevent conflict storms.
      pollingActive = false;
      return;
    }
    nextDelayMs = 4_000;
  }
  if (pollingActive) {
    pollingTimer = setTimeout(() => {
      void runPollTick();
    }, nextDelayMs);
  }
}

export function startTelegramPolling(): void {
  if (!getTelegramBotToken() || pollingActive) return;
  pollingActive = true;
  lastPollError = '';
  pollingTimer = setTimeout(() => {
    void runPollTick();
  }, 500);
}

export async function registerTelegramWebhook(publicBaseUrl: string): Promise<{
  webhookUrl: string;
  botUsername: string | null;
}> {
  const cleanBase = resolvePublicSiteUrl(publicBaseUrl);
  if (!cleanBase) {
    throw new Error('Webhook ulash uchun server HTTPS manzili (APP_URL) talab qilinadi.');
  }
  const secret = getTelegramWebhookSecret();
  const webhookUrl = `${cleanBase}/api/v1/webhooks/telegram`;
  stopTelegramPolling();
  await callTelegramApi('setWebhook', {
    url: webhookUrl,
    secret_token: secret,
    allowed_updates: ['message', 'callback_query'],
  });
  await syncTelegramBotCommands();
  const profile = await resolveTelegramBotProfile(true);
  return { webhookUrl, botUsername: profile.botUsername };
}

export async function enableTelegramPolling(): Promise<{
  botUsername: string | null;
}> {
  await callTelegramApi('deleteWebhook', { drop_pending_updates: false });
  await syncTelegramBotCommands();
  const profile = await resolveTelegramBotProfile(true);
  startTelegramPolling();
  return { botUsername: profile.botUsername };
}

export async function getTelegramBotDiagnostics(): Promise<{
  configured: boolean;
  botUsername: string | null;
  botName: string | null;
  botUrl: string | null;
  mode: 'webhook' | 'polling' | 'unconfigured';
  webhookUrl: string;
  pendingUpdates: number;
  lastError: string;
}> {
  const token = getTelegramBotToken();
  if (!token) {
    return {
      configured: false,
      botUsername: null,
      botName: null,
      botUrl: null,
      mode: 'unconfigured',
      webhookUrl: '',
      pendingUpdates: 0,
      lastError: '',
    };
  }
  const profile = await resolveTelegramBotProfile(true);
  let webhookUrl = '';
  let pendingUpdates = 0;
  let webhookErr = '';
  try {
    const info = await callTelegramApi<TelegramWebhookInfo>('getWebhookInfo', {}, 8_000);
    webhookUrl = info.url || '';
    pendingUpdates = info.pending_update_count || 0;
    webhookErr = info.last_error_message || '';
  } catch (err) {
    webhookErr = err instanceof Error ? err.message : 'Telegram statusini olib bo‘lmadi.';
  }
  return {
    configured: true,
    botUsername: profile.botUsername,
    botName: profile.botName,
    botUrl: profile.botUrl,
    mode: webhookUrl ? 'webhook' : pollingActive ? 'polling' : 'polling',
    webhookUrl,
    pendingUpdates,
    lastError: webhookErr || lastPollError,
  };
}

export async function initTelegramBotRuntime(publicBaseUrl?: string): Promise<void> {
  if (publicBaseUrl) {
    cachedPublicBaseUrl = publicBaseUrl.replace(/\/+$/, '');
  }
  if (!getTelegramBotToken()) return;

  try {
    await resolveTelegramBotProfile(true);
    await syncTelegramBotCommands();
    const mode = getTelegramBotMode();
    const info = await callTelegramApi<TelegramWebhookInfo>('getWebhookInfo', {}, 8_000);
    if (mode === 'webhook') {
      const target = resolvePublicSiteUrl(publicBaseUrl);
      if (target) {
        await registerTelegramWebhook(target);
      }
      return;
    }
    if (mode === 'polling') {
      if (info.url) {
        await callTelegramApi('deleteWebhook', { drop_pending_updates: false });
      }
      startTelegramPolling();
      return;
    }
    // Auto mode: poll when no webhook is set, otherwise serve via webhook endpoint.
    if (!info.url) {
      startTelegramPolling();
    }
  } catch (err) {
    console.warn('Telegram bot init skipped:', err instanceof Error ? err.message : err);
  }
}
