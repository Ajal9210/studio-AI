import crypto from 'node:crypto';
import { and, desc, eq, gte, inArray, sql } from 'drizzle-orm';
import { db } from './index.ts';
import {
  auditEvents,
  devices,
  paymentOrders,
  releases,
  subscriptions,
  telegramLinks,
  telegramLinkTokens,
  trialClaims,
  users,
  workspaceEstimates,
} from './schema.ts';
import { computePlanPricing, type PaymentProviderId } from '../../server/payments.ts';

const OWNER_EMAIL = 'karimov.video.edit@gmail.com';
const TRIAL_SECONDS = 3 * 24 * 60 * 60;
const KEY_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';

export const VALID_CAPABILITY_IDS = new Set([
  'profile.wedding',
  'profile.commercial',
  'profile.product',
  'profile.social',
  'profile.automotive',
  'profile.motion',
  'profile.events',
  'profile.custom',
  'engine.multicam_sync',
  'engine.subtitles_trilingual',
  'engine.color_grading',
  'engine.creative_memory',
]);

export class DomainError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function wrapDbError(context: string, error: unknown): never {
  if (error instanceof DomainError) throw error;
  console.error(`Database error (${context}):`, error);
  throw new Error('Ma’lumotlar bilan ishlashda xatolik yuz berdi. Keyinroq urinib ko‘ring.', {
    cause: error,
  });
}

function generateActivationKey(): { rawKey: string; keyHash: string } {
  const groups: string[] = [];
  for (let g = 0; g < 5; g += 1) {
    let part = '';
    for (let i = 0; i < 5; i += 1) {
      part += KEY_ALPHABET[crypto.randomInt(0, KEY_ALPHABET.length)];
    }
    groups.push(part);
  }
  const rawKey = `KP-${groups.join('-')}`;
  const keyHash = hashActivationKey(rawKey);
  return { rawKey, keyHash };
}

function hashActivationKey(rawKey: string): string {
  const normalized = rawKey.toUpperCase().replace(/[^A-Z0-9]/g, '');
  return crypto.createHash('sha256').update(normalized, 'ascii').digest('hex');
}

export function validateReleaseDownloadUrl(rawUrl: string): string {
  const cleaned = rawUrl.trim();
  if (cleaned.startsWith('/downloads/')) {
    if (cleaned.includes('..') || cleaned.includes('\\') || cleaned.includes('//')) {
      throw new DomainError(400, 'Yuklab olish yo‘li noto‘g‘ri.');
    }
    return cleaned;
  }
  try {
    const parsed = new URL(cleaned);
    if (parsed.protocol === 'https:' && parsed.hostname) {
      return parsed.toString();
    }
  } catch {
    // Reject malformed URLs below.
  }
  throw new DomainError(400, 'Yuklab olish havolasi https:// yoki /downloads/ bilan boshlanishi shart.');
}

async function logAudit(
  actorUserId: number | null,
  actorEmail: string,
  action: string,
  targetId: string,
  meta: Record<string, unknown> = {},
) {
  await db.insert(auditEvents).values({
    id: crypto.randomBytes(16).toString('hex'),
    actorUserId,
    actorEmail,
    action,
    targetId,
    metadataJson: JSON.stringify(meta),
  });
}

export async function syncFirebaseUser(params: {
  uid: string;
  email: string;
  fullName: string;
  emailVerified: boolean;
}) {
  const normalizedEmail = params.email.trim().toLowerCase();
  if (!normalizedEmail) {
    throw new DomainError(400, 'Hisobda email manzili topilmadi.');
  }
  const displayName = (params.fullName || normalizedEmail.split('@')[0] || 'Foydalanuvchi')
    .trim()
    .slice(0, 120);
  const shouldBeOwner = normalizedEmail === OWNER_EMAIL && params.emailVerified;

  try {
    if (shouldBeOwner) {
      const existingByEmail = await db
        .select()
        .from(users)
        .where(eq(users.email, normalizedEmail))
        .limit(1);
      if (existingByEmail[0] && existingByEmail[0].uid !== params.uid) {
        const [relinked] = await db
          .update(users)
          .set({
            uid: params.uid,
            fullName: displayName,
            role: 'owner',
            emailVerified: true,
          })
          .where(eq(users.id, existingByEmail[0].id))
          .returning();
        return relinked;
      }
    }

    const existingByUid = await db
      .select()
      .from(users)
      .where(eq(users.uid, params.uid))
      .limit(1);

    const roleToWrite = shouldBeOwner
      ? 'owner'
      : existingByUid[0]?.role === 'staff'
        ? 'staff'
        : 'customer';

    const result = await db
      .insert(users)
      .values({
        uid: params.uid,
        email: normalizedEmail,
        fullName: displayName,
        role: roleToWrite,
        emailVerified: params.emailVerified,
      })
      .onConflictDoUpdate({
        target: users.uid,
        set: {
          email: normalizedEmail,
          fullName: displayName,
          emailVerified: params.emailVerified,
          role: roleToWrite,
        },
      })
      .returning();

    return result[0];
  } catch (error) {
    wrapDbError('syncFirebaseUser', error);
  }
}

type SubscriptionRow = typeof subscriptions.$inferSelect;

function selectBestSubscription(rows: SubscriptionRow[], nowSec: number): SubscriptionRow | null {
  if (rows.length === 0) return null;
  const activeUnexpired = rows.filter((s) => s.status === 'active' && s.expiresAt > nowSec);
  if (activeUnexpired.length > 0) {
    activeUnexpired.sort((a, b) => {
      if (a.plan === 'owner' && b.plan !== 'owner') return -1;
      if (b.plan === 'owner' && a.plan !== 'owner') return 1;
      return b.expiresAt - a.expiresAt;
    });
    return activeUnexpired[0];
  }
  const activeAny = rows.filter((s) => s.status === 'active');
  if (activeAny.length > 0) {
    activeAny.sort((a, b) => b.expiresAt - a.expiresAt);
    return activeAny[0];
  }
  return rows[0];
}

export async function getUserDashboardState(userId: number) {
  try {
    const now = Math.floor(Date.now() / 1000);
    const userSubs = await db
      .select()
      .from(subscriptions)
      .where(eq(subscriptions.userId, userId))
      .orderBy(desc(subscriptions.createdAt));

    const primarySub = selectBestSubscription(userSubs, now);
    const subIds = userSubs.map((s) => s.id);

    const [[trial], [tgLink], subDevices, orderRows, estimateRows] = await Promise.all([
      db.select().from(trialClaims).where(eq(trialClaims.userId, userId)).limit(1),
      db.select().from(telegramLinks).where(eq(telegramLinks.userId, userId)).limit(1),
      subIds.length > 0
        ? db
            .select()
            .from(devices)
            .where(inArray(devices.subscriptionId, subIds))
            .orderBy(desc(devices.activatedAt))
        : Promise.resolve([]),
      db
        .select()
        .from(paymentOrders)
        .where(eq(paymentOrders.userId, userId))
        .orderBy(desc(paymentOrders.createdAt))
        .limit(15),
      db
        .select()
        .from(workspaceEstimates)
        .where(eq(workspaceEstimates.userId, userId))
        .orderBy(desc(workspaceEstimates.createdAt))
        .limit(15),
    ]);

    return {
      telegramLink: tgLink
        ? {
            linked: true,
            telegramUsername: tgLink.telegramUsername,
            telegramFirstName: tgLink.telegramFirstName,
            linkedAt: tgLink.linkedAt.toISOString(),
          }
        : null,
      trial: trial
        ? {
            deviceId: trial.deviceId,
            startedAt: trial.startedAt,
            expiresAt: trial.expiresAt,
          }
        : null,
      subscription: primarySub
        ? {
            subscriptionId: primarySub.id,
            plan: primarySub.plan,
            priceUsd: primarySub.priceUsd,
            status: primarySub.status,
            expiresAt: primarySub.expiresAt,
            maxDevices: primarySub.maxDevices,
            maxSlots: primarySub.maxSlots,
            selectedFeatures: Array.isArray(primarySub.selectedFeatures)
              ? primarySub.selectedFeatures
              : [],
            aiCreditsRemaining: primarySub.aiCreditsRemaining,
            aiCreditsCarryover: primarySub.aiCreditsCarryover,
          }
        : null,
      subscriptionsCount: userSubs.length,
      devices: subDevices.map((d) => ({
        deviceId: d.deviceId,
        deviceName: d.deviceName,
        subscriptionId: d.subscriptionId,
        status: d.status,
        activatedAt: d.activatedAt,
        lastSeenAt: d.lastSeenAt,
      })),
      orders: orderRows.map((o) => ({
        id: o.id,
        provider: o.provider,
        plan: o.plan,
        addonPacks: o.addonPacks,
        amountUsd: o.amountUsd,
        amountUzs: o.amountUzs,
        status: o.status,
        createdAt: o.createdAt.toISOString(),
        paidAt: o.paidAt ? o.paidAt.toISOString() : null,
      })),
      estimates: estimateRows.map((e) => ({
        id: e.id,
        projectTitle: e.projectTitle,
        profileId: e.profileId,
        clipCount: e.clipCount,
        cameraCount: e.cameraCount,
        hasTranscript: e.hasTranscript,
        executionTier: e.executionTier,
        estimatedCredits: e.estimatedCredits,
        creditsReserved: e.creditsReserved,
        createdAt: e.createdAt.toISOString(),
      })),
    };
  } catch (error) {
    wrapDbError('getUserDashboardState', error);
  }
}

export async function claimThreeDayTrial(userId: number, actorEmail: string, deviceId: string) {
  const cleanDevice = deviceId.trim();
  if (cleanDevice.length < 8 || cleanDevice.length > 128) {
    throw new DomainError(400, 'Qurilma ID kamida 8 ta belgidan iborat bo‘lishi kerak.');
  }
  try {
    const [existing] = await db
      .select()
      .from(trialClaims)
      .where(eq(trialClaims.userId, userId))
      .limit(1);
    if (existing) {
      throw new DomainError(409, '3 kunlik bepul sinov bu hisob uchun avval faollashtirilgan.');
    }
    const now = Math.floor(Date.now() / 1000);
    const expiresAt = now + TRIAL_SECONDS;
    await db.insert(trialClaims).values({
      userId,
      deviceId: cleanDevice,
      startedAt: now,
      expiresAt,
    });
    await logAudit(userId, actorEmail, 'license.trial_claim', cleanDevice, { trialDays: 3 });
    return { trialDays: 3, startedAt: now, expiresAt, deviceId: cleanDevice };
  } catch (error) {
    wrapDbError('claimThreeDayTrial', error);
  }
}

export async function activateSubscriptionKey(params: {
  userId: number;
  actorEmail: string;
  activationKey: string;
  deviceId: string;
  deviceName: string;
}) {
  const cleanDevice = params.deviceId.trim();
  const cleanName = (params.deviceName || 'Windows Workstation').trim().slice(0, 120);
  if (cleanDevice.length < 8 || cleanDevice.length > 128) {
    throw new DomainError(400, 'Qurilma ID kamida 8 ta belgidan iborat bo‘lishi kerak.');
  }
  if (params.activationKey.trim().length < 10) {
    throw new DomainError(400, 'Aktivatsiya kaliti noto‘g‘ri.');
  }
  const keyHash = hashActivationKey(params.activationKey);
  const now = Math.floor(Date.now() / 1000);

  try {
    const [sub] = await db
      .select()
      .from(subscriptions)
      .where(and(eq(subscriptions.activationKeyHash, keyHash), eq(subscriptions.userId, params.userId)))
      .limit(1);
    if (!sub) {
      throw new DomainError(400, 'Ushbu hisob uchun aktivatsiya kaliti topilmadi.');
    }
    if (sub.status !== 'active' || sub.expiresAt <= now) {
      throw new DomainError(400, 'Obuna faol emas yoki muddati tugagan.');
    }

    const [existingDev] = await db
      .select()
      .from(devices)
      .where(and(eq(devices.subscriptionId, sub.id), eq(devices.deviceId, cleanDevice)))
      .limit(1);

    if (!existingDev || existingDev.status !== 'active') {
      const activeDevs = await db
        .select()
        .from(devices)
        .where(and(eq(devices.subscriptionId, sub.id), eq(devices.status, 'active')));
      if (activeDevs.length >= sub.maxDevices) {
        throw new DomainError(409, `Faol qurilmalar limiti (${sub.maxDevices}) to‘lgan.`);
      }
      if (!existingDev) {
        await db.insert(devices).values({
          subscriptionId: sub.id,
          deviceId: cleanDevice,
          deviceName: cleanName,
          status: 'active',
          activatedAt: now,
          lastSeenAt: now,
        });
      } else {
        await db
          .update(devices)
          .set({ status: 'active', deviceName: cleanName, lastSeenAt: now })
          .where(eq(devices.id, existingDev.id));
      }
    } else {
      await db
        .update(devices)
        .set({ lastSeenAt: now })
        .where(eq(devices.id, existingDev.id));
    }

    await logAudit(params.userId, params.actorEmail, 'license.activate', cleanDevice, {
      subscriptionId: sub.id,
    });
    return { status: 'active', subscriptionId: sub.id, deviceId: cleanDevice };
  } catch (error) {
    wrapDbError('activateSubscriptionKey', error);
  }
}

export async function updateSelectedCapabilities(
  userId: number,
  actorEmail: string,
  rawFeatures: string[],
) {
  const unique = Array.from(new Set(rawFeatures.map((f) => f.trim()).filter(Boolean)));
  const unknown = unique.filter((id) => !VALID_CAPABILITY_IDS.has(id));
  if (unknown.length > 0) {
    throw new DomainError(400, 'Noma’lum funksiya tanlandi.');
  }

  try {
    const now = Math.floor(Date.now() / 1000);
    const userSubs = await db
      .select()
      .from(subscriptions)
      .where(eq(subscriptions.userId, userId))
      .orderBy(desc(subscriptions.createdAt));
    const sub = selectBestSubscription(userSubs, now);
    if (!sub || sub.status !== 'active' || sub.expiresAt <= now) {
      throw new DomainError(404, 'Faol pullik obuna topilmadi.');
    }
    if (unique.length > sub.maxSlots) {
      throw new DomainError(400, `Sizning obunangizda maksimal ${sub.maxSlots} ta funksiya mumkin.`);
    }

    await db
      .update(subscriptions)
      .set({ selectedFeatures: unique })
      .where(eq(subscriptions.id, sub.id));
    await logAudit(userId, actorEmail, 'entitlement.select', sub.id, { count: unique.length });
    return { selectedFeatures: unique, maxSlots: sub.maxSlots };
  } catch (error) {
    wrapDbError('updateSelectedCapabilities', error);
  }
}

export async function userRotateOwnSubscriptionKey(userId: number, actorEmail: string) {
  try {
    const now = Math.floor(Date.now() / 1000);
    const userSubs = await db
      .select()
      .from(subscriptions)
      .where(eq(subscriptions.userId, userId))
      .orderBy(desc(subscriptions.createdAt));
    const sub = selectBestSubscription(userSubs, now);
    if (!sub || sub.status !== 'active' || sub.expiresAt <= now) {
      throw new DomainError(404, 'Faol obuna topilmadi.');
    }
    const { rawKey, keyHash } = generateActivationKey();
    await db
      .update(subscriptions)
      .set({ activationKeyHash: keyHash })
      .where(eq(subscriptions.id, sub.id));
    await logAudit(userId, actorEmail, 'license.rotate_own_key', sub.id);
    return {
      subscriptionId: sub.id,
      activationKey: rawKey,
      plan: sub.plan,
      maxDevices: sub.maxDevices,
      maxSlots: sub.maxSlots,
      aiCreditsRemaining: sub.aiCreditsRemaining,
      expiresAt: sub.expiresAt,
    };
  } catch (error) {
    wrapDbError('userRotateOwnSubscriptionKey', error);
  }
}

export async function deactivateUserDevice(userId: number, actorEmail: string, deviceId: string) {
  const cleanDevice = deviceId.trim();
  if (!cleanDevice) {
    throw new DomainError(400, 'Qurilma identifikatori ko‘rsatilmagan.');
  }
  try {
    const userSubs = await db
      .select({ id: subscriptions.id })
      .from(subscriptions)
      .where(eq(subscriptions.userId, userId));
    if (userSubs.length === 0) {
      throw new DomainError(404, 'Obuna topilmadi.');
    }
    const subIds = userSubs.map((s) => s.id);
    const updated = await db
      .update(devices)
      .set({ status: 'deactivated', lastSeenAt: Math.floor(Date.now() / 1000) })
      .where(and(inArray(devices.subscriptionId, subIds), eq(devices.deviceId, cleanDevice)))
      .returning();
    if (updated.length === 0) {
      throw new DomainError(404, 'Qurilma topilmadi.');
    }
    await logAudit(userId, actorEmail, 'device.deactivate', cleanDevice);
    return { ok: true, deviceId: cleanDevice };
  } catch (error) {
    wrapDbError('deactivateUserDevice', error);
  }
}

export async function getAdminOverview(isOwner: boolean) {
  try {
    const [userRows, subRows, deviceRows, releaseRows, tgRows, auditRows] = await Promise.all([
      db.select().from(users).orderBy(desc(users.createdAt)).limit(200),
      db
        .select({
          subscriptionId: subscriptions.id,
          userId: subscriptions.userId,
          userEmail: users.email,
          userName: users.fullName,
          plan: subscriptions.plan,
          priceUsd: subscriptions.priceUsd,
          status: subscriptions.status,
          maxDevices: subscriptions.maxDevices,
          maxSlots: subscriptions.maxSlots,
          aiCreditsRemaining: subscriptions.aiCreditsRemaining,
          paymentReference: subscriptions.paymentReference,
          expiresAt: subscriptions.expiresAt,
        })
        .from(subscriptions)
        .innerJoin(users, eq(subscriptions.userId, users.id))
        .orderBy(desc(subscriptions.createdAt))
        .limit(200),
      db
        .select({
          id: devices.id,
          subscriptionId: devices.subscriptionId,
          deviceId: devices.deviceId,
          deviceName: devices.deviceName,
          status: devices.status,
          activatedAt: devices.activatedAt,
          lastSeenAt: devices.lastSeenAt,
          userEmail: users.email,
          ownerRole: users.role,
          plan: subscriptions.plan,
        })
        .from(devices)
        .innerJoin(subscriptions, eq(devices.subscriptionId, subscriptions.id))
        .innerJoin(users, eq(subscriptions.userId, users.id))
        .orderBy(desc(devices.activatedAt))
        .limit(250),
      db.select().from(releases).orderBy(desc(releases.publishedAt)).limit(20),
      db.select().from(telegramLinks).limit(500),
      isOwner
        ? db.select().from(auditEvents).orderBy(desc(auditEvents.createdAt)).limit(100)
        : Promise.resolve([]),
    ]);

    const tgByUserId = new Map(tgRows.map((row) => [row.userId, row]));

    return {
      linkedTelegramCount: tgRows.length,
      users: userRows.map((u) => {
        const tg = tgByUserId.get(u.id);
        return {
          id: u.id,
          email: u.email,
          fullName: u.fullName,
          role: u.role,
          emailVerified: u.emailVerified,
          telegramLinked: Boolean(tg),
          telegramUsername: tg?.telegramUsername || '',
          createdAt: u.createdAt.toISOString(),
        };
      }),
      subscriptions: subRows.map((s) => {
        const tg = tgByUserId.get(s.userId);
        return {
          ...s,
          telegramLinked: Boolean(tg),
          telegramUsername: tg?.telegramUsername || '',
        };
      }),
      devices: deviceRows,
      releases: releaseRows.map((r) => ({
        id: r.id,
        channel: r.channel,
        version: r.version,
        downloadUrl: r.downloadUrl,
        sha256: r.sha256,
        sizeBytes: r.sizeBytes,
        publishedAt: r.publishedAt.toISOString(),
      })),
      auditEvents: auditRows.map((e) => ({
        id: e.id,
        actorEmail: e.actorEmail,
        action: e.action,
        targetId: e.targetId,
        createdAt: e.createdAt.toISOString(),
      })),
    };
  } catch (error) {
    wrapDbError('getAdminOverview', error);
  }
}

export async function adminCreateSubscription(params: {
  actorUserId: number;
  actorEmail: string;
  actorRole: string;
  targetEmail: string;
  plan: 'monthly' | 'yearly';
  days: number;
  maxDevices: number;
  addonPacks: number;
  aiCredits: number;
  paymentReference: string;
}) {
  const email = params.targetEmail.trim().toLowerCase();
  const ref = params.paymentReference.trim();
  if (!email || ref.length < 3) {
    throw new DomainError(400, 'Foydalanuvchi emaili va to‘lov raqami kiritilishi shart.');
  }
  const addonPacks = Math.max(0, Math.min(3, Math.floor(params.addonPacks)));
  const maxDevices = Math.max(1, Math.min(10, Math.floor(params.maxDevices)));
  const days = Math.max(1, Math.min(1825, Math.floor(params.days)));
  const aiCredits = Math.max(0, Math.min(10000, Math.floor(params.aiCredits)));
  const priceUsd = params.plan === 'yearly' ? 19 + addonPacks * 9 : 5 + addonPacks * 2;

  try {
    const [target] = await db.select().from(users).where(eq(users.email, email)).limit(1);
    if (!target) {
      throw new DomainError(
        404,
        'Bu email hali tizimga kirmagan. Foydalanuvchi avval Google orqali kirishi kerak.',
      );
    }
    if (target.role === 'owner' && params.actorRole !== 'owner') {
      throw new DomainError(403, 'Loyiha egasi hisobini faqat egasi boshqara oladi.');
    }
    const { rawKey, keyHash } = generateActivationKey();
    const id = crypto.randomBytes(16).toString('hex');
    const expiresAt = Math.floor(Date.now() / 1000) + days * 86400;

    const maxSlots = Math.min(12, 3 + addonPacks * 3);
    await db.insert(subscriptions).values({
      id,
      userId: target.id,
      plan: params.plan,
      priceUsd,
      activationKeyHash: keyHash,
      status: 'active',
      expiresAt,
      maxDevices,
      maxSlots,
      selectedFeatures: [],
      aiCreditsRemaining: aiCredits,
      aiCreditsCarryover: true,
      paymentReference: ref,
    });

    await logAudit(params.actorUserId, params.actorEmail, 'admin.create_subscription', id, {
      targetEmail: email,
      plan: params.plan,
      addonPacks,
    });
    return {
      subscriptionId: id,
      activationKey: rawKey,
      userId: target.id,
      userEmail: target.email,
      fullName: target.fullName,
      plan: params.plan,
      maxDevices,
      maxSlots,
      aiCreditsRemaining: aiCredits,
      expiresAt,
    };
  } catch (error) {
    wrapDbError('adminCreateSubscription', error);
  }
}

export async function adminRevokeSubscription(
  actorUserId: number,
  actorEmail: string,
  actorRole: string,
  subscriptionId: string,
) {
  try {
    const [existing] = await db
      .select({ id: subscriptions.id, ownerRole: users.role })
      .from(subscriptions)
      .innerJoin(users, eq(subscriptions.userId, users.id))
      .where(eq(subscriptions.id, subscriptionId))
      .limit(1);
    if (!existing) {
      throw new DomainError(404, 'Obuna topilmadi.');
    }
    if (existing.ownerRole === 'owner' && actorRole !== 'owner') {
      throw new DomainError(403, 'Loyiha egasining obunasini faqat egasi bekor qila oladi.');
    }
    if (existing.id === 'owner-master-studio-ai') {
      throw new DomainError(400, 'Asosiy egasi litsenziyasini bekor qilib bo‘lmaydi.');
    }
    await db
      .update(subscriptions)
      .set({ status: 'revoked' })
      .where(eq(subscriptions.id, subscriptionId));
    await logAudit(actorUserId, actorEmail, 'admin.revoke_subscription', subscriptionId);
    return { ok: true };
  } catch (error) {
    wrapDbError('adminRevokeSubscription', error);
  }
}

export async function adminRotateSubscriptionKey(
  actorUserId: number,
  actorEmail: string,
  actorRole: string,
  subscriptionId: string,
) {
  try {
    const [existing] = await db
      .select({
        id: subscriptions.id,
        userId: subscriptions.userId,
        userEmail: users.email,
        fullName: users.fullName,
        ownerRole: users.role,
        plan: subscriptions.plan,
        maxDevices: subscriptions.maxDevices,
        maxSlots: subscriptions.maxSlots,
        aiCreditsRemaining: subscriptions.aiCreditsRemaining,
        expiresAt: subscriptions.expiresAt,
      })
      .from(subscriptions)
      .innerJoin(users, eq(subscriptions.userId, users.id))
      .where(eq(subscriptions.id, subscriptionId))
      .limit(1);
    if (!existing) {
      throw new DomainError(404, 'Obuna topilmadi.');
    }
    if (existing.ownerRole === 'owner' && actorRole !== 'owner') {
      throw new DomainError(403, 'Loyiha egasining kalitini faqat egasi yangilay oladi.');
    }
    const { rawKey, keyHash } = generateActivationKey();
    await db
      .update(subscriptions)
      .set({ activationKeyHash: keyHash })
      .where(eq(subscriptions.id, subscriptionId));
    await logAudit(actorUserId, actorEmail, 'admin.rotate_key', subscriptionId);
    return {
      subscriptionId,
      activationKey: rawKey,
      userId: existing.userId,
      userEmail: existing.userEmail,
      fullName: existing.fullName,
      plan: existing.plan,
      maxDevices: existing.maxDevices,
      maxSlots: existing.maxSlots,
      aiCreditsRemaining: existing.aiCreditsRemaining,
      expiresAt: existing.expiresAt,
    };
  } catch (error) {
    wrapDbError('adminRotateSubscriptionKey', error);
  }
}

export async function ownerSetUserRole(params: {
  actorUserId: number;
  actorEmail: string;
  targetUserId: number;
  role: 'customer' | 'staff';
}) {
  try {
    const [target] = await db
      .select()
      .from(users)
      .where(eq(users.id, params.targetUserId))
      .limit(1);
    if (!target) {
      throw new DomainError(404, 'Foydalanuvchi topilmadi.');
    }
    if (target.role === 'owner') {
      throw new DomainError(400, 'Egasi rolini o‘zgartirib bo‘lmaydi.');
    }
    await db.update(users).set({ role: params.role }).where(eq(users.id, target.id));
    await logAudit(params.actorUserId, params.actorEmail, 'owner.set_role', String(target.id), {
      role: params.role,
    });
    return { ok: true, id: target.id, role: params.role };
  } catch (error) {
    wrapDbError('ownerSetUserRole', error);
  }
}

export async function ownerPublishRelease(params: {
  actorUserId: number;
  actorEmail: string;
  channel: 'stable' | 'beta';
  version: string;
  downloadUrl: string;
  sha256: string;
  sizeBytes: number;
  auditAction?: 'owner.publish_release' | 'owner.upload_release_exe';
}) {
  const version = params.version.trim();
  const sha256 = params.sha256.trim().toLowerCase();
  if (version.length < 3 || version.length > 32) {
    throw new DomainError(400, 'Versiya noto‘g‘ri.');
  }
  if (!/^[0-9a-f]{64}$/.test(sha256)) {
    throw new DomainError(400, 'SHA-256 aniq 64 ta hex belgidan iborat bo‘lishi kerak.');
  }
  const safeUrl = validateReleaseDownloadUrl(params.downloadUrl);

  try {
    const id = crypto.randomBytes(16).toString('hex');
    const sizeBytes = Math.max(0, Math.floor(params.sizeBytes || 0));
    await db.insert(releases).values({
      id,
      channel: params.channel,
      version,
      downloadUrl: safeUrl,
      sha256,
      sizeBytes,
    });
    await logAudit(
      params.actorUserId,
      params.actorEmail,
      params.auditAction ?? 'owner.publish_release',
      id,
      {
        channel: params.channel,
        version,
        sizeBytes,
      },
    );
    return {
      ok: true,
      id,
      channel: params.channel,
      version,
      downloadUrl: safeUrl,
      sha256,
      sizeBytes,
    };
  } catch (error) {
    wrapDbError('ownerPublishRelease', error);
  }
}

export async function ownerDeleteRelease(
  actorUserId: number,
  actorEmail: string,
  releaseId: string,
) {
  const cleanId = releaseId.trim();
  if (!cleanId || cleanId.length > 64) {
    throw new DomainError(400, 'Reliz identifikatori noto‘g‘ri.');
  }
  try {
    const [existing] = await db
      .select()
      .from(releases)
      .where(eq(releases.id, cleanId))
      .limit(1);
    if (!existing) {
      throw new DomainError(404, 'Reliz topilmadi.');
    }
    await db.delete(releases).where(eq(releases.id, cleanId));
    const remainingSameFile = await db
      .select({ id: releases.id })
      .from(releases)
      .where(eq(releases.downloadUrl, existing.downloadUrl))
      .limit(1);
    await logAudit(actorUserId, actorEmail, 'owner.delete_release', cleanId, {
      channel: existing.channel,
      version: existing.version,
    });
    return {
      ok: true,
      id: cleanId,
      deletedDownloadUrl: existing.downloadUrl,
      stillReferenced: remainingSameFile.length > 0,
    };
  } catch (error) {
    wrapDbError('ownerDeleteRelease', error);
  }
}

export async function adminUpdateSubscription(params: {
  actorUserId: number;
  actorEmail: string;
  actorRole: string;
  subscriptionId: string;
  addDays?: number;
  addCredits?: number;
  reactivate?: boolean;
}) {
  const cleanId = params.subscriptionId.trim();
  const addDays = Math.max(0, Math.min(1825, Math.floor(params.addDays ?? 0)));
  const addCredits = Math.max(0, Math.min(100000, Math.floor(params.addCredits ?? 0)));
  const reactivate = Boolean(params.reactivate);
  if (!addDays && !addCredits && !reactivate) {
    throw new DomainError(400, 'Kamida bitta o‘zgarish tanlang.');
  }

  try {
    const [existing] = await db
      .select({
        id: subscriptions.id,
        status: subscriptions.status,
        expiresAt: subscriptions.expiresAt,
        aiCreditsRemaining: subscriptions.aiCreditsRemaining,
        ownerRole: users.role,
      })
      .from(subscriptions)
      .innerJoin(users, eq(subscriptions.userId, users.id))
      .where(eq(subscriptions.id, cleanId))
      .limit(1);
    if (!existing) {
      throw new DomainError(404, 'Obuna topilmadi.');
    }
    if (existing.ownerRole === 'owner' && params.actorRole !== 'owner') {
      throw new DomainError(403, 'Loyiha egasining obunasini faqat egasi o‘zgartira oladi.');
    }

    const now = Math.floor(Date.now() / 1000);
    const baseExpiry = Math.max(now, existing.expiresAt);
    const nextExpiry = addDays > 0 ? baseExpiry + addDays * 86400 : existing.expiresAt;
    const nextCredits = existing.aiCreditsRemaining + addCredits;
    const nextStatus = reactivate || (addDays > 0 && existing.status === 'expired')
      ? 'active'
      : existing.status;

    await db
      .update(subscriptions)
      .set({
        expiresAt: nextExpiry,
        aiCreditsRemaining: nextCredits,
        status: nextStatus,
      })
      .where(eq(subscriptions.id, cleanId));

    await logAudit(params.actorUserId, params.actorEmail, 'admin.update_subscription', cleanId, {
      addDays,
      addCredits,
      reactivate,
    });
    return {
      ok: true,
      subscriptionId: cleanId,
      status: nextStatus,
      expiresAt: nextExpiry,
      aiCreditsRemaining: nextCredits,
    };
  } catch (error) {
    wrapDbError('adminUpdateSubscription', error);
  }
}

export async function adminDeactivateDevice(params: {
  actorUserId: number;
  actorEmail: string;
  actorRole: string;
  deviceRowId: number;
}) {
  if (!Number.isInteger(params.deviceRowId) || params.deviceRowId <= 0) {
    throw new DomainError(400, 'Qurilma identifikatori noto‘g‘ri.');
  }
  try {
    const [existing] = await db
      .select({
        id: devices.id,
        deviceId: devices.deviceId,
        status: devices.status,
        ownerRole: users.role,
      })
      .from(devices)
      .innerJoin(subscriptions, eq(devices.subscriptionId, subscriptions.id))
      .innerJoin(users, eq(subscriptions.userId, users.id))
      .where(eq(devices.id, params.deviceRowId))
      .limit(1);
    if (!existing) {
      throw new DomainError(404, 'Qurilma topilmadi.');
    }
    if (existing.ownerRole === 'owner' && params.actorRole !== 'owner') {
      throw new DomainError(403, 'Loyiha egasining qurilmasini faqat egasi uza oladi.');
    }
    await db
      .update(devices)
      .set({ status: 'deactivated', lastSeenAt: Math.floor(Date.now() / 1000) })
      .where(eq(devices.id, existing.id));
    await logAudit(
      params.actorUserId,
      params.actorEmail,
      'admin.deactivate_device',
      existing.deviceId,
    );
    return { ok: true, id: existing.id, deviceId: existing.deviceId };
  } catch (error) {
    wrapDbError('adminDeactivateDevice', error);
  }
}

export async function desktopActivateLicense(params: {
  email: string;
  activationKey: string;
  deviceId: string;
  deviceName: string;
}) {
  const normalizedEmail = params.email.trim().toLowerCase();
  const cleanDeviceId = params.deviceId.trim();
  const cleanDeviceName = (params.deviceName || 'Windows Workstation').trim().slice(0, 100);
  if (!normalizedEmail || !params.activationKey.trim()) {
    throw new DomainError(400, 'Email va aktivatsiya kaliti kiritilishi shart.');
  }
  if (!/^[A-Za-z0-9._-]{8,128}$/.test(cleanDeviceId)) {
    throw new DomainError(400, 'Qurilma identifikatori noto‘g‘ri.');
  }
  const candidateHash = hashActivationKey(params.activationKey);
  const candidateBuf = Buffer.from(candidateHash, 'ascii');

  try {
    const [account] = await db
      .select()
      .from(users)
      .where(eq(users.email, normalizedEmail))
      .limit(1);
    if (!account) {
      throw new DomainError(401, 'Email yoki aktivatsiya kaliti noto‘g‘ri.');
    }
    const userSubs = await db
      .select()
      .from(subscriptions)
      .where(eq(subscriptions.userId, account.id));
    const matched = userSubs.find((sub) => {
      const storedBuf = Buffer.from(sub.activationKeyHash, 'ascii');
      return (
        storedBuf.length === candidateBuf.length && crypto.timingSafeEqual(storedBuf, candidateBuf)
      );
    });
    if (!matched) {
      throw new DomainError(401, 'Email yoki aktivatsiya kaliti noto‘g‘ri.');
    }
    const now = Math.floor(Date.now() / 1000);
    if (matched.status !== 'active' || matched.expiresAt <= now) {
      throw new DomainError(403, 'Obuna faol emas yoki muddati tugagan.');
    }

    const subDevices = await db
      .select()
      .from(devices)
      .where(eq(devices.subscriptionId, matched.id));
    const existingDevice = subDevices.find((d) => d.deviceId === cleanDeviceId);
    const activeCount = subDevices.filter((d) => d.status === 'active').length;

    if (!existingDevice || existingDevice.status !== 'active') {
      if (activeCount >= matched.maxDevices) {
        throw new DomainError(
          403,
          `Qurilmalar limiti to‘lgan (${activeCount}/${matched.maxDevices}). Kabinetdan eski qurilmani uzing.`,
        );
      }
    }

    if (existingDevice) {
      await db
        .update(devices)
        .set({ status: 'active', deviceName: cleanDeviceName, lastSeenAt: now })
        .where(eq(devices.id, existingDevice.id));
    } else {
      await db.insert(devices).values({
        subscriptionId: matched.id,
        deviceId: cleanDeviceId,
        deviceName: cleanDeviceName,
        status: 'active',
        activatedAt: now,
        lastSeenAt: now,
      });
    }

    await logAudit(account.id, account.email, 'desktop.activate', cleanDeviceId, {
      subscriptionId: matched.id,
      deviceName: cleanDeviceName,
    });

    return {
      active: true,
      account: {
        email: account.email,
        fullName: account.fullName,
        role: account.role,
      },
      entitlement: {
        subscriptionId: matched.id,
        plan: matched.plan,
        expiresAt: matched.expiresAt,
        maxDevices: matched.maxDevices,
        maxSlots: matched.maxSlots,
        selectedFeatures: Array.isArray(matched.selectedFeatures) ? matched.selectedFeatures : [],
        aiCreditsRemaining: matched.aiCreditsRemaining,
        aiCreditsCarryover: matched.aiCreditsCarryover,
        offlineGraceDays: 3,
      },
      device: {
        deviceId: cleanDeviceId,
        deviceName: cleanDeviceName,
        verifiedAt: now,
      },
    };
  } catch (error) {
    wrapDbError('desktopActivateLicense', error);
  }
}

export async function desktopCheckLicenseStatus(params: {
  email: string;
  activationKey: string;
  deviceId: string;
}) {
  const normalizedEmail = params.email.trim().toLowerCase();
  const cleanDeviceId = params.deviceId.trim();
  if (!normalizedEmail || !params.activationKey.trim() || !/^[A-Za-z0-9._-]{8,128}$/.test(cleanDeviceId)) {
    throw new DomainError(400, 'So‘rov parametrlari noto‘g‘ri.');
  }
  const candidateBuf = Buffer.from(hashActivationKey(params.activationKey), 'ascii');
  try {
    const [account] = await db
      .select()
      .from(users)
      .where(eq(users.email, normalizedEmail))
      .limit(1);
    if (!account) {
      throw new DomainError(401, 'Email yoki aktivatsiya kaliti noto‘g‘ri.');
    }
    const userSubs = await db
      .select()
      .from(subscriptions)
      .where(eq(subscriptions.userId, account.id));
    const matched = userSubs.find((sub) => {
      const storedBuf = Buffer.from(sub.activationKeyHash, 'ascii');
      return (
        storedBuf.length === candidateBuf.length && crypto.timingSafeEqual(storedBuf, candidateBuf)
      );
    });
    if (!matched) {
      throw new DomainError(401, 'Email yoki aktivatsiya kaliti noto‘g‘ri.');
    }
    const [dev] = await db
      .select()
      .from(devices)
      .where(and(eq(devices.subscriptionId, matched.id), eq(devices.deviceId, cleanDeviceId)))
      .limit(1);
    if (!dev || dev.status !== 'active') {
      return {
        active: false,
        reason: 'device_deactivated',
        entitlement: null,
      };
    }
    const now = Math.floor(Date.now() / 1000);
    await db.update(devices).set({ lastSeenAt: now }).where(eq(devices.id, dev.id));
    const isActive = matched.status === 'active' && matched.expiresAt > now;
    return {
      active: isActive,
      reason: isActive ? 'active' : matched.status === 'revoked' ? 'revoked' : 'subscription_expired',
      account: {
        email: account.email,
        fullName: account.fullName,
        role: account.role,
      },
      entitlement: {
        subscriptionId: matched.id,
        plan: matched.plan,
        expiresAt: matched.expiresAt,
        maxDevices: matched.maxDevices,
        maxSlots: matched.maxSlots,
        selectedFeatures: Array.isArray(matched.selectedFeatures) ? matched.selectedFeatures : [],
        aiCreditsRemaining: matched.aiCreditsRemaining,
        aiCreditsCarryover: matched.aiCreditsCarryover,
        offlineGraceDays: 3,
      },
      verifiedAt: now,
    };
  } catch (error) {
    wrapDbError('desktopCheckLicenseStatus', error);
  }
}

export async function createPaymentOrder(params: {
  userId: number;
  actorEmail: string;
  provider: PaymentProviderId;
  plan: 'monthly' | 'yearly';
  addonPacks: number;
  selectedFeatures: string[];
}) {
  const pricing = computePlanPricing(params.plan, params.addonPacks);
  const cleanFeatures = Array.from(
    new Set(
      params.selectedFeatures
        .map((f) => f.trim())
        .filter((f) => VALID_CAPABILITY_IDS.has(f)),
    ),
  ).slice(0, pricing.maxSlots);
  const id = `ord_${crypto.randomBytes(12).toString('hex')}`;
  try {
    const [inserted] = await db
      .insert(paymentOrders)
      .values({
        id,
        userId: params.userId,
        provider: params.provider,
        plan: params.plan,
        addonPacks: pricing.addonPacks,
        selectedFeatures: cleanFeatures,
        amountUsd: pricing.amountUsd,
        amountUzs: pricing.amountUzs,
        status: 'pending',
      })
      .returning();
    await logAudit(params.userId, params.actorEmail, 'billing.checkout_created', id, {
      provider: params.provider,
      plan: params.plan,
      addonPacks: pricing.addonPacks,
      amountUsd: pricing.amountUsd,
    });
    return { order: inserted, pricing };
  } catch (error) {
    wrapDbError('createPaymentOrder', error);
  }
}

export async function getPaymentOrderById(orderId: string) {
  const cleanId = orderId.trim();
  if (!cleanId || cleanId.length > 64) return null;
  try {
    const [row] = await db
      .select()
      .from(paymentOrders)
      .where(eq(paymentOrders.id, cleanId))
      .limit(1);
    return row ?? null;
  } catch (error) {
    wrapDbError('getPaymentOrderById', error);
  }
}

export async function getPaymentOrderByProviderTransId(provider: PaymentProviderId, transId: string) {
  const clean = transId.trim();
  if (!clean || clean.length > 128) return null;
  try {
    const [row] = await db
      .select()
      .from(paymentOrders)
      .where(and(eq(paymentOrders.provider, provider), eq(paymentOrders.providerTransId, clean)))
      .limit(1);
    return row ?? null;
  } catch (error) {
    wrapDbError('getPaymentOrderByProviderTransId', error);
  }
}

export async function markOrderPrepared(params: {
  orderId: string;
  provider: PaymentProviderId;
  providerTransId: string;
  createdAtMs: number;
}) {
  try {
    const [updated] = await db
      .update(paymentOrders)
      .set({
        status: 'prepared',
        providerTransId: params.providerTransId.trim().slice(0, 128),
        providerCreatedAtMs: params.createdAtMs,
      })
      .where(
        and(
          eq(paymentOrders.id, params.orderId),
          eq(paymentOrders.provider, params.provider),
          eq(paymentOrders.status, 'pending'),
        ),
      )
      .returning();
    return updated ?? null;
  } catch (error) {
    wrapDbError('markOrderPrepared', error);
  }
}

export async function fulfillPaidOrder(params: {
  orderId: string;
  provider: PaymentProviderId;
  providerTransId: string;
  performedAtMs?: number;
}) {
  const performedAtMs = params.performedAtMs ?? Date.now();
  const nowSec = Math.floor(performedAtMs / 1000);
  try {
    return await db.transaction(async (tx) => {
      const [claimed] = await tx
        .update(paymentOrders)
        .set({
          status: 'paid',
          providerTransId: params.providerTransId.trim().slice(0, 128),
          providerPerformedAtMs: performedAtMs,
          paidAt: new Date(performedAtMs),
        })
        .where(
          and(
            eq(paymentOrders.id, params.orderId),
            eq(paymentOrders.provider, params.provider),
            inArray(paymentOrders.status, ['pending', 'prepared']),
          ),
        )
        .returning();

      if (!claimed) {
        const [existing] = await tx
          .select()
          .from(paymentOrders)
          .where(eq(paymentOrders.id, params.orderId))
          .limit(1);
        return { alreadyPaid: existing?.status === 'paid', order: existing ?? null };
      }

      const [account] = await tx
        .select()
        .from(users)
        .where(eq(users.id, claimed.userId))
        .limit(1);

      const plan = claimed.plan === 'monthly' ? 'monthly' : 'yearly';
      const pricing = computePlanPricing(plan, claimed.addonPacks);
      const desiredFeatures = Array.isArray(claimed.selectedFeatures)
        ? claimed.selectedFeatures.slice(0, pricing.maxSlots)
        : [];

      const userSubs = await tx
        .select()
        .from(subscriptions)
        .where(eq(subscriptions.userId, claimed.userId))
        .orderBy(desc(subscriptions.createdAt));
      const existingSub = userSubs.find((s) => s.status === 'active' && s.plan !== 'owner');

      let subscriptionId: string;
      if (existingSub) {
        subscriptionId = existingSub.id;
        const baseExpiry = Math.max(nowSec, existingSub.expiresAt);
        const nextMaxSlots = Math.max(existingSub.maxSlots, pricing.maxSlots);
        const nextFeatures =
          desiredFeatures.length > 0
            ? desiredFeatures
            : Array.isArray(existingSub.selectedFeatures)
              ? existingSub.selectedFeatures
              : [];
        await tx
          .update(subscriptions)
          .set({
            plan,
            priceUsd: pricing.amountUsd,
            expiresAt: baseExpiry + pricing.days * 86400,
            maxSlots: nextMaxSlots,
            selectedFeatures: nextFeatures.slice(0, nextMaxSlots),
            aiCreditsRemaining: existingSub.aiCreditsRemaining + pricing.aiCredits,
            paymentReference: `${params.provider}:${params.providerTransId || claimed.id}`,
          })
          .where(eq(subscriptions.id, existingSub.id));
      } else {
        const { keyHash } = generateActivationKey();
        subscriptionId = crypto.randomBytes(16).toString('hex');
        await tx.insert(subscriptions).values({
          id: subscriptionId,
          userId: claimed.userId,
          plan,
          priceUsd: pricing.amountUsd,
          activationKeyHash: keyHash,
          status: 'active',
          expiresAt: nowSec + pricing.days * 86400,
          maxDevices: 2,
          maxSlots: pricing.maxSlots,
          selectedFeatures: desiredFeatures,
          aiCreditsRemaining: pricing.aiCredits,
          aiCreditsCarryover: true,
          paymentReference: `${params.provider}:${params.providerTransId || claimed.id}`,
        });
      }

      const [finalOrder] = await tx
        .update(paymentOrders)
        .set({ subscriptionId })
        .where(eq(paymentOrders.id, claimed.id))
        .returning();

      await tx.insert(auditEvents).values({
        id: crypto.randomBytes(16).toString('hex'),
        actorUserId: claimed.userId,
        actorEmail: account?.email ?? `${params.provider}-webhook`,
        action: 'billing.payment_completed',
        targetId: subscriptionId,
        metadataJson: JSON.stringify({
          orderId: claimed.id,
          provider: params.provider,
          amountUsd: claimed.amountUsd,
          amountUzs: claimed.amountUzs,
        }),
      });

      return { alreadyPaid: false, order: finalOrder };
    });
  } catch (error) {
    wrapDbError('fulfillPaidOrder', error);
  }
}

export async function cancelPaymentOrder(params: {
  orderId: string;
  provider: PaymentProviderId;
  reason?: number | null;
  cancelledAtMs?: number;
}) {
  const cancelledAtMs = params.cancelledAtMs ?? Date.now();
  try {
    return await db.transaction(async (tx) => {
      const [existing] = await tx
        .select()
        .from(paymentOrders)
        .where(and(eq(paymentOrders.id, params.orderId), eq(paymentOrders.provider, params.provider)))
        .limit(1);
      if (!existing) return null;
      if (existing.status === 'cancelled') return existing;

      const [updated] = await tx
        .update(paymentOrders)
        .set({
          status: 'cancelled',
          cancelReason: typeof params.reason === 'number' ? params.reason : null,
          providerCancelledAtMs: cancelledAtMs,
        })
        .where(eq(paymentOrders.id, existing.id))
        .returning();

      if (
        existing.status === 'paid' &&
        existing.subscriptionId &&
        existing.subscriptionId !== 'owner-master-studio-ai'
      ) {
        await tx
          .update(subscriptions)
          .set({ status: 'revoked' })
          .where(eq(subscriptions.id, existing.subscriptionId));
      }
      return updated;
    });
  } catch (error) {
    wrapDbError('cancelPaymentOrder', error);
  }
}

export async function saveWorkspaceEstimate(params: {
  userId: number;
  actorEmail: string;
  projectTitle: string;
  profileId: string;
  clipCount: number;
  cameraCount: number;
  hasTranscript: boolean;
  reserveCredits: boolean;
}) {
  const title = (params.projectTitle || 'Yangi montaj loyihasi').trim().slice(0, 120);
  const profileId = params.profileId.trim().slice(0, 64);
  if (!/^[a-zA-Z0-9_-]{2,64}$/.test(profileId)) {
    throw new DomainError(400, 'Montaj profili identifikatori noto‘g‘ri.');
  }
  const clipCount = Math.max(1, Math.min(2000, Math.floor(params.clipCount || 1)));
  const cameraCount = Math.max(1, Math.min(16, Math.floor(params.cameraCount || 1)));
  const baseCost = clipCount < 15 ? 2 : 6;
  const nowSec = Math.floor(Date.now() / 1000);

  try {
    return await db.transaction(async (tx) => {
      const userSubs = await tx
        .select()
        .from(subscriptions)
        .where(eq(subscriptions.userId, params.userId))
        .orderBy(desc(subscriptions.createdAt));
      const activeSub = selectBestSubscription(userSubs, nowSec);
      const subValid = Boolean(activeSub && activeSub.status === 'active' && activeSub.expiresAt > nowSec);

      let executionTier: 'hybrid' | 'local' = 'hybrid';
      let estimatedCredits = baseCost;
      let creditsReserved = false;
      let remainingCredits: number | null = activeSub ? activeSub.aiCreditsRemaining : null;

      if (params.reserveCredits) {
        if (!subValid || !activeSub) {
          throw new DomainError(400, 'Kredit band qilish uchun faol obuna talab qilinadi.');
        }
        const [debited] = await tx
          .update(subscriptions)
          .set({ aiCreditsRemaining: sql`${subscriptions.aiCreditsRemaining} - ${baseCost}` })
          .where(
            and(
              eq(subscriptions.id, activeSub.id),
              eq(subscriptions.status, 'active'),
              gte(subscriptions.aiCreditsRemaining, baseCost),
            ),
          )
          .returning({ aiCreditsRemaining: subscriptions.aiCreditsRemaining });
        if (!debited) {
          throw new DomainError(
            409,
            `Yetarli AI kredit yo‘q. Kerakli: ${baseCost}, mavjud: ${activeSub.aiCreditsRemaining}.`,
          );
        }
        creditsReserved = true;
        remainingCredits = debited.aiCreditsRemaining;
      } else if (subValid && activeSub && activeSub.aiCreditsRemaining < baseCost) {
        executionTier = 'local';
        estimatedCredits = 0;
      }

      const id = crypto.randomBytes(12).toString('hex');
      const [row] = await tx
        .insert(workspaceEstimates)
        .values({
          id,
          userId: params.userId,
          projectTitle: title,
          profileId,
          clipCount,
          cameraCount,
          hasTranscript: Boolean(params.hasTranscript),
          executionTier,
          estimatedCredits,
          creditsReserved,
        })
        .returning();

      await tx.insert(auditEvents).values({
        id: crypto.randomBytes(16).toString('hex'),
        actorUserId: params.userId,
        actorEmail: params.actorEmail,
        action: creditsReserved ? 'workspace.credits_reserved' : 'workspace.estimate_saved',
        targetId: id,
        metadataJson: JSON.stringify({ profileId, clipCount, cameraCount, estimatedCredits }),
      });

      return {
        estimate: {
          id: row.id,
          projectTitle: row.projectTitle,
          profileId: row.profileId,
          clipCount: row.clipCount,
          cameraCount: row.cameraCount,
          hasTranscript: row.hasTranscript,
          executionTier: row.executionTier,
          estimatedCredits: row.estimatedCredits,
          creditsReserved: row.creditsReserved,
          createdAt: row.createdAt.toISOString(),
        },
        aiCreditsRemaining: remainingCredits,
      };
    });
  } catch (error) {
    wrapDbError('saveWorkspaceEstimate', error);
  }
}

export async function getLatestRelease(channel: 'stable' | 'beta') {
  try {
    const [row] = await db
      .select()
      .from(releases)
      .where(eq(releases.channel, channel))
      .orderBy(desc(releases.publishedAt))
      .limit(1);
    if (!row) return null;
    return {
      id: row.id,
      channel: row.channel,
      version: row.version,
      downloadUrl: row.downloadUrl,
      sha256: row.sha256,
      sizeBytes: row.sizeBytes,
      publishedAt: row.publishedAt.toISOString(),
    };
  } catch (error) {
    wrapDbError('getLatestRelease', error);
  }
}

export async function createTelegramLinkToken(userId: number) {
  let randomPart = '';
  for (let i = 0; i < 10; i += 1) {
    randomPart += KEY_ALPHABET[crypto.randomInt(0, KEY_ALPHABET.length)];
  }
  const token = `STG-${randomPart}`;
  const now = Math.floor(Date.now() / 1000);
  const expiresAt = now + 15 * 60;
  try {
    await db.delete(telegramLinkTokens).where(eq(telegramLinkTokens.userId, userId));
    await db.insert(telegramLinkTokens).values({
      token,
      userId,
      expiresAt,
    });
    return { token, expiresAt };
  } catch (error) {
    wrapDbError('createTelegramLinkToken', error);
  }
}

export async function consumeTelegramLinkToken(params: {
  token: string;
  chatId: string;
  username: string;
  firstName: string;
}) {
  const cleanToken = params.token.trim().toUpperCase();
  const cleanChatId = params.chatId.trim();
  const cleanUsername = params.username.trim().replace(/^@/, '').slice(0, 64);
  const cleanFirstName = params.firstName.trim().slice(0, 120);
  if (!cleanToken || !cleanChatId) {
    return { ok: false as const, reason: 'invalid' as const };
  }
  const nowSec = Math.floor(Date.now() / 1000);
  try {
    return await db.transaction(async (tx) => {
      const [row] = await tx
        .select()
        .from(telegramLinkTokens)
        .where(eq(telegramLinkTokens.token, cleanToken))
        .limit(1);
      if (!row) {
        return { ok: false as const, reason: 'invalid' as const };
      }
      if (row.consumedAt) {
        return { ok: false as const, reason: 'used' as const };
      }
      if (row.expiresAt <= nowSec) {
        return { ok: false as const, reason: 'expired' as const };
      }

      await tx
        .update(telegramLinkTokens)
        .set({ consumedAt: new Date() })
        .where(eq(telegramLinkTokens.token, cleanToken));

      // Ensure chatId isn't attached to an older user record.
      await tx.delete(telegramLinks).where(eq(telegramLinks.telegramChatId, cleanChatId));

      await tx
        .insert(telegramLinks)
        .values({
          userId: row.userId,
          telegramChatId: cleanChatId,
          telegramUsername: cleanUsername,
          telegramFirstName: cleanFirstName,
        })
        .onConflictDoUpdate({
          target: telegramLinks.userId,
          set: {
            telegramChatId: cleanChatId,
            telegramUsername: cleanUsername,
            telegramFirstName: cleanFirstName,
            linkedAt: new Date(),
            lastMessageAt: new Date(),
          },
        });

      const [account] = await tx
        .select()
        .from(users)
        .where(eq(users.id, row.userId))
        .limit(1);

      if (account) {
        await tx.insert(auditEvents).values({
          id: crypto.randomBytes(16).toString('hex'),
          actorUserId: account.id,
          actorEmail: account.email,
          action: 'telegram.account_linked',
          targetId: cleanUsername ? `@${cleanUsername}` : cleanChatId,
          metadataJson: JSON.stringify({ chatId: cleanChatId }),
        });
      }

      return {
        ok: true as const,
        account: account
          ? {
              id: account.id,
              email: account.email,
              fullName: account.fullName,
              role: account.role,
            }
          : null,
      };
    });
  } catch (error) {
    wrapDbError('consumeTelegramLinkToken', error);
  }
}

export async function getTelegramLinkByUserId(userId: number) {
  try {
    const [row] = await db
      .select()
      .from(telegramLinks)
      .where(eq(telegramLinks.userId, userId))
      .limit(1);
    return row ?? null;
  } catch (error) {
    wrapDbError('getTelegramLinkByUserId', error);
  }
}

export async function getTelegramLinkByChatId(chatId: string) {
  const cleanChatId = chatId.trim();
  if (!cleanChatId) return null;
  try {
    const [row] = await db
      .select({
        userId: users.id,
        email: users.email,
        fullName: users.fullName,
        role: users.role,
        telegramChatId: telegramLinks.telegramChatId,
        telegramUsername: telegramLinks.telegramUsername,
        telegramFirstName: telegramLinks.telegramFirstName,
      })
      .from(telegramLinks)
      .innerJoin(users, eq(telegramLinks.userId, users.id))
      .where(eq(telegramLinks.telegramChatId, cleanChatId))
      .limit(1);
    if (row) {
      await db
        .update(telegramLinks)
        .set({ lastMessageAt: new Date() })
        .where(eq(telegramLinks.telegramChatId, cleanChatId));
    }
    return row ?? null;
  } catch (error) {
    wrapDbError('getTelegramLinkByChatId', error);
  }
}

export async function unlinkTelegramByUserId(userId: number, actorEmail: string) {
  try {
    const deleted = await db
      .delete(telegramLinks)
      .where(eq(telegramLinks.userId, userId))
      .returning();
    if (deleted.length > 0) {
      await logAudit(userId, actorEmail, 'telegram.account_unlinked', deleted[0].telegramChatId);
    }
    return { ok: true, unlinked: deleted.length > 0 };
  } catch (error) {
    wrapDbError('unlinkTelegramByUserId', error);
  }
}

export async function unlinkTelegramByChatId(chatId: string) {
  const cleanChatId = chatId.trim();
  if (!cleanChatId) return false;
  try {
    const [existing] = await db
      .select({ userId: telegramLinks.userId, email: users.email })
      .from(telegramLinks)
      .innerJoin(users, eq(telegramLinks.userId, users.id))
      .where(eq(telegramLinks.telegramChatId, cleanChatId))
      .limit(1);
    if (!existing) return false;
    await db.delete(telegramLinks).where(eq(telegramLinks.telegramChatId, cleanChatId));
    await logAudit(existing.userId, existing.email, 'telegram.account_unlinked', cleanChatId);
    return true;
  } catch (error) {
    wrapDbError('unlinkTelegramByChatId', error);
  }
}

export async function recordTelegramKeyDeliveryAudit(params: {
  actorUserId: number;
  actorEmail: string;
  subscriptionId: string;
  recipientEmail: string;
  telegramUsername: string;
}) {
  try {
    await logAudit(
      params.actorUserId,
      params.actorEmail,
      'telegram.key_sent',
      params.subscriptionId,
      {
        recipientEmail: params.recipientEmail,
        telegramUsername: params.telegramUsername,
      },
    );
  } catch (error) {
    wrapDbError('recordTelegramKeyDeliveryAudit', error);
  }
}

export async function getSubscriptionOwnerSummary(subscriptionId: string) {
  const cleanId = subscriptionId.trim();
  if (!cleanId) {
    throw new DomainError(400, 'Obuna identifikatori noto‘g‘ri.');
  }
  try {
    const [row] = await db
      .select({
        subscriptionId: subscriptions.id,
        userId: subscriptions.userId,
        userEmail: users.email,
        ownerRole: users.role,
      })
      .from(subscriptions)
      .innerJoin(users, eq(subscriptions.userId, users.id))
      .where(eq(subscriptions.id, cleanId))
      .limit(1);
    if (!row) {
      throw new DomainError(404, 'Obuna topilmadi.');
    }
    return row;
  } catch (error) {
    wrapDbError('getSubscriptionOwnerSummary', error);
  }
}

