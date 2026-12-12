import crypto from 'node:crypto';

export type PaymentProviderId = 'click' | 'payme' | 'stripe';

export const STRIPE_TOLERANCE_SECONDS = 300;
export const DEFAULT_USD_TO_UZS_RATE = 12800;

export interface BillingProviderConfigStatus {
  id: PaymentProviderId;
  name: string;
  region: 'UZ' | 'GLOBAL';
  webhookPath: string;
  signatureMode: string;
  configured: boolean;
  checkoutReady: boolean;
}

export function getUsdToUzsRate(): number {
  const parsed = Number(process.env['USD_TO_UZS_RATE'] || DEFAULT_USD_TO_UZS_RATE);
  if (!Number.isFinite(parsed) || parsed < 1000 || parsed > 100000) {
    return DEFAULT_USD_TO_UZS_RATE;
  }
  return Math.round(parsed);
}

export function computePlanPricing(plan: 'monthly' | 'yearly', rawAddonPacks: number) {
  const addonPacks = Math.max(0, Math.min(3, Math.floor(rawAddonPacks || 0)));
  const amountUsd = plan === 'yearly' ? 19 + addonPacks * 9 : 5 + addonPacks * 2;
  const amountUzs = amountUsd * getUsdToUzsRate();
  const days = plan === 'yearly' ? 365 : 30;
  const maxSlots = Math.min(12, 3 + addonPacks * 3);
  const aiCredits = plan === 'yearly' ? 200 + addonPacks * 50 : 60 + addonPacks * 20;
  return { addonPacks, amountUsd, amountUzs, days, maxSlots, aiCredits };
}

export function isOnlinePaymentsEnabled(): boolean {
  return (process.env['ONLINE_PAYMENTS_ENABLED'] || '').trim().toLowerCase() === 'true';
}

export function getPaymentEnv() {
  return {
    clickMerchantId: (process.env['CLICK_MERCHANT_ID'] || '').trim(),
    clickServiceId: (process.env['CLICK_SERVICE_ID'] || '').trim(),
    clickSecretKey: (process.env['CLICK_SECRET_KEY'] || '').trim(),
    paymeMerchantId: (process.env['PAYME_MERCHANT_ID'] || '').trim(),
    paymeMerchantKey: (process.env['PAYME_MERCHANT_KEY'] || '').trim(),
    stripeSecretKey: (process.env['STRIPE_SECRET_KEY'] || '').trim(),
    stripeWebhookSecret: (process.env['STRIPE_WEBHOOK_SECRET'] || '').trim(),
  };
}

export function getBillingProvidersStatus(): BillingProviderConfigStatus[] {
  const onlineEnabled = isOnlinePaymentsEnabled();
  const env = getPaymentEnv();
  const clickReady =
    onlineEnabled && Boolean(env.clickMerchantId && env.clickServiceId && env.clickSecretKey);
  const paymeReady = onlineEnabled && Boolean(env.paymeMerchantId && env.paymeMerchantKey);
  const stripeWebhookReady = onlineEnabled && Boolean(env.stripeWebhookSecret);
  const stripeCheckoutReady =
    onlineEnabled && Boolean(env.stripeSecretKey && env.stripeWebhookSecret);
  return [
    {
      id: 'click',
      name: 'Click (Uzcard / Humo)',
      region: 'UZ',
      webhookPath: '/api/v1/webhooks/click/{prepare|complete}',
      signatureMode: 'Imzolangan Prepare / Complete',
      configured: clickReady,
      checkoutReady: clickReady,
    },
    {
      id: 'payme',
      name: 'Payme (Uzcard / Humo)',
      region: 'UZ',
      webhookPath: '/api/v1/webhooks/payme',
      signatureMode: 'JSON-RPC Basic autentifikatsiya',
      configured: paymeReady,
      checkoutReady: paymeReady,
    },
    {
      id: 'stripe',
      name: 'Stripe (Visa / Mastercard)',
      region: 'GLOBAL',
      webhookPath: '/api/v1/webhooks/stripe',
      signatureMode: 'Vaqt belgili HMAC-SHA256 (5 daqiqa)',
      configured: stripeWebhookReady,
      checkoutReady: stripeCheckoutReady,
    },
  ];
}

function timingSafeEqualUtf8(a: string, b: string): boolean {
  const bufA = Buffer.from(a, 'utf8');
  const bufB = Buffer.from(b, 'utf8');
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

/**
 * Click Shop API MD5 signature check (Prepare action=0, Complete action=1).
 * Protocol mandates MD5 over concatenated fields + merchant secret key.
 */
export function verifyClickSignature(params: {
  clickTransId: string;
  serviceId: string;
  secretKey: string;
  merchantTransId: string;
  amount: string;
  action: string;
  signTime: string;
  suppliedSign: string;
  merchantPrepareId?: string;
}): boolean {
  if (!params.secretKey || !params.suppliedSign) return false;
  const parts = [
    params.clickTransId,
    params.serviceId,
    params.secretKey,
    params.merchantTransId,
  ];
  if (params.action === '1') {
    parts.push(params.merchantPrepareId ?? '');
  }
  parts.push(params.amount, params.action, params.signTime);
  const expected = crypto.createHash('md5').update(parts.join(''), 'utf8').digest('hex');
  return timingSafeEqualUtf8(expected.toLowerCase(), params.suppliedSign.trim().toLowerCase());
}

/**
 * Payme Merchant API JSON-RPC Basic auth verification (`Paycom:<merchant_key>`).
 */
export function verifyPaymeBasicAuth(
  authorizationHeader: string | undefined,
  merchantKey: string,
): boolean {
  if (!merchantKey || !authorizationHeader || !authorizationHeader.startsWith('Basic ')) {
    return false;
  }
  const encoded = authorizationHeader.slice('Basic '.length).trim();
  if (!/^[A-Za-z0-9+/=]+$/.test(encoded)) return false;
  let decoded = '';
  try {
    decoded = Buffer.from(encoded, 'base64').toString('utf8');
  } catch {
    return false;
  }
  return timingSafeEqualUtf8(decoded, `Paycom:${merchantKey}`);
}

/**
 * Stripe webhook signature check (`t=<unix>,v1=<hex>`) with replay window guard.
 */
export function verifyStripeSignature(
  rawBody: Buffer,
  headerValue: string | undefined,
  webhookSecret: string,
  nowSeconds = Math.floor(Date.now() / 1000),
  toleranceSeconds = STRIPE_TOLERANCE_SECONDS,
): boolean {
  if (!webhookSecret || !headerValue || rawBody.length === 0) return false;
  let timestampStr = '';
  const signatures: string[] = [];
  for (const segment of headerValue.split(',')) {
    const eqIdx = segment.indexOf('=');
    if (eqIdx === -1) continue;
    const key = segment.slice(0, eqIdx).trim();
    const val = segment.slice(eqIdx + 1).trim();
    if (key === 't') timestampStr = val;
    else if (key === 'v1' && val) signatures.push(val);
  }
  if (!timestampStr || signatures.length === 0) return false;
  if (!/^\d{9,13}$/.test(timestampStr)) return false;
  const ts = Number(timestampStr);
  if (!Number.isSafeInteger(ts) || Math.abs(nowSeconds - ts) > toleranceSeconds) {
    return false;
  }
  const signedPayload = Buffer.concat([Buffer.from(`${ts}.`, 'ascii'), rawBody]);
  const expected = crypto
    .createHmac('sha256', webhookSecret)
    .update(signedPayload)
    .digest('hex');
  return signatures.some((sig) => timingSafeEqualUtf8(expected, sig));
}

export function buildClickCheckoutUrl(params: {
  serviceId: string;
  merchantId: string;
  orderId: string;
  amountUzs: number;
  returnUrl: string;
}): string {
  const qs = new URLSearchParams({
    service_id: params.serviceId,
    merchant_id: params.merchantId,
    amount: String(params.amountUzs),
    transaction_param: params.orderId,
    return_url: params.returnUrl,
  });
  return `https://my.click.uz/services/pay?${qs.toString()}`;
}

export function buildPaymeCheckoutUrl(params: {
  merchantId: string;
  orderId: string;
  amountUzs: number;
  returnUrl: string;
}): string {
  const amountTiyin = Math.round(params.amountUzs * 100);
  const encoded = Buffer.from(
    `m=${params.merchantId};ac.order_id=${params.orderId};a=${amountTiyin};c=${params.returnUrl}`,
    'utf8',
  ).toString('base64');
  return `https://checkout.paycom.uz/${encoded}`;
}

export async function createStripeCheckoutSession(params: {
  secretKey: string;
  orderId: string;
  customerEmail: string;
  plan: 'monthly' | 'yearly';
  maxSlots: number;
  amountUsd: number;
  successUrl: string;
  cancelUrl: string;
}): Promise<{ id: string; url: string }> {
  const body = new URLSearchParams({
    mode: 'payment',
    customer_email: params.customerEmail,
    client_reference_id: params.orderId,
    success_url: params.successUrl,
    cancel_url: params.cancelUrl,
    'metadata[order_id]': params.orderId,
    'line_items[0][quantity]': '1',
    'line_items[0][price_data][currency]': 'usd',
    'line_items[0][price_data][unit_amount]': String(Math.round(params.amountUsd * 100)),
    'line_items[0][price_data][product_data][name]': `Studio AI 1.0 (${params.plan === 'yearly' ? 'Yillik' : 'Oylik'} · ${params.maxSlots} slot)`,
    'line_items[0][price_data][product_data][description]':
      'Karimov Production — Adobe Premiere Pro intellektual montaj tizimi litsenziyasi',
  });
  const resp = await fetch('https://api.stripe.com/v1/checkout/sessions', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${params.secretKey}`,
      'Content-Type': 'application/x-www-form-urlencoded',
    },
    body,
    signal: AbortSignal.timeout(12_000),
  });
  const data = (await resp.json().catch(() => ({}))) as {
    id?: string;
    url?: string;
    error?: { message?: string };
  };
  if (!resp.ok || !data.id || !data.url || !data.url.startsWith('https://checkout.stripe.com/')) {
    throw new Error(data.error?.message || 'Stripe to‘lov sessiyasini yaratib bo‘lmadi.');
  }
  return { id: data.id, url: data.url };
}
