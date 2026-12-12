import { relations } from 'drizzle-orm';
import {
  bigint,
  boolean,
  integer,
  jsonb,
  pgTable,
  serial,
  text,
  timestamp,
  uniqueIndex,
} from 'drizzle-orm/pg-core';

export const users = pgTable('users', {
  id: serial('id').primaryKey(),
  uid: text('uid').notNull().unique(),
  email: text('email').notNull().unique(),
  fullName: text('full_name').notNull(),
  role: text('role').notNull().default('customer'), // customer | staff | owner
  emailVerified: boolean('email_verified').notNull().default(false),
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const trialClaims = pgTable('trial_claims', {
  id: serial('id').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull()
    .unique(),
  deviceId: text('device_id').notNull(),
  startedAt: bigint('started_at', { mode: 'number' }).notNull(),
  expiresAt: bigint('expires_at', { mode: 'number' }).notNull(),
});

export const subscriptions = pgTable('subscriptions', {
  id: text('id').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull(),
  plan: text('plan').notNull().default('yearly'), // monthly | yearly
  priceUsd: integer('price_usd').notNull().default(19),
  activationKeyHash: text('activation_key_hash').notNull().unique(),
  status: text('status').notNull().default('active'), // active | revoked | expired
  expiresAt: bigint('expires_at', { mode: 'number' }).notNull(),
  maxDevices: integer('max_devices').notNull().default(2),
  maxSlots: integer('max_slots').notNull().default(3), // 3, 6, 9, 12
  selectedFeatures: jsonb('selected_features').$type<string[]>().notNull().default([]),
  aiCreditsRemaining: integer('ai_credits_remaining').notNull().default(200),
  aiCreditsCarryover: boolean('ai_credits_carryover').notNull().default(true),
  paymentReference: text('payment_reference').notNull(),
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const devices = pgTable(
  'devices',
  {
    id: serial('id').primaryKey(),
    subscriptionId: text('subscription_id')
      .references(() => subscriptions.id, { onDelete: 'cascade' })
      .notNull(),
    deviceId: text('device_id').notNull(),
    deviceName: text('device_name').notNull().default('Windows Workstation'),
    status: text('status').notNull().default('active'), // active | deactivated
    activatedAt: bigint('activated_at', { mode: 'number' }).notNull(),
    lastSeenAt: bigint('last_seen_at', { mode: 'number' }).notNull(),
  },
  (table) => [uniqueIndex('devices_sub_device_idx').on(table.subscriptionId, table.deviceId)],
);

export const releases = pgTable('releases', {
  id: text('id').primaryKey(),
  channel: text('channel').notNull().default('stable'), // stable | beta
  version: text('version').notNull(),
  downloadUrl: text('download_url').notNull(),
  sha256: text('sha256').notNull(),
  sizeBytes: bigint('size_bytes', { mode: 'number' }).notNull().default(0),
  publishedAt: timestamp('published_at').defaultNow().notNull(),
});

export const auditEvents = pgTable('audit_events', {
  id: text('id').primaryKey(),
  actorUserId: integer('actor_user_id').references(() => users.id, { onDelete: 'set null' }),
  actorEmail: text('actor_email').notNull(),
  action: text('action').notNull(),
  targetId: text('target_id').notNull(),
  metadataJson: text('metadata_json').notNull().default('{}'),
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const paymentOrders = pgTable('payment_orders', {
  id: text('id').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull(),
  provider: text('provider').notNull(), // click | payme | stripe
  plan: text('plan').notNull().default('yearly'), // monthly | yearly
  addonPacks: integer('addon_packs').notNull().default(0),
  selectedFeatures: jsonb('selected_features').$type<string[]>().notNull().default([]),
  amountUsd: integer('amount_usd').notNull(),
  amountUzs: bigint('amount_uzs', { mode: 'number' }).notNull(),
  status: text('status').notNull().default('pending'), // pending | prepared | paid | cancelled | failed
  providerTransId: text('provider_trans_id').notNull().default(''),
  providerPrepareId: serial('provider_prepare_id').notNull(),
  subscriptionId: text('subscription_id').references(() => subscriptions.id, {
    onDelete: 'set null',
  }),
  providerCreatedAtMs: bigint('provider_created_at_ms', { mode: 'number' }).notNull().default(0),
  providerPerformedAtMs: bigint('provider_performed_at_ms', { mode: 'number' }).notNull().default(0),
  providerCancelledAtMs: bigint('provider_cancelled_at_ms', { mode: 'number' }).notNull().default(0),
  cancelReason: integer('cancel_reason'),
  createdAt: timestamp('created_at').defaultNow().notNull(),
  paidAt: timestamp('paid_at'),
});

export const workspaceEstimates = pgTable('workspace_estimates', {
  id: text('id').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull(),
  projectTitle: text('project_title').notNull(),
  profileId: text('profile_id').notNull(),
  clipCount: integer('clip_count').notNull(),
  cameraCount: integer('camera_count').notNull(),
  hasTranscript: boolean('has_transcript').notNull().default(false),
  executionTier: text('execution_tier').notNull().default('hybrid'), // hybrid | local
  estimatedCredits: integer('estimated_credits').notNull(),
  creditsReserved: boolean('credits_reserved').notNull().default(false),
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const telegramLinks = pgTable('telegram_links', {
  id: serial('id').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull()
    .unique(),
  telegramChatId: text('telegram_chat_id').notNull().unique(),
  telegramUsername: text('telegram_username').notNull().default(''),
  telegramFirstName: text('telegram_first_name').notNull().default(''),
  linkedAt: timestamp('linked_at').defaultNow().notNull(),
  lastMessageAt: timestamp('last_message_at').defaultNow().notNull(),
});

export const telegramLinkTokens = pgTable('telegram_link_tokens', {
  token: text('token').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull(),
  expiresAt: bigint('expires_at', { mode: 'number' }).notNull(),
  consumedAt: timestamp('consumed_at'),
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const usersRelations = relations(users, ({ one, many }) => ({
  trialClaim: one(trialClaims),
  telegramLink: one(telegramLinks),
  subscriptions: many(subscriptions),
  paymentOrders: many(paymentOrders),
  workspaceEstimates: many(workspaceEstimates),
}));

export const subscriptionsRelations = relations(subscriptions, ({ one, many }) => ({
  user: one(users, {
    fields: [subscriptions.userId],
    references: [users.id],
  }),
  devices: many(devices),
}));

export const devicesRelations = relations(devices, ({ one }) => ({
  subscription: one(subscriptions, {
    fields: [devices.subscriptionId],
    references: [subscriptions.id],
  }),
}));

export const paymentOrdersRelations = relations(paymentOrders, ({ one }) => ({
  user: one(users, {
    fields: [paymentOrders.userId],
    references: [users.id],
  }),
  subscription: one(subscriptions, {
    fields: [paymentOrders.subscriptionId],
    references: [subscriptions.id],
  }),
}));

export const workspaceEstimatesRelations = relations(workspaceEstimates, ({ one }) => ({
  user: one(users, {
    fields: [workspaceEstimates.userId],
    references: [users.id],
  }),
}));

export const telegramLinksRelations = relations(telegramLinks, ({ one }) => ({
  user: one(users, {
    fields: [telegramLinks.userId],
    references: [users.id],
  }),
}));

export const telegramLinkTokensRelations = relations(telegramLinkTokens, ({ one }) => ({
  user: one(users, {
    fields: [telegramLinkTokens.userId],
    references: [users.id],
  }),
}));
