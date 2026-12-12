import 'dotenv/config';
import { execFile } from 'node:child_process';
import crypto from 'node:crypto';
import { createReadStream, createWriteStream } from 'node:fs';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { promisify } from 'node:util';
import express from 'express';
import cookieParser from 'cookie-parser';
import { createServer as createViteServer } from 'vite';
import {
  SESSION_COOKIE_NAME,
  STATE_COOKIE_NAME,
  consumeOAuthState,
  createOAuthState,
  deleteSessionToken,
  getRedirectUri,
  getSessionToken,
  isAllowedRequestOrigin,
  renderOAuthCallbackHtml,
  saveSessionToken,
} from './server/oauthHelpers.ts';
import {
  buildLocalRepoContext,
  collectRepoContext,
  fetchAuthenticatedUser,
  fetchFileContent,
  fetchRepoBranches,
  fetchRepoDetails,
  fetchRepoTree,
  fetchUserRepos,
  type LocalUploadedFile,
} from './server/githubService.ts';
import {
  answerRepoQuestion,
  generateFeatureExtension,
  runFullRepoAudit,
  type ChatHistoryTurn,
} from './server/geminiService.ts';
import { requireAuth, type AuthRequest } from './src/middleware/auth.ts';
import {
  DomainError,
  activateSubscriptionKey,
  adminCreateSubscription,
  adminDeactivateDevice,
  adminRevokeSubscription,
  adminRotateSubscriptionKey,
  adminUpdateSubscription,
  cancelPaymentOrder,
  claimThreeDayTrial,
  createPaymentOrder,
  createTelegramLinkToken,
  deactivateUserDevice,
  desktopActivateLicense,
  desktopCheckLicenseStatus,
  fulfillPaidOrder,
  getAdminOverview,
  getLatestRelease,
  getPaymentOrderById,
  getPaymentOrderByProviderTransId,
  getSubscriptionOwnerSummary,
  getTelegramLinkByUserId,
  getUserDashboardState,
  markOrderPrepared,
  ownerDeleteRelease,
  ownerPublishRelease,
  ownerSetUserRole,
  recordTelegramKeyDeliveryAudit,
  saveWorkspaceEstimate,
  syncFirebaseUser,
  unlinkTelegramByUserId,
  updateSelectedCapabilities,
  userRotateOwnSubscriptionKey,
} from './src/db/studioStore.ts';
import {
  buildClickCheckoutUrl,
  buildPaymeCheckoutUrl,
  createStripeCheckoutSession,
  getBillingProvidersStatus,
  getPaymentEnv,
  getUsdToUzsRate,
  isOnlinePaymentsEnabled,
  verifyClickSignature,
  verifyPaymeBasicAuth,
  verifyStripeSignature,
  type PaymentProviderId,
} from './server/payments.ts';
import {
  enableTelegramPolling,
  getTelegramBotDiagnostics,
  getTelegramBotToken,
  initTelegramBotRuntime,
  processTelegramUpdate,
  registerTelegramWebhook,
  resolveTelegramBotProfile,
  sendTelegramActivationKey,
  syncTelegramBotCommands,
  verifyTelegramWebhookSecretHeader,
  type TelegramUpdate,
} from './server/telegramBot.ts';

interface RawBodyRequest extends express.Request {
  rawBody?: Buffer;
}

const RELEASES_DIR = path.resolve(process.cwd(), 'uploads', 'releases');
const MAX_RELEASE_EXE_BYTES = 350 * 1024 * 1024;
const SAFE_EXE_NAME_RE = /^StudioAI-[A-Za-z0-9._-]+\.exe$/;
const SAFE_VERSION_RE = /^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$/;

function resolveConfinedReleasePath(rawFileName: string): { fileName: string; filePath: string } | null {
  const fileName = path.basename(rawFileName.trim());
  if (!SAFE_EXE_NAME_RE.test(fileName) || fileName.includes('..')) return null;
  const filePath = path.resolve(RELEASES_DIR, fileName);
  if (!filePath.startsWith(RELEASES_DIR + path.sep)) return null;
  return { fileName, filePath };
}

async function inspectReleaseAvailability(
  downloadUrl: string,
  fallbackVersion: string,
): Promise<{ fileReady: boolean; fileName: string }> {
  const cleaned = downloadUrl.trim();
  const defaultName = `StudioAI-Setup-${fallbackVersion}-win64.exe`;
  if (cleaned.startsWith('https://')) {
    try {
      const parsed = new URL(cleaned);
      const base = path.basename(parsed.pathname);
      return { fileReady: true, fileName: base.endsWith('.exe') ? base : defaultName };
    } catch {
      return { fileReady: false, fileName: defaultName };
    }
  }
  if (cleaned.startsWith('/downloads/')) {
    const rawName = cleaned.slice('/downloads/'.length);
    const resolved = resolveConfinedReleasePath(rawName);
    if (!resolved) return { fileReady: false, fileName: defaultName };
    try {
      const realDir = await fs.realpath(RELEASES_DIR);
      const realFile = await fs.realpath(resolved.filePath);
      if (!realFile.startsWith(realDir + path.sep)) {
        return { fileReady: false, fileName: resolved.fileName };
      }
      const stat = await fs.stat(realFile);
      return { fileReady: stat.isFile() && stat.size >= 64, fileName: resolved.fileName };
    } catch {
      return { fileReady: false, fileName: resolved.fileName };
    }
  }
  return { fileReady: false, fileName: defaultName };
}

const DESKTOP_RATE_WINDOW_MS = 15 * 60 * 1000;
const DESKTOP_RATE_MAX = 12;
const rateBuckets = new Map<string, number[]>();

function allowRateLimit(key: string, maxRequests: number, windowMs: number): boolean {
  const now = Date.now();
  const cutoff = now - windowMs;
  if (rateBuckets.size > 4000) {
    for (const [bucketKey, times] of rateBuckets.entries()) {
      const fresh = times.filter((t) => t > cutoff);
      if (fresh.length === 0) rateBuckets.delete(bucketKey);
      else rateBuckets.set(bucketKey, fresh);
    }
  }
  const existing = (rateBuckets.get(key) ?? []).filter((t) => t > cutoff);
  if (existing.length >= maxRequests) {
    rateBuckets.set(key, existing);
    return false;
  }
  existing.push(now);
  rateBuckets.set(key, existing);
  return true;
}

function allowDesktopActivationAttempt(key: string): boolean {
  return allowRateLimit(`desktop:${key}`, DESKTOP_RATE_MAX, DESKTOP_RATE_WINDOW_MS);
}

const GITHUB_AUTHORIZE_URL = 'https://github.com/login/oauth/authorize';
const GITHUB_TOKEN_URL = 'https://github.com/login/oauth/access_token';
const GITHUB_SCOPE = 'read:user repo';

const app = express();
app.set('trust proxy', 1);
app.use(
  express.json({
    limit: '4mb',
    verify: (req, _res, buf) => {
      (req as RawBodyRequest).rawBody = Buffer.from(buf);
    },
  }),
);
const clickFormParser = express.urlencoded({ extended: false, limit: '256kb' });
app.use(cookieParser());

const BASE_COOKIE_OPTIONS = {
  httpOnly: true,
  secure: true,
  sameSite: 'none' as const,
  path: '/',
};

const STATE_COOKIE_BASE = {
  httpOnly: true,
  secure: true,
  sameSite: 'none' as const,
  path: '/auth/callback',
};

function getTokenFromReq(req: express.Request): string | null {
  const sid = req.cookies?.[SESSION_COOKIE_NAME] as string | undefined;
  return getSessionToken(sid);
}

app.get('/api/auth/url', (_req, res) => {
  const clientId = process.env['GITHUB_CLIENT_ID'];
  const clientSecret = process.env['GITHUB_CLIENT_SECRET'];
  if (!clientId || !clientSecret) {
    res.status(400).json({
      error:
        'GitHub OAuth sozlanmagan. Settings > Secrets bo‘limiga GITHUB_CLIENT_ID va GITHUB_CLIENT_SECRET ni kiriting.',
      missingConfig: true,
    });
    return;
  }

  const { state, nonce } = createOAuthState();
  res.cookie(STATE_COOKIE_NAME, nonce, {
    ...STATE_COOKIE_BASE,
    maxAge: 10 * 60 * 1000,
  });

  const params = new URLSearchParams({
    client_id: clientId,
    redirect_uri: getRedirectUri('/auth/callback'),
    scope: GITHUB_SCOPE,
    state,
  });
  res.json({ url: `${GITHUB_AUTHORIZE_URL}?${params.toString()}` });
});

app.get(['/auth/callback', '/auth/callback/'], async (req, res) => {
  const error = typeof req.query['error'] === 'string' ? req.query['error'] : undefined;
  const code = typeof req.query['code'] === 'string' ? req.query['code'] : undefined;
  const state = typeof req.query['state'] === 'string' ? req.query['state'] : undefined;
  const stateNonce = req.cookies?.[STATE_COOKIE_NAME] as string | undefined;

  res.clearCookie(STATE_COOKIE_NAME, STATE_COOKIE_BASE);

  if (error || !code || !consumeOAuthState(state, stateNonce)) {
    res
      .status(400)
      .type('html')
      .send(renderOAuthCallbackHtml(false, error || 'OAuth state tekshiruvidan o‘tmadi'));
    return;
  }

  try {
    const tokenResp = await fetch(GITHUB_TOKEN_URL, {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/x-www-form-urlencoded',
      },
      body: new URLSearchParams({
        client_id: process.env['GITHUB_CLIENT_ID'] || '',
        client_secret: process.env['GITHUB_CLIENT_SECRET'] || '',
        code,
        redirect_uri: getRedirectUri('/auth/callback'),
      }),
    });

    const tokenData = (await tokenResp.json()) as {
      access_token?: string;
      error?: string;
      error_description?: string;
    };
    if (!tokenResp.ok || !tokenData.access_token) {
      throw new Error(tokenData.error_description || tokenData.error || 'Token almashinuvi muvaffaqiyatsiz tugadi');
    }

    const sessionId = crypto.randomBytes(32).toString('hex');
    saveSessionToken(sessionId, tokenData.access_token);
    res.cookie(SESSION_COOKIE_NAME, sessionId, {
      ...BASE_COOKIE_OPTIONS,
      maxAge: 7 * 24 * 60 * 60 * 1000,
    });
    res.type('html').send(renderOAuthCallbackHtml(true));
  } catch (err) {
    console.error('GitHub OAuth callback error:', err);
    res
      .status(500)
      .type('html')
      .send(
        renderOAuthCallbackHtml(
          false,
          err instanceof Error ? err.message : 'Token almashinuvida xatolik',
        ),
      );
  }
});

app.get('/api/auth/status', async (req, res) => {
  const oauthConfigured = Boolean(
    process.env['GITHUB_CLIENT_ID'] && process.env['GITHUB_CLIENT_SECRET'],
  );
  const sid = req.cookies?.[SESSION_COOKIE_NAME] as string | undefined;
  const token = getSessionToken(sid);

  if (!token) {
    res.json({ connected: false, oauthConfigured, user: null });
    return;
  }

  try {
    const user = await fetchAuthenticatedUser(token);
    res.json({ connected: true, oauthConfigured, user });
  } catch {
    deleteSessionToken(sid);
    res.clearCookie(SESSION_COOKIE_NAME, BASE_COOKIE_OPTIONS);
    res.json({ connected: false, oauthConfigured, user: null });
  }
});

app.post('/api/auth/logout', (req, res) => {
  if (!isAllowedRequestOrigin(req.headers.origin)) {
    res.status(403).json({ error: 'Ruxsat etilmagan manba (Origin)' });
    return;
  }
  const sid = req.cookies?.[SESSION_COOKIE_NAME] as string | undefined;
  deleteSessionToken(sid);
  res.clearCookie(SESSION_COOKIE_NAME, BASE_COOKIE_OPTIONS);
  res.json({ ok: true });
});

app.get('/api/github/repos', async (req, res) => {
  const token = getTokenFromReq(req);
  if (!token) {
    res.status(401).json({ error: 'Repozitoriylar ro‘yxati uchun GitHub akkauntingizni ulang.' });
    return;
  }
  try {
    const repos = await fetchUserRepos(token);
    res.json({ repos });
  } catch (err) {
    const status = (err as { status?: number }).status || 500;
    res.status(status === 502 || status === 503 ? 500 : status).json({
      error: err instanceof Error ? err.message : 'Repozitoriylarni yuklab bo‘lmadi',
    });
  }
});

app.get('/api/github/repo', async (req, res) => {
  const owner = typeof req.query['owner'] === 'string' ? req.query['owner'] : '';
  const repo = typeof req.query['repo'] === 'string' ? req.query['repo'] : '';
  const token = getTokenFromReq(req);
  try {
    const [details, branches] = await Promise.all([
      fetchRepoDetails(owner, repo, token),
      fetchRepoBranches(owner, repo, token),
    ]);
    res.json({ repo: details, branches });
  } catch (err) {
    const status = (err as { status?: number }).status || 400;
    res.status(status >= 500 ? 500 : status).json({
      error: err instanceof Error ? err.message : 'Repozitoriy ma’lumotlarini olib bo‘lmadi',
    });
  }
});

app.get('/api/github/tree', async (req, res) => {
  const owner = typeof req.query['owner'] === 'string' ? req.query['owner'] : '';
  const repo = typeof req.query['repo'] === 'string' ? req.query['repo'] : '';
  const branch = typeof req.query['branch'] === 'string' ? req.query['branch'] : 'main';
  const token = getTokenFromReq(req);
  try {
    const tree = await fetchRepoTree(owner, repo, branch, token);
    res.json(tree);
  } catch (err) {
    const status = (err as { status?: number }).status || 400;
    res.status(status >= 500 ? 500 : status).json({
      error: err instanceof Error ? err.message : 'Fayllar daraxtini olib bo‘lmadi',
    });
  }
});

app.get('/api/github/file', async (req, res) => {
  const owner = typeof req.query['owner'] === 'string' ? req.query['owner'] : '';
  const repo = typeof req.query['repo'] === 'string' ? req.query['repo'] : '';
  const branch = typeof req.query['branch'] === 'string' ? req.query['branch'] : 'main';
  const filePath = typeof req.query['path'] === 'string' ? req.query['path'] : '';
  const token = getTokenFromReq(req);
  try {
    const file = await fetchFileContent(owner, repo, filePath, branch, token);
    res.json(file);
  } catch (err) {
    const status = (err as { status?: number }).status || 400;
    res.status(status >= 500 ? 500 : status).json({
      error: err instanceof Error ? err.message : 'Fayl tarkibini o‘qib bo‘lmadi',
    });
  }
});

function validateCookieOriginIfAuthenticated(req: express.Request): boolean {
  const sid = req.cookies?.[SESSION_COOKIE_NAME] as string | undefined;
  if (!sid) return true;
  return isAllowedRequestOrigin(req.headers.origin);
}

interface LocalProjectInput {
  name?: string;
  files?: LocalUploadedFile[];
}

app.post('/api/ai/audit', requireAuth, async (req: AuthRequest, res) => {
  if (!validateCookieOriginIfAuthenticated(req)) {
    res.status(403).json({ error: 'Ruxsat etilmagan manba (Origin)' });
    return;
  }
  if (!allowRateLimit(`ai:${req.user!.uid}`, 30, 15 * 60 * 1000)) {
    res.status(429).json({ error: 'AI so‘rovlar limiti to‘ldi. 15 daqiqadan so‘ng urinib ko‘ring.' });
    return;
  }
  const { owner, repo, branch, focusPaths, localProject } = req.body as {
    owner?: string;
    repo?: string;
    branch?: string;
    focusPaths?: string[];
    localProject?: LocalProjectInput;
  };

  const hasLocal = Boolean(localProject && Array.isArray(localProject.files) && localProject.files.length > 0);
  if (!hasLocal && (!owner || !repo)) {
    res.status(400).json({ error: 'Repozitoriy yoki mahalliy loyiha fayllari ko‘rsatilishi shart.' });
    return;
  }

  try {
    const focus = Array.isArray(focusPaths) ? focusPaths.slice(0, 5) : [];
    const context = hasLocal
      ? buildLocalRepoContext(localProject?.name || 'Mahalliy Loyiha', localProject?.files || [], focus)
      : await collectRepoContext(owner!, repo!, branch, getTokenFromReq(req), focus);

    const audit = await runFullRepoAudit(context);
    res.json({
      audit,
      meta: {
        analyzedFilesCount: context.files.length,
        totalFilesCount: context.totalFilesCount,
        analyzedFilePaths: context.files.map((f) => f.path),
      },
    });
  } catch (err) {
    console.error('Audit error:', err);
    res.status(500).json({
      error: err instanceof Error ? err.message : 'Loyiha auditida xatolik yuz berdi',
    });
  }
});

app.post('/api/ai/feature', requireAuth, async (req: AuthRequest, res) => {
  if (!validateCookieOriginIfAuthenticated(req)) {
    res.status(403).json({ error: 'Ruxsat etilmagan manba (Origin)' });
    return;
  }
  if (!allowRateLimit(`ai:${req.user!.uid}`, 30, 15 * 60 * 1000)) {
    res.status(429).json({ error: 'AI so‘rovlar limiti to‘ldi. 15 daqiqadan so‘ng urinib ko‘ring.' });
    return;
  }
  const { owner, repo, branch, featurePrompt, targetEnvironment, localProject } = req.body as {
    owner?: string;
    repo?: string;
    branch?: string;
    featurePrompt?: string;
    targetEnvironment?: string;
    localProject?: LocalProjectInput;
  };

  const hasLocal = Boolean(localProject && Array.isArray(localProject.files) && localProject.files.length > 0);
  if (!featurePrompt?.trim() || (!hasLocal && (!owner || !repo))) {
    res.status(400).json({ error: 'Loyiha va yangi funksiya tavsifi kiritilishi shart.' });
    return;
  }

  try {
    const context = hasLocal
      ? buildLocalRepoContext(localProject?.name || 'Mahalliy Loyiha', localProject?.files || [])
      : await collectRepoContext(owner!, repo!, branch, getTokenFromReq(req));
    const plan = await generateFeatureExtension(
      context,
      featurePrompt.trim(),
      (targetEnvironment || '').trim(),
    );
    res.json({ plan });
  } catch (err) {
    console.error('Feature generation error:', err);
    res.status(500).json({
      error: err instanceof Error ? err.message : 'Yangi funksiya rejasini yaratib bo‘lmadi',
    });
  }
});

app.post('/api/ai/chat', requireAuth, async (req: AuthRequest, res) => {
  if (!validateCookieOriginIfAuthenticated(req)) {
    res.status(403).json({ error: 'Ruxsat etilmagan manba (Origin)' });
    return;
  }
  if (!allowRateLimit(`ai:${req.user!.uid}`, 30, 15 * 60 * 1000)) {
    res.status(429).json({ error: 'AI so‘rovlar limiti to‘ldi. 15 daqiqadan so‘ng urinib ko‘ring.' });
    return;
  }
  const { owner, repo, branch, question, history, focusPaths, localProject } = req.body as {
    owner?: string;
    repo?: string;
    branch?: string;
    question?: string;
    history?: ChatHistoryTurn[];
    focusPaths?: string[];
    localProject?: LocalProjectInput;
  };

  const hasLocal = Boolean(localProject && Array.isArray(localProject.files) && localProject.files.length > 0);
  if (!question?.trim() || (!hasLocal && (!owner || !repo))) {
    res.status(400).json({ error: 'Savol matni va loyiha kiritilishi shart.' });
    return;
  }

  try {
    const focus = Array.isArray(focusPaths) ? focusPaths.slice(0, 5) : [];
    const context = hasLocal
      ? buildLocalRepoContext(localProject?.name || 'Mahalliy Loyiha', localProject?.files || [], focus)
      : await collectRepoContext(owner!, repo!, branch, getTokenFromReq(req), focus);
    const answer = await answerRepoQuestion(
      context,
      Array.isArray(history) ? history : [],
      question.trim(),
    );
    res.json({ answer });
  } catch (err) {
    console.error('Chat error:', err);
    res.status(500).json({
      error: err instanceof Error ? err.message : 'Savolga javob olib bo‘lmadi',
    });
  }
});

const STUDIO_AI_DIR = path.resolve('studio-AI');
const WORKSPACE_IGNORE_DIRS = new Set(['.git', '__pycache__', '.venv', 'venv', 'node_modules', 'dist']);

async function collectStudioAiFiles(dir: string, rootDir: string): Promise<LocalUploadedFile[]> {
  const entries = await fs.readdir(dir, { withFileTypes: true });
  entries.sort((a, b) => a.name.localeCompare(b.name));
  const files: LocalUploadedFile[] = [];
  for (const entry of entries) {
    if (WORKSPACE_IGNORE_DIRS.has(entry.name)) continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      files.push(...(await collectStudioAiFiles(full, rootDir)));
    } else if (entry.isFile()) {
      const stat = await fs.stat(full);
      if (stat.size > 250_000) continue;
      const buf = await fs.readFile(full);
      if (buf.includes(0)) continue;
      const rel = path.relative(rootDir, full).replace(/\\/g, '/');
      files.push({
        path: rel,
        size: stat.size,
        content: buf.toString('utf8'),
      });
    }
  }
  return files;
}

app.get('/api/studio-ai/workspace', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ error: 'Loyiha manba kodlari faqat loyiha egasi uchun ochiq.' });
      return;
    }
    const stat = await fs.stat(STUDIO_AI_DIR);
    if (!stat.isDirectory()) {
      res.status(404).json({ error: 'studio-AI loyiha papkasi topilmadi.' });
      return;
    }
    const files = await collectStudioAiFiles(STUDIO_AI_DIR, STUDIO_AI_DIR);
    res.json({ name: 'studio-AI', files });
  } catch (err) {
    handleStudioApiError(res, err);
  }
});

const execFileAsync = promisify(execFile);

async function readStudioAiText(relPath: string): Promise<string> {
  const resolved = path.resolve(STUDIO_AI_DIR, relPath);
  if (resolved !== STUDIO_AI_DIR && !resolved.startsWith(STUDIO_AI_DIR + path.sep)) {
    throw new Error('Ruxsat etilmagan fayl yo‘li.');
  }
  return fs.readFile(resolved, 'utf8');
}

function parseInlineYamlList(raw: string): string[] {
  const trimmed = raw.trim().replace(/^\[/, '').replace(/\]$/, '');
  if (!trimmed) return [];
  return trimmed
    .split(',')
    .map((item) => item.trim().replace(/^["']|["']$/g, ''))
    .filter(Boolean);
}

function parseCreativeProfilesYaml(yamlText: string) {
  const defaultMatch = yamlText.match(/^default_profile:\s*([a-zA-Z0-9_-]+)/m);
  const defaultProfile = defaultMatch ? defaultMatch[1] : 'wedding_cinematic';
  const lines = yamlText.split(/\r?\n/);
  const blocks: Array<{ id: string; fields: Record<string, string> }> = [];
  let inProfiles = false;
  let current: { id: string; fields: Record<string, string> } | null = null;

  for (const line of lines) {
    if (/^profiles:\s*$/.test(line)) {
      inProfiles = true;
      continue;
    }
    if (!inProfiles) continue;
    if (/^\S/.test(line) && !line.trim().startsWith('#')) break;

    const headerMatch = line.match(/^  ([a-zA-Z0-9_-]+):\s*$/);
    if (headerMatch) {
      current = { id: headerMatch[1], fields: {} };
      blocks.push(current);
      continue;
    }
    if (!current) continue;
    const fieldMatch = line.match(/^    ([a-zA-Z0-9_]+):\s*(.+)$/);
    if (fieldMatch) {
      current.fields[fieldMatch[1]] = fieldMatch[2].trim().replace(/^["']|["']$/g, '');
    }
  }

  const profiles = blocks.map(({ id, fields }) => {
    const fpsNum = Number(fields['fps_num'] || 25);
    const fpsDen = Number(fields['fps_den'] || 1);
    const fpsValue = fpsDen > 0 ? fpsNum / fpsDen : fpsNum;
    const width = fields['width'] || '1920';
    const height = fields['height'] || '1080';
    return {
      id: fields['profile_id'] || id,
      name: fields['name'] || id,
      projectType: fields['project_type'] || 'custom',
      description: fields['description'] || '',
      aspectRatio: fields['aspect_ratio'] || '16:9',
      resolution: `${width}×${height}`,
      fps: Number.isInteger(fpsValue) ? String(fpsValue) : fpsValue.toFixed(2),
      shotMin: Number(fields['shot_min_seconds'] || 2),
      shotMax: Number(fields['shot_max_seconds'] || 6),
      cutOn: fields['cut_on'] || 'beat',
      transition: fields['transition'] || 'cut',
      musicSync: fields['music_sync'] === 'true',
      colorLook: fields['color_look'] || 'natural',
      analysisModules: parseInlineYamlList(fields['analysis_modules'] || ''),
      timelineTracks: parseInlineYamlList(fields['timeline_tracks'] || ''),
    };
  });

  return { defaultProfile, profiles };
}

async function scanStudioAiStats(dir: string, rootDir: string) {
  let totalFiles = 0;
  let pythonFiles = 0;
  let testFiles = 0;
  const webPages: Array<{ route: string; filePath: string }> = [];

  async function walk(currentDir: string): Promise<void> {
    const entries = await fs.readdir(currentDir, { withFileTypes: true });
    for (const entry of entries) {
      if (WORKSPACE_IGNORE_DIRS.has(entry.name)) continue;
      const full = path.join(currentDir, entry.name);
      if (entry.isDirectory()) {
        await walk(full);
      } else if (entry.isFile()) {
        totalFiles += 1;
        const rel = path.relative(rootDir, full).replace(/\\/g, '/');
        if (rel.endsWith('.py')) {
          pythonFiles += 1;
          if (rel.includes('/tests/') || path.basename(rel).startsWith('test_')) {
            testFiles += 1;
          }
        }
        if (rel.startsWith('web/src/app/') && rel.endsWith('/page.tsx')) {
          const inner = rel.slice('web/src/app'.length, -'/page.tsx'.length);
          webPages.push({ route: inner || '/', filePath: rel });
        }
      }
    }
  }

  await walk(dir);
  webPages.sort((a, b) => a.route.localeCompare(b.route));
  return { totalFiles, pythonFiles, testFiles, webPages };
}

app.get('/api/studio-ai/overview', async (_req, res) => {
  try {
    const [yamlText, cloudMain, sqlSchema, manifestXml, stats] = await Promise.all([
      readStudioAiText('configs/creative_profiles.yaml'),
      readStudioAiText('cloud/app/main.py'),
      readStudioAiText('cloud/sql/001_initial.sql'),
      readStudioAiText('premiere-extension/CSXS/manifest.xml'),
      scanStudioAiStats(STUDIO_AI_DIR, STUDIO_AI_DIR),
    ]);

    const { defaultProfile, profiles } = parseCreativeProfilesYaml(yamlText);

    const capabilities: Array<{ id: string; label: string; category: 'profile' | 'engine' }> = [];
    const capRegex =
      /\{"id":\s*"([^"]+)",\s*"label":\s*"([^"]+)",\s*"category":\s*"(profile|engine)"\}/g;
    for (const match of cloudMain.matchAll(capRegex)) {
      capabilities.push({
        id: match[1],
        label: match[2],
        category: match[3] as 'profile' | 'engine',
      });
    }

    const apiRoutes: Array<{ method: string; path: string }> = [];
    const routeRegex = /@app\.(get|post|put|delete)\(\s*["']([^"']+)["']/g;
    for (const match of cloudMain.matchAll(routeRegex)) {
      apiRoutes.push({ method: match[1].toUpperCase(), path: match[2] });
    }

    const dbTables: string[] = [];
    const tableRegex = /CREATE TABLE IF NOT EXISTS\s+([a-zA-Z0-9_]+)/g;
    for (const match of sqlSchema.matchAll(tableRegex)) {
      dbTables.push(match[1]);
    }

    const bundleId = manifestXml.match(/ExtensionBundleId="([^"]+)"/)?.[1] || '';
    const bundleVersion = manifestXml.match(/ExtensionBundleVersion="([^"]+)"/)?.[1] || '1.0.0';
    const menuTitle = manifestXml.match(/<Menu>([^<]+)<\/Menu>/)?.[1] || 'Studio AI';
    const premiereRange =
      manifestXml.match(/<Host Name="PPRO" Version="([^"]+)"\/>/)?.[1] || '[22.0,99.9]';

    const telegram = await resolveTelegramBotProfile(false);

    res.json({
      version: '1.0.0',
      owner: 'Karimov Production',
      defaultProfile,
      counts: {
        totalFiles: stats.totalFiles,
        pythonFiles: stats.pythonFiles,
        testFiles: stats.testFiles,
        webPages: stats.webPages.length,
        apiRoutes: apiRoutes.length,
        dbTables: dbTables.length,
        profiles: profiles.length,
      },
      billing: {
        trialDays: 3,
        yearlyPriceUsd: 19,
        monthlyPriceUsd: 5,
        addonPackPriceUsd: 9,
        monthlyAddonPackPriceUsd: 2,
        usdToUzsRate: getUsdToUzsRate(),
        baseSlots: 3,
        addonIncrement: 3,
        maxSlots: 12,
        creditsCarryover: true,
        onlinePaymentsEnabled: isOnlinePaymentsEnabled(),
        providers: getBillingProvidersStatus(),
      },
      cep: {
        bundleId,
        version: bundleVersion,
        menuTitle,
        premiereRange,
        manifestPath: 'premiere-extension/CSXS/manifest.xml',
      },
      telegram,
      profiles,
      capabilities,
      apiRoutes,
      dbTables,
      webPages: stats.webPages,
    });
  } catch (err) {
    res.status(500).json({
      error: err instanceof Error ? err.message : 'Studio AI ma’lumotlarini yuklab bo‘lmadi.',
    });
  }
});

async function runFixedCheck(
  name: string,
  command: string,
  args: string[],
  successFallback: string,
) {
  try {
    const { stdout } = await execFileAsync(command, args, {
      cwd: process.cwd(),
      timeout: 15_000,
      maxBuffer: 512 * 1024,
      shell: false,
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
    });
    const text = stdout.trim().split(/\r?\n/).filter(Boolean).slice(-1)[0] || successFallback;
    return { name, ok: true, detail: text.slice(0, 240) };
  } catch (err) {
    const e = err as { stderr?: string; stdout?: string; message?: string };
    const detail = (e.stderr || e.stdout || e.message || 'Tekshiruvda xatolik').trim();
    return { name, ok: false, detail: detail.slice(0, 240) };
  }
}

app.post('/api/studio-ai/verify', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'staff' && account.role !== 'owner') {
      res.status(403).json({ detail: 'Tizim tekshiruvi faqat xodim yoki loyiha egasi uchun ochiq.' });
      return;
    }
  } catch (error) {
    handleStudioApiError(res, error);
    return;
  }
  const started = Date.now();
  const checks = await Promise.all([
    runFixedCheck(
      'Sintetik E2E, Bridge va to‘lov imzolari',
      'python3',
      [path.join(STUDIO_AI_DIR, 'tools', 'synthetic_e2e_verify.py')],
      'Muvaffaqiyatli yakunlandi',
    ),
    runFixedCheck(
      'Premiere CEP main.js sintaksisi',
      'node',
      ['--check', path.join(STUDIO_AI_DIR, 'premiere-extension', 'main.js')],
      'Sintaksis xatosi yo‘q',
    ),
    runFixedCheck(
      'Premiere CEP CSInterface.js sintaksisi',
      'node',
      ['--check', path.join(STUDIO_AI_DIR, 'premiere-extension', 'CSInterface.js')],
      'Sintaksis xatosi yo‘q',
    ),
  ]);
  res.json({
    ok: checks.every((c) => c.ok),
    durationMs: Date.now() - started,
    checks,
  });
});

function handleStudioApiError(res: express.Response, error: unknown): void {
  if (error instanceof DomainError) {
    res.status(error.status).json({ detail: error.message });
    return;
  }
  const message =
    error instanceof Error ? error.message : 'Serverda kutilmagan xatolik yuz berdi.';
  res.status(500).json({ detail: message });
}

async function resolveCurrentAccount(req: AuthRequest) {
  const decoded = req.user!;
  return syncFirebaseUser({
    uid: decoded.uid,
    email: decoded.email ?? '',
    fullName: typeof decoded.name === 'string' ? decoded.name : '',
    emailVerified: Boolean(decoded.email_verified),
  });
}

async function handleLatestRelease(req: express.Request, res: express.Response): Promise<void> {
  const channel = req.query['channel'] === 'beta' ? 'beta' : 'stable';
  try {
    const release = await getLatestRelease(channel);
    const base = release ?? {
      id: 'default',
      channel,
      version: '1.0.0',
      downloadUrl: `/downloads/StudioAI-Setup-1.0.0-${channel}-win64.exe`,
      sha256: '',
      sizeBytes: 0,
      publishedAt: '',
    };
    const availability = await inspectReleaseAvailability(base.downloadUrl, base.version);
    res.json({
      release: {
        ...base,
        fileName: availability.fileName,
        fileReady: availability.fileReady && Boolean(base.sha256),
      },
    });
  } catch (error) {
    handleStudioApiError(res, error);
  }
}

app.get('/api/health', (_req, res) => {
  res.json({ ok: true, service: 'studio-ai', version: '1.0.0' });
});

app.get('/api/studio/releases/latest', handleLatestRelease);
app.get('/api/v1/releases/latest', handleLatestRelease);

app.post('/api/studio/desktop/activate', async (req, res) => {
  const email = typeof req.body?.email === 'string' ? req.body.email.trim().toLowerCase() : '';
  const ip = req.ip || 'unknown';
  if (!allowDesktopActivationAttempt(`${ip}:${email}`)) {
    res.status(429).json({
      detail: 'Juda ko‘p urinish. 15 daqiqadan so‘ng qayta urinib ko‘ring.',
    });
    return;
  }
  try {
    const result = await desktopActivateLicense({
      email,
      activationKey: typeof req.body?.activationKey === 'string' ? req.body.activationKey : '',
      deviceId: typeof req.body?.deviceId === 'string' ? req.body.deviceId : '',
      deviceName:
        typeof req.body?.deviceName === 'string' ? req.body.deviceName : 'Windows Workstation',
    });
    res.json(result);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/desktop/status', async (req, res) => {
  const email = typeof req.body?.email === 'string' ? req.body.email.trim().toLowerCase() : '';
  const ip = req.ip || 'unknown';
  if (!allowRateLimit(`desktop-status:${ip}:${email}`, 30, 15 * 60 * 1000)) {
    res.status(429).json({
      detail: 'Juda ko‘p tekshiruv so‘rovi. Keyinroq qayta urinib ko‘ring.',
    });
    return;
  }
  try {
    const result = await desktopCheckLicenseStatus({
      email,
      activationKey: typeof req.body?.activationKey === 'string' ? req.body.activationKey : '',
      deviceId: typeof req.body?.deviceId === 'string' ? req.body.deviceId : '',
    });
    res.json(result);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

function resolveTrustedAppBaseUrl(req: express.Request): string {
  const configured = (process.env['APP_URL'] || '').trim().replace(/\/+$/, '');
  if (configured && configured.startsWith('https://')) {
    try {
      return new URL(configured).origin;
    } catch {
      // Fallback below.
    }
  }
  const rawHost = String(req.headers['x-forwarded-host'] || req.headers.host || '127.0.0.1:3000')
    .split(',')[0]
    .trim();
  const isLoopback = /^((127\.0\.0\.1)|(localhost))(:\d+)?$/i.test(rawHost);
  const proto = isLoopback ? 'http' : 'https';
  return `${proto}://${rawHost}`;
}

app.get('/api/v1/billing/providers', (_req, res) => {
  res.json({
    onlinePaymentsEnabled: isOnlinePaymentsEnabled(),
    currencyBase: 'USD',
    usdToUzsRate: getUsdToUzsRate(),
    yearlyPriceUsd: 19,
    monthlyPriceUsd: 5,
    addonPackPriceUsd: 9,
    monthlyAddonPackPriceUsd: 2,
    providers: getBillingProvidersStatus(),
  });
});

app.post('/api/studio/billing/checkout', requireAuth, async (req: AuthRequest, res) => {
  if (!isOnlinePaymentsEnabled()) {
    res.status(503).json({
      detail:
        'Onlayn to‘lov tizimlari vaqtinchalik to‘xtatilgan. Hozircha 3 kunlik sinov yoki administrator orqali obuna faollashtiriladi.',
      temporarilyDisabled: true,
    });
    return;
  }
  const ip = req.ip || 'unknown';
  if (!allowRateLimit(`checkout:${ip}:${req.user!.uid}`, 12, 15 * 60 * 1000)) {
    res.status(429).json({ detail: 'Juda ko‘p to‘lov urinishi. Birozdan so‘ng qayta urinib ko‘ring.' });
    return;
  }
  const rawProvider = typeof req.body?.provider === 'string' ? req.body.provider.trim().toLowerCase() : '';
  if (rawProvider !== 'click' && rawProvider !== 'payme' && rawProvider !== 'stripe') {
    res.status(400).json({ detail: 'To‘lov tizimi noto‘g‘ri (click, payme yoki stripe tanlang).' });
    return;
  }
  const provider: PaymentProviderId = rawProvider;
  const plan: 'monthly' | 'yearly' = req.body?.plan === 'monthly' ? 'monthly' : 'yearly';
  const addonPacks = Number(req.body?.addonPacks ?? 0);
  const selectedFeatures = Array.isArray(req.body?.selectedFeatures)
    ? req.body.selectedFeatures.filter((f: unknown): f is string => typeof f === 'string')
    : [];

  const env = getPaymentEnv();
  if (provider === 'click' && !(env.clickMerchantId && env.clickServiceId && env.clickSecretKey)) {
    res.status(503).json({
      detail: 'Click to‘lov kalitlari hali server sozlamalariga kiritilmagan. Hozircha admin orqali faollashtiring.',
      missingConfig: true,
    });
    return;
  }
  if (provider === 'payme' && !(env.paymeMerchantId && env.paymeMerchantKey)) {
    res.status(503).json({
      detail: 'Payme to‘lov kalitlari hali server sozlamalariga kiritilmagan. Hozircha admin orqali faollashtiring.',
      missingConfig: true,
    });
    return;
  }
  if (provider === 'stripe' && !(env.stripeSecretKey && env.stripeWebhookSecret)) {
    res.status(503).json({
      detail: 'Stripe to‘lov kalitlari hali server sozlamalariga kiritilmagan. Hozircha admin orqali faollashtiring.',
      missingConfig: true,
    });
    return;
  }

  try {
    const account = await resolveCurrentAccount(req);
    const { order, pricing } = await createPaymentOrder({
      userId: account.id,
      actorEmail: account.email,
      provider,
      plan,
      addonPacks,
      selectedFeatures,
    });
    const baseUrl = resolveTrustedAppBaseUrl(req);
    const returnUrl = `${baseUrl}/#/licenses`;

    let checkoutUrl: string;
    if (provider === 'click') {
      checkoutUrl = buildClickCheckoutUrl({
        serviceId: env.clickServiceId,
        merchantId: env.clickMerchantId,
        orderId: order.id,
        amountUzs: pricing.amountUzs,
        returnUrl,
      });
    } else if (provider === 'payme') {
      checkoutUrl = buildPaymeCheckoutUrl({
        merchantId: env.paymeMerchantId,
        orderId: order.id,
        amountUzs: pricing.amountUzs,
        returnUrl,
      });
    } else {
      const session = await createStripeCheckoutSession({
        secretKey: env.stripeSecretKey,
        orderId: order.id,
        customerEmail: account.email,
        plan,
        maxSlots: pricing.maxSlots,
        amountUsd: pricing.amountUsd,
        successUrl: `${baseUrl}/#/licenses`,
        cancelUrl: `${baseUrl}/#/pricing`,
      });
      checkoutUrl = session.url;
    }

    res.json({
      ok: true,
      orderId: order.id,
      provider,
      plan,
      maxSlots: pricing.maxSlots,
      amountUsd: pricing.amountUsd,
      amountUzs: pricing.amountUzs,
      checkoutUrl,
    });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

async function handleClickWebhook(
  req: express.Request,
  res: express.Response,
  expectedAction: '0' | '1',
): Promise<void> {
  const env = getPaymentEnv();
  const body = (req.body ?? {}) as Record<string, unknown>;
  const clickTransId = String(body['click_trans_id'] ?? '').trim();
  const serviceId = String(body['service_id'] ?? '').trim();
  const merchantTransId = String(body['merchant_trans_id'] ?? '').trim();
  const merchantPrepareId = String(body['merchant_prepare_id'] ?? '').trim();
  const amountRaw = String(body['amount'] ?? '').trim();
  const action = String(body['action'] ?? '').trim();
  const signTime = String(body['sign_time'] ?? '').trim();
  const signString = String(body['sign_string'] ?? '').trim();
  const upstreamError = Number(body['error'] ?? 0);

  if (!isOnlinePaymentsEnabled()) {
    res.status(503).json({ error: -8, error_note: 'Onlayn to‘lovlar vaqtinchalik to‘xtatilgan' });
    return;
  }
  if (!env.clickSecretKey || !env.clickServiceId) {
    res.status(503).json({ error: -8, error_note: 'Click webhook sozlanmagan' });
    return;
  }
  if (
    action !== expectedAction ||
    serviceId !== env.clickServiceId ||
    !verifyClickSignature({
      clickTransId,
      serviceId,
      secretKey: env.clickSecretKey,
      merchantTransId,
      merchantPrepareId,
      amount: amountRaw,
      action,
      signTime,
      suppliedSign: signString,
    })
  ) {
    res.json({
      click_trans_id: clickTransId,
      merchant_trans_id: merchantTransId,
      error: -1,
      error_note: 'SIGN CHECK FAILED',
    });
    return;
  }

  try {
    const order = await getPaymentOrderById(merchantTransId);
    if (!order || order.provider !== 'click') {
      res.json({
        click_trans_id: clickTransId,
        merchant_trans_id: merchantTransId,
        error: -5,
        error_note: 'Order does not exist',
      });
      return;
    }
    const paidAmount = Number(amountRaw);
    if (!Number.isFinite(paidAmount) || Math.abs(paidAmount - order.amountUzs) > 0.01) {
      res.json({
        click_trans_id: clickTransId,
        merchant_trans_id: merchantTransId,
        error: -2,
        error_note: 'Incorrect parameter amount',
      });
      return;
    }
    if (order.status === 'cancelled') {
      res.json({
        click_trans_id: clickTransId,
        merchant_trans_id: merchantTransId,
        error: -9,
        error_note: 'Transaction cancelled',
      });
      return;
    }

    if (expectedAction === '0') {
      if (order.status === 'paid') {
        res.json({
          click_trans_id: clickTransId,
          merchant_trans_id: merchantTransId,
          error: -4,
          error_note: 'Already paid',
        });
        return;
      }
      if (order.status === 'pending') {
        await markOrderPrepared({
          orderId: order.id,
          provider: 'click',
          providerTransId: clickTransId,
          createdAtMs: Date.now(),
        });
      }
      res.json({
        click_trans_id: clickTransId,
        merchant_trans_id: merchantTransId,
        merchant_prepare_id: order.providerPrepareId,
        error: 0,
        error_note: 'Success',
      });
      return;
    }

    if (merchantPrepareId && Number(merchantPrepareId) !== order.providerPrepareId) {
      res.json({
        click_trans_id: clickTransId,
        merchant_trans_id: merchantTransId,
        error: -6,
        error_note: 'Transaction does not exist',
      });
      return;
    }
    if (upstreamError < 0) {
      await cancelPaymentOrder({ orderId: order.id, provider: 'click', reason: upstreamError });
      res.json({
        click_trans_id: clickTransId,
        merchant_trans_id: merchantTransId,
        merchant_confirm_id: order.providerPrepareId,
        error: -9,
        error_note: 'Transaction cancelled',
      });
      return;
    }
    if (order.status === 'paid') {
      res.json({
        click_trans_id: clickTransId,
        merchant_trans_id: merchantTransId,
        merchant_confirm_id: order.providerPrepareId,
        error: -4,
        error_note: 'Already paid',
      });
      return;
    }
    await fulfillPaidOrder({
      orderId: order.id,
      provider: 'click',
      providerTransId: clickTransId,
    });
    res.json({
      click_trans_id: clickTransId,
      merchant_trans_id: merchantTransId,
      merchant_confirm_id: order.providerPrepareId,
      error: 0,
      error_note: 'Success',
    });
  } catch (error) {
    console.error('Click webhook error:', error);
    res.status(500).json({ error: -7, error_note: 'Failed to update user' });
  }
}

app.post('/api/v1/webhooks/click/prepare', clickFormParser, (req, res) => {
  void handleClickWebhook(req, res, '0');
});

app.post('/api/v1/webhooks/click/complete', clickFormParser, (req, res) => {
  void handleClickWebhook(req, res, '1');
});

app.post('/api/v1/webhooks/payme', async (req, res) => {
  const rpcId = req.body?.id ?? null;
  const env = getPaymentEnv();
  const rpcError = (code: number, messageUz: string) => {
    res.json({ jsonrpc: '2.0', id: rpcId, error: { code, message: { uz: messageUz, en: messageUz } } });
  };
  if (!isOnlinePaymentsEnabled()) {
    rpcError(-32504, 'Onlayn to‘lovlar vaqtinchalik to‘xtatilgan');
    return;
  }
  if (!verifyPaymeBasicAuth(req.headers.authorization, env.paymeMerchantKey)) {
    rpcError(-32504, 'Avtorizatsiya xatosi');
    return;
  }
  const method = typeof req.body?.method === 'string' ? req.body.method : '';
  const params = (req.body?.params ?? {}) as Record<string, unknown>;
  const accountObj = (params['account'] ?? {}) as Record<string, unknown>;
  const orderId = String(accountObj['order_id'] ?? '').trim();
  const transId = String(params['id'] ?? '').trim();
  const amountTiyin = Number(params['amount'] ?? 0);

  try {
    if (method === 'CheckPerformTransaction') {
      const order = await getPaymentOrderById(orderId);
      if (!order || order.provider !== 'payme') {
        rpcError(-31050, 'Buyurtma topilmadi');
        return;
      }
      if (order.status !== 'pending' && order.status !== 'prepared') {
        rpcError(-31051, 'Buyurtma to‘lov uchun yopiq');
        return;
      }
      if (!Number.isFinite(amountTiyin) || Math.round(amountTiyin) !== order.amountUzs * 100) {
        rpcError(-31001, 'To‘lov summasi noto‘g‘ri');
        return;
      }
      res.json({ jsonrpc: '2.0', id: rpcId, result: { allow: true } });
      return;
    }

    if (method === 'CreateTransaction') {
      if (!transId) {
        rpcError(-32602, 'Tranzaksiya ID bo‘sh');
        return;
      }
      const existingByTrans = await getPaymentOrderByProviderTransId('payme', transId);
      if (existingByTrans) {
        if (existingByTrans.status === 'prepared') {
          res.json({
            jsonrpc: '2.0',
            id: rpcId,
            result: {
              create_time: existingByTrans.providerCreatedAtMs,
              transaction: existingByTrans.id,
              state: 1,
            },
          });
          return;
        }
        rpcError(-31008, 'Tranzaksiya holati mos emas');
        return;
      }
      const order = await getPaymentOrderById(orderId);
      if (!order || order.provider !== 'payme') {
        rpcError(-31050, 'Buyurtma topilmadi');
        return;
      }
      if (!Number.isFinite(amountTiyin) || Math.round(amountTiyin) !== order.amountUzs * 100) {
        rpcError(-31001, 'To‘lov summasi noto‘g‘ri');
        return;
      }
      const createdAtMs = Number(params['time']) || Date.now();
      const prepared = await markOrderPrepared({
        orderId: order.id,
        provider: 'payme',
        providerTransId: transId,
        createdAtMs,
      });
      if (!prepared) {
        rpcError(-31051, 'Buyurtma boshqa tranzaksiyada band');
        return;
      }
      res.json({
        jsonrpc: '2.0',
        id: rpcId,
        result: { create_time: prepared.providerCreatedAtMs, transaction: prepared.id, state: 1 },
      });
      return;
    }

    if (method === 'PerformTransaction') {
      const order = await getPaymentOrderByProviderTransId('payme', transId);
      if (!order) {
        rpcError(-31003, 'Tranzaksiya topilmadi');
        return;
      }
      if (order.status === 'paid') {
        res.json({
          jsonrpc: '2.0',
          id: rpcId,
          result: {
            transaction: order.id,
            perform_time: order.providerPerformedAtMs,
            state: 2,
          },
        });
        return;
      }
      if (order.status !== 'prepared') {
        rpcError(-31008, 'Tranzaksiyani yakunlab bo‘lmaydi');
        return;
      }
      const result = await fulfillPaidOrder({
        orderId: order.id,
        provider: 'payme',
        providerTransId: transId,
      });
      res.json({
        jsonrpc: '2.0',
        id: rpcId,
        result: {
          transaction: order.id,
          perform_time: result.order?.providerPerformedAtMs ?? Date.now(),
          state: 2,
        },
      });
      return;
    }

    if (method === 'CancelTransaction') {
      const order = await getPaymentOrderByProviderTransId('payme', transId);
      if (!order) {
        rpcError(-31003, 'Tranzaksiya topilmadi');
        return;
      }
      const reason = typeof params['reason'] === 'number' ? params['reason'] : null;
      const cancelled = await cancelPaymentOrder({ orderId: order.id, provider: 'payme', reason });
      const state = (cancelled?.providerPerformedAtMs ?? 0) > 0 ? -2 : -1;
      res.json({
        jsonrpc: '2.0',
        id: rpcId,
        result: {
          transaction: order.id,
          cancel_time: cancelled?.providerCancelledAtMs ?? Date.now(),
          state,
        },
      });
      return;
    }

    if (method === 'CheckTransaction') {
      const order = await getPaymentOrderByProviderTransId('payme', transId);
      if (!order) {
        rpcError(-31003, 'Tranzaksiya topilmadi');
        return;
      }
      const state =
        order.status === 'paid'
          ? 2
          : order.status === 'prepared'
            ? 1
            : order.providerPerformedAtMs > 0
              ? -2
              : -1;
      res.json({
        jsonrpc: '2.0',
        id: rpcId,
        result: {
          create_time: order.providerCreatedAtMs,
          perform_time: order.providerPerformedAtMs,
          cancel_time: order.providerCancelledAtMs,
          transaction: order.id,
          state,
          reason: order.cancelReason ?? null,
        },
      });
      return;
    }

    rpcError(-32601, 'Usul qo‘llab-quvvatlanmaydi');
  } catch (error) {
    console.error('Payme webhook error:', error);
    rpcError(-32400, 'Tizim xatoligi');
  }
});

app.post('/api/v1/webhooks/stripe', async (req: RawBodyRequest, res) => {
  if (!isOnlinePaymentsEnabled()) {
    res.status(503).json({ detail: 'Onlayn to‘lovlar vaqtinchalik to‘xtatilgan.' });
    return;
  }
  const env = getPaymentEnv();
  if (!env.stripeWebhookSecret) {
    res.status(503).json({ detail: 'Stripe webhook sozlanmagan.' });
    return;
  }
  const rawBody = req.rawBody ?? Buffer.alloc(0);
  const sigHeader = typeof req.headers['stripe-signature'] === 'string'
    ? req.headers['stripe-signature']
    : undefined;
  if (!verifyStripeSignature(rawBody, sigHeader, env.stripeWebhookSecret)) {
    res.status(400).json({ detail: 'Stripe imzosi tasdiqlanmadi.' });
    return;
  }
  const event = req.body as {
    type?: string;
    id?: string;
    data?: {
      object?: {
        id?: string;
        payment_status?: string;
        amount_total?: number;
        client_reference_id?: string;
        metadata?: { order_id?: string };
      };
    };
  };
  try {
    if (event.type === 'checkout.session.completed') {
      const obj = event.data?.object;
      const orderId = String(obj?.metadata?.order_id || obj?.client_reference_id || '').trim();
      if (orderId && obj?.payment_status === 'paid') {
        const order = await getPaymentOrderById(orderId);
        if (
          order &&
          order.provider === 'stripe' &&
          typeof obj.amount_total === 'number' &&
          obj.amount_total === order.amountUsd * 100
        ) {
          await fulfillPaidOrder({
            orderId: order.id,
            provider: 'stripe',
            providerTransId: String(obj.id || event.id || order.id),
          });
        }
      }
    }
    res.json({ received: true });
  } catch (error) {
    console.error('Stripe webhook error:', error);
    res.status(500).json({ detail: 'Webhookni qayta ishlab bo‘lmadi.' });
  }
});

app.post('/api/v1/webhooks/telegram', async (req, res) => {
  if (!getTelegramBotToken()) {
    res.status(503).json({ detail: 'Telegram bot sozlanmagan.' });
    return;
  }
  const secretHeader =
    typeof req.headers['x-telegram-bot-api-secret-token'] === 'string'
      ? req.headers['x-telegram-bot-api-secret-token']
      : undefined;
  if (!verifyTelegramWebhookSecretHeader(secretHeader)) {
    res.status(403).json({ detail: 'Telegram webhook imzosi tasdiqlanmadi.' });
    return;
  }
  try {
    await processTelegramUpdate((req.body ?? {}) as TelegramUpdate);
    res.json({ ok: true });
  } catch (error) {
    console.error('Telegram webhook error:', error);
    res.status(200).json({ ok: false });
  }
});

app.get('/downloads/:filename', async (req, res) => {
  const resolved = resolveConfinedReleasePath(String(req.params['filename'] || ''));
  if (!resolved) {
    res.status(400).json({ detail: 'Yuklab olish fayl nomi noto‘g‘ri.' });
    return;
  }
  try {
    const realDir = await fs.realpath(RELEASES_DIR);
    const realFile = await fs.realpath(resolved.filePath);
    if (!realFile.startsWith(realDir + path.sep)) {
      res.status(403).json({ detail: 'Ruxsat etilmagan fayl yo‘li.' });
      return;
    }
    const stat = await fs.stat(realFile);
    if (!stat.isFile() || stat.size < 64) {
      res.status(404).json({ detail: 'O‘rnatuvchi fayl topilmadi.' });
      return;
    }

    res.setHeader('Content-Type', 'application/vnd.microsoft.portable-executable');
    res.setHeader('Content-Disposition', `attachment; filename="${resolved.fileName}"`);
    res.setHeader('X-Content-Type-Options', 'nosniff');
    res.setHeader('Accept-Ranges', 'bytes');
    res.setHeader('Cache-Control', 'public, max-age=3600');

    const rangeHeader = req.headers.range;
    if (typeof rangeHeader === 'string' && rangeHeader.startsWith('bytes=')) {
      const match = /^bytes=(\d+)-(\d*)$/.exec(rangeHeader.trim());
      if (!match) {
        res.status(416).setHeader('Content-Range', `bytes */${stat.size}`).end();
        return;
      }
      const start = Number(match[1]);
      const end = match[2] ? Math.min(Number(match[2]), stat.size - 1) : stat.size - 1;
      if (!Number.isFinite(start) || !Number.isFinite(end) || start > end || start >= stat.size) {
        res.status(416).setHeader('Content-Range', `bytes */${stat.size}`).end();
        return;
      }
      res.status(206);
      res.setHeader('Content-Range', `bytes ${start}-${end}/${stat.size}`);
      res.setHeader('Content-Length', String(end - start + 1));
      const stream = createReadStream(realFile, { start, end });
      stream.on('error', () => {
        if (!res.headersSent) res.status(500).end();
        else res.destroy();
      });
      stream.pipe(res);
      return;
    }

    res.setHeader('Content-Length', String(stat.size));
    const stream = createReadStream(realFile);
    stream.on('error', () => {
      if (!res.headersSent) res.status(500).end();
      else res.destroy();
    });
    stream.pipe(res);
  } catch {
    res.status(404).json({ detail: 'Tayyor .exe o‘rnatuvchi hali yuklanmagan.' });
  }
});

app.get('/api/studio/me', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    const dashboard = await getUserDashboardState(account.id);
    res.json({
      account: {
        id: account.id,
        uid: account.uid,
        email: account.email,
        fullName: account.fullName,
        role: account.role,
        emailVerified: account.emailVerified,
      },
      ...dashboard,
    });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/trial/claim', requireAuth, async (req: AuthRequest, res) => {
  const ip = req.ip || 'unknown';
  if (!allowRateLimit(`trial:${ip}:${req.user!.uid}`, 6, 15 * 60 * 1000)) {
    res.status(429).json({ detail: 'Juda ko‘p urinish. 15 daqiqadan so‘ng qayta urinib ko‘ring.' });
    return;
  }
  try {
    const account = await resolveCurrentAccount(req);
    const deviceId = typeof req.body?.deviceId === 'string' ? req.body.deviceId : '';
    const trial = await claimThreeDayTrial(account.id, account.email, deviceId);
    res.json({ ok: true, trial });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/licenses/activate', requireAuth, async (req: AuthRequest, res) => {
  const ip = req.ip || 'unknown';
  if (!allowRateLimit(`activate:${ip}:${req.user!.uid}`, 12, 15 * 60 * 1000)) {
    res.status(429).json({ detail: 'Juda ko‘p urinish. 15 daqiqadan so‘ng qayta urinib ko‘ring.' });
    return;
  }
  try {
    const account = await resolveCurrentAccount(req);
    const activationKey = typeof req.body?.activationKey === 'string' ? req.body.activationKey : '';
    const deviceId = typeof req.body?.deviceId === 'string' ? req.body.deviceId : '';
    const deviceName = typeof req.body?.deviceName === 'string' ? req.body.deviceName : '';
    const result = await activateSubscriptionKey({
      userId: account.id,
      actorEmail: account.email,
      activationKey,
      deviceId,
      deviceName,
    });
    res.json(result);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/licenses/rotate-own-key', requireAuth, async (req: AuthRequest, res) => {
  const ip = req.ip || 'unknown';
  if (!allowRateLimit(`rotate-own:${ip}:${req.user!.uid}`, 6, 15 * 60 * 1000)) {
    res.status(429).json({ detail: 'Juda ko‘p urinish. 15 daqiqadan so‘ng qayta urinib ko‘ring.' });
    return;
  }
  try {
    const account = await resolveCurrentAccount(req);
    const result = await userRotateOwnSubscriptionKey(account.id, account.email);
    const sendToTelegram = Boolean(req.body?.sendToTelegram);
    let telegramDelivered = false;
    let telegramError = '';

    if (sendToTelegram) {
      if (!getTelegramBotToken()) {
        telegramError = 'Telegram bot tokeni server sozlamalariga kiritilmagan.';
      } else {
        const tgLink = await getTelegramLinkByUserId(account.id);
        if (!tgLink) {
          telegramError = 'Avval hisobingizni Telegram botga ulang.';
        } else {
          try {
            await sendTelegramActivationKey({
              chatId: tgLink.telegramChatId,
              email: account.email,
              fullName: account.fullName,
              plan: result.plan,
              activationKey: result.activationKey,
              maxDevices: result.maxDevices,
              maxSlots: result.maxSlots,
              aiCreditsRemaining: result.aiCreditsRemaining,
              expiresAt: result.expiresAt,
              reason: 'self_service',
              publicBaseUrl: resolveTrustedAppBaseUrl(req),
            });
            await recordTelegramKeyDeliveryAudit({
              actorUserId: account.id,
              actorEmail: account.email,
              subscriptionId: result.subscriptionId,
              recipientEmail: account.email,
              telegramUsername: tgLink.telegramUsername,
            });
            telegramDelivered = true;
          } catch (err) {
            telegramError =
              err instanceof Error ? err.message : 'Telegramga xabar yuborib bo‘lmadi.';
          }
        }
      }
    }

    res.json({
      ...result,
      telegramDelivered,
      telegramError: telegramError || undefined,
    });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/telegram/link-token', requireAuth, async (req: AuthRequest, res) => {
  const ip = req.ip || 'unknown';
  if (!allowRateLimit(`tg-link:${ip}:${req.user!.uid}`, 10, 15 * 60 * 1000)) {
    res.status(429).json({ detail: 'Juda ko‘p so‘rov. Birozdan so‘ng qayta urinib ko‘ring.' });
    return;
  }
  try {
    const account = await resolveCurrentAccount(req);
    const { token, expiresAt } = await createTelegramLinkToken(account.id);
    const profile = await resolveTelegramBotProfile(false);
    res.json({
      ok: true,
      token,
      expiresAt,
      botConfigured: profile.configured,
      botUsername: profile.botUsername,
      botUrl: profile.botUrl,
      deepLink: profile.botUrl ? `${profile.botUrl}?start=${token}` : null,
    });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/telegram/unlink', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    const result = await unlinkTelegramByUserId(account.id, account.email);
    res.json(result);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/workspace/estimates', requireAuth, async (req: AuthRequest, res) => {
  if (!allowRateLimit(`estimate:${req.user!.uid}`, 30, 15 * 60 * 1000)) {
    res.status(429).json({ detail: 'Juda ko‘p so‘rov. Birozdan so‘ng qayta urinib ko‘ring.' });
    return;
  }
  try {
    const account = await resolveCurrentAccount(req);
    const result = await saveWorkspaceEstimate({
      userId: account.id,
      actorEmail: account.email,
      projectTitle: typeof req.body?.projectTitle === 'string' ? req.body.projectTitle : '',
      profileId: typeof req.body?.profileId === 'string' ? req.body.profileId : '',
      clipCount: Number(req.body?.clipCount ?? 1),
      cameraCount: Number(req.body?.cameraCount ?? 1),
      hasTranscript: Boolean(req.body?.hasTranscript),
      reserveCredits: Boolean(req.body?.reserveCredits),
    });
    res.json(result);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.put('/api/studio/entitlements/selection', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    const features = Array.isArray(req.body?.features)
      ? req.body.features.filter((f: unknown): f is string => typeof f === 'string')
      : [];
    const result = await updateSelectedCapabilities(account.id, account.email, features);
    res.json(result);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/devices/:deviceId/deactivate', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    const deviceId = String(req.params['deviceId'] || '').trim();
    const result = await deactivateUserDevice(account.id, account.email, deviceId);
    res.json(result);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.get('/api/studio/admin/overview', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'staff' && account.role !== 'owner') {
      res.status(403).json({ detail: 'Bu bo‘lim uchun xodim yoki egasi ruxsati kerak.' });
      return;
    }
    const data = await getAdminOverview(account.role === 'owner');
    res.json({ role: account.role, ...data });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/admin/subscriptions', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'staff' && account.role !== 'owner') {
      res.status(403).json({ detail: 'Bu amal uchun xodim yoki egasi ruxsati kerak.' });
      return;
    }
    const plan = req.body?.plan === 'monthly' ? 'monthly' : 'yearly';
    const result = await adminCreateSubscription({
      actorUserId: account.id,
      actorEmail: account.email,
      actorRole: account.role,
      targetEmail: typeof req.body?.targetEmail === 'string' ? req.body.targetEmail : '',
      plan,
      days: Number(req.body?.days ?? (plan === 'yearly' ? 365 : 30)),
      maxDevices: Number(req.body?.maxDevices ?? 2),
      addonPacks: Number(req.body?.addonPacks ?? 0),
      aiCredits: Number(req.body?.aiCredits ?? 200),
      paymentReference:
        typeof req.body?.paymentReference === 'string' ? req.body.paymentReference : '',
    });

    const sendToTelegram = Boolean(req.body?.sendToTelegram);
    let telegramDelivered = false;
    let telegramUsername = '';
    let telegramError = '';

    if (sendToTelegram) {
      if (!getTelegramBotToken()) {
        telegramError = 'Telegram bot tokeni server sozlamalariga kiritilmagan.';
      } else {
        const tgLink = await getTelegramLinkByUserId(result.userId);
        if (!tgLink) {
          telegramError = 'Foydalanuvchi hali Telegram botni ulamagan.';
        } else {
          telegramUsername = tgLink.telegramUsername;
          try {
            await sendTelegramActivationKey({
              chatId: tgLink.telegramChatId,
              email: result.userEmail,
              fullName: result.fullName,
              plan: result.plan,
              activationKey: result.activationKey,
              maxDevices: result.maxDevices,
              maxSlots: result.maxSlots,
              aiCreditsRemaining: result.aiCreditsRemaining,
              expiresAt: result.expiresAt,
              reason: 'created',
              publicBaseUrl: resolveTrustedAppBaseUrl(req),
            });
            await recordTelegramKeyDeliveryAudit({
              actorUserId: account.id,
              actorEmail: account.email,
              subscriptionId: result.subscriptionId,
              recipientEmail: result.userEmail,
              telegramUsername: tgLink.telegramUsername,
            });
            telegramDelivered = true;
          } catch (err) {
            telegramError =
              err instanceof Error ? err.message : 'Telegramga xabar yuborib bo‘lmadi.';
          }
        }
      }
    }

    res.json({
      subscriptionId: result.subscriptionId,
      activationKey: result.activationKey,
      telegramDelivered,
      telegramUsername: telegramUsername || undefined,
      telegramError: telegramError || undefined,
    });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post(
  '/api/studio/admin/subscriptions/:subscriptionId/revoke',
  requireAuth,
  async (req: AuthRequest, res) => {
    try {
      const account = await resolveCurrentAccount(req);
      if (account.role !== 'staff' && account.role !== 'owner') {
        res.status(403).json({ detail: 'Bu amal uchun xodim yoki egasi ruxsati kerak.' });
        return;
      }
      const subscriptionId = String(req.params['subscriptionId'] || '').trim();
      const result = await adminRevokeSubscription(
        account.id,
        account.email,
        account.role,
        subscriptionId,
      );
      res.json(result);
    } catch (error) {
      handleStudioApiError(res, error);
    }
  },
);

app.post(
  '/api/studio/admin/subscriptions/:subscriptionId/rotate-key',
  requireAuth,
  async (req: AuthRequest, res) => {
    try {
      const account = await resolveCurrentAccount(req);
      if (account.role !== 'staff' && account.role !== 'owner') {
        res.status(403).json({ detail: 'Bu amal uchun xodim yoki egasi ruxsati kerak.' });
        return;
      }
      const subscriptionId = String(req.params['subscriptionId'] || '').trim();
      const result = await adminRotateSubscriptionKey(
        account.id,
        account.email,
        account.role,
        subscriptionId,
      );

      const sendToTelegram = Boolean(req.body?.sendToTelegram);
      let telegramDelivered = false;
      let telegramUsername = '';
      let telegramError = '';

      if (sendToTelegram) {
        if (!getTelegramBotToken()) {
          telegramError = 'Telegram bot tokeni server sozlamalariga kiritilmagan.';
        } else {
          const tgLink = await getTelegramLinkByUserId(result.userId);
          if (!tgLink) {
            telegramError = 'Foydalanuvchi hali Telegram botni ulamagan.';
          } else {
            telegramUsername = tgLink.telegramUsername;
            try {
              await sendTelegramActivationKey({
                chatId: tgLink.telegramChatId,
                email: result.userEmail,
                fullName: result.fullName,
                plan: result.plan,
                activationKey: result.activationKey,
                maxDevices: result.maxDevices,
                maxSlots: result.maxSlots,
                aiCreditsRemaining: result.aiCreditsRemaining,
                expiresAt: result.expiresAt,
                reason: 'rotated',
                publicBaseUrl: resolveTrustedAppBaseUrl(req),
              });
              await recordTelegramKeyDeliveryAudit({
                actorUserId: account.id,
                actorEmail: account.email,
                subscriptionId: result.subscriptionId,
                recipientEmail: result.userEmail,
                telegramUsername: tgLink.telegramUsername,
              });
              telegramDelivered = true;
            } catch (err) {
              telegramError =
                err instanceof Error ? err.message : 'Telegramga xabar yuborib bo‘lmadi.';
            }
          }
        }
      }

      res.json({
        subscriptionId: result.subscriptionId,
        activationKey: result.activationKey,
        telegramDelivered,
        telegramUsername: telegramUsername || undefined,
        telegramError: telegramError || undefined,
      });
    } catch (error) {
      handleStudioApiError(res, error);
    }
  },
);

app.post(
  '/api/studio/admin/subscriptions/:subscriptionId/send-telegram-key',
  requireAuth,
  async (req: AuthRequest, res) => {
    try {
      const account = await resolveCurrentAccount(req);
      if (account.role !== 'staff' && account.role !== 'owner') {
        res.status(403).json({ detail: 'Bu amal uchun xodim yoki egasi ruxsati kerak.' });
        return;
      }
      if (!getTelegramBotToken()) {
        res.status(503).json({
          detail: 'Telegram bot tokeni (TELEGRAM_BOT_TOKEN) server sozlamalariga kiritilmagan.',
        });
        return;
      }
      const subscriptionId = String(req.params['subscriptionId'] || '').trim();
      const summary = await getSubscriptionOwnerSummary(subscriptionId);
      if (summary.ownerRole === 'owner' && account.role !== 'owner') {
        res.status(403).json({ detail: 'Loyiha egasining kalitini faqat egasi yubora oladi.' });
        return;
      }
      const tgLink = await getTelegramLinkByUserId(summary.userId);
      if (!tgLink) {
        res.status(400).json({
          detail:
            'Ushbu foydalanuvchi hali saytdagi kabineti orqali Telegram botini ulamagan.',
        });
        return;
      }
      const rotated = await adminRotateSubscriptionKey(
        account.id,
        account.email,
        account.role,
        subscriptionId,
      );
      await sendTelegramActivationKey({
        chatId: tgLink.telegramChatId,
        email: rotated.userEmail,
        fullName: rotated.fullName,
        plan: rotated.plan,
        activationKey: rotated.activationKey,
        maxDevices: rotated.maxDevices,
        maxSlots: rotated.maxSlots,
        aiCreditsRemaining: rotated.aiCreditsRemaining,
        expiresAt: rotated.expiresAt,
        reason: 'rotated',
        publicBaseUrl: resolveTrustedAppBaseUrl(req),
      });
      await recordTelegramKeyDeliveryAudit({
        actorUserId: account.id,
        actorEmail: account.email,
        subscriptionId: rotated.subscriptionId,
        recipientEmail: rotated.userEmail,
        telegramUsername: tgLink.telegramUsername,
      });
      res.json({
        ok: true,
        subscriptionId: rotated.subscriptionId,
        activationKey: rotated.activationKey,
        telegramDelivered: true,
        telegramUsername: tgLink.telegramUsername,
      });
    } catch (error) {
      handleStudioApiError(res, error);
    }
  },
);

app.patch(
  '/api/studio/admin/subscriptions/:subscriptionId',
  requireAuth,
  async (req: AuthRequest, res) => {
    try {
      const account = await resolveCurrentAccount(req);
      if (account.role !== 'staff' && account.role !== 'owner') {
        res.status(403).json({ detail: 'Bu amal uchun xodim yoki egasi ruxsati kerak.' });
        return;
      }
      const subscriptionId = String(req.params['subscriptionId'] || '').trim();
      const result = await adminUpdateSubscription({
        actorUserId: account.id,
        actorEmail: account.email,
        actorRole: account.role,
        subscriptionId,
        addDays: Number(req.body?.addDays ?? 0),
        addCredits: Number(req.body?.addCredits ?? 0),
        reactivate: Boolean(req.body?.reactivate),
      });
      res.json(result);
    } catch (error) {
      handleStudioApiError(res, error);
    }
  },
);

app.post(
  '/api/studio/admin/devices/:deviceRowId/deactivate',
  requireAuth,
  async (req: AuthRequest, res) => {
    try {
      const account = await resolveCurrentAccount(req);
      if (account.role !== 'staff' && account.role !== 'owner') {
        res.status(403).json({ detail: 'Bu amal uchun xodim yoki egasi ruxsati kerak.' });
        return;
      }
      const deviceRowId = Number(req.params['deviceRowId']);
      const result = await adminDeactivateDevice({
        actorUserId: account.id,
        actorEmail: account.email,
        actorRole: account.role,
        deviceRowId,
      });
      res.json(result);
    } catch (error) {
      handleStudioApiError(res, error);
    }
  },
);

app.post('/api/studio/admin/staff/role', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ detail: 'Rol tayinlash faqat loyiha egasi uchun ochiq.' });
      return;
    }
    const role = req.body?.role === 'staff' ? 'staff' : 'customer';
    const targetUserId = Number(req.body?.targetUserId);
    if (!Number.isInteger(targetUserId) || targetUserId <= 0) {
      res.status(400).json({ detail: 'Foydalanuvchi identifikatori noto‘g‘ri.' });
      return;
    }
    const result = await ownerSetUserRole({
      actorUserId: account.id,
      actorEmail: account.email,
      targetUserId,
      role,
    });
    res.json(result);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/admin/releases', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ detail: 'Reliz e’lon qilish faqat loyiha egasi uchun ochiq.' });
      return;
    }
    const channel = req.body?.channel === 'beta' ? 'beta' : 'stable';
    const result = await ownerPublishRelease({
      actorUserId: account.id,
      actorEmail: account.email,
      channel,
      version: typeof req.body?.version === 'string' ? req.body.version : '',
      downloadUrl: typeof req.body?.downloadUrl === 'string' ? req.body.downloadUrl : '',
      sha256: typeof req.body?.sha256 === 'string' ? req.body.sha256 : '',
      sizeBytes: Number(req.body?.sizeBytes ?? 0),
    });
    res.json(result);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post(
  '/api/studio/admin/releases/upload',
  (req, _res, next) => {
    req.pause();
    next();
  },
  requireAuth,
  async (req: AuthRequest, res) => {
  let account;
  try {
    account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ detail: '.exe fayl yuklash faqat loyiha egasi uchun ochiq.' });
      return;
    }
  } catch (error) {
    handleStudioApiError(res, error);
    return;
  }

  const rawChannel = String(req.headers['x-release-channel'] || 'stable').trim().toLowerCase();
  const channel: 'stable' | 'beta' = rawChannel === 'beta' ? 'beta' : 'stable';
  const version = String(req.headers['x-release-version'] || '').trim();
  if (!SAFE_VERSION_RE.test(version) || version.length > 32) {
    res.status(400).json({ detail: 'Versiya formati noto‘g‘ri (masalan: 1.0.0 yoki 1.0.1-beta.1).' });
    return;
  }

  const declaredLen = Number(req.headers['content-length'] || 0);
  if (Number.isFinite(declaredLen) && declaredLen > MAX_RELEASE_EXE_BYTES) {
    res.status(413).json({ detail: 'Fayl hajmi 350 MB limitidan oshmasligi kerak.' });
    return;
  }

  const targetName = `StudioAI-Setup-${version}-${channel}-win64.exe`;
  const resolved = resolveConfinedReleasePath(targetName);
  if (!resolved) {
    res.status(400).json({ detail: 'Yaroqsiz o‘rnatuvchi fayl nomi.' });
    return;
  }

  await fs.mkdir(RELEASES_DIR, { recursive: true });
  const tempPath = path.resolve(RELEASES_DIR, `.upload-${crypto.randomBytes(12).toString('hex')}.part`);
  if (!tempPath.startsWith(RELEASES_DIR + path.sep)) {
    res.status(500).json({ detail: 'Vaqtinchalik saqlash yo‘li noto‘g‘ri.' });
    return;
  }

  const hash = crypto.createHash('sha256');
  const writer = createWriteStream(tempPath, { flags: 'wx', mode: 0o644 });
  let totalBytes = 0;
  let headerBytes = Buffer.alloc(0);
  let settled = false;

  const cleanupTemp = async () => {
    try {
      await fs.unlink(tempPath);
    } catch {
      // Ignore already-removed temp file.
    }
  };

  const failUpload = (status: number, detail: string) => {
    if (settled) return;
    settled = true;
    req.pause();
    writer.destroy();
    void cleanupTemp().finally(() => {
      if (!res.headersSent) {
        res.status(status).json({ detail });
      }
    });
  };

  req.on('data', (chunk: Buffer) => {
    if (settled) return;
    if (headerBytes.length < 2) {
      headerBytes = Buffer.concat([headerBytes, chunk.subarray(0, 2 - headerBytes.length)]);
      if (headerBytes.length >= 2 && (headerBytes[0] !== 0x4d || headerBytes[1] !== 0x5a)) {
        failUpload(
          400,
          'Faqat haqiqiy Windows .exe o‘rnatuvchi fayli qabul qilinadi (MZ imzosi topilmadi).',
        );
        return;
      }
    }
    totalBytes += chunk.length;
    if (totalBytes > MAX_RELEASE_EXE_BYTES) {
      failUpload(413, 'Fayl hajmi 350 MB limitidan oshib ketdi.');
      return;
    }
    hash.update(chunk);
    if (!writer.write(chunk)) {
      req.pause();
      writer.once('drain', () => {
        if (!settled) req.resume();
      });
    }
  });

  req.on('aborted', () => {
    failUpload(499, 'Yuklash bekor qilindi.');
  });

  req.on('error', () => {
    failUpload(400, 'Faylni qabul qilishda aloqa uzildi.');
  });

  writer.on('error', () => {
    failUpload(500, 'Faylni serverga saqlab bo‘lmadi.');
  });

  req.on('end', () => {
    if (settled) return;
    if (totalBytes < 64) {
      failUpload(400, 'Yuklangan fayl bo‘sh yoki shikastlangan.');
      return;
    }
    writer.end(() => {
      if (settled) return;
      settled = true;
      const sha256 = hash.digest('hex');
      const downloadUrl = `/downloads/${resolved.fileName}`;
      void fs
        .rename(tempPath, resolved.filePath)
        .then(() =>
          ownerPublishRelease({
            actorUserId: account.id,
            actorEmail: account.email,
            channel,
            version,
            downloadUrl,
            sha256,
            sizeBytes: totalBytes,
            auditAction: 'owner.upload_release_exe',
          }),
        )
        .then((saved) => {
          res.json({ ...saved, fileName: resolved.fileName, fileReady: true });
        })
        .catch(async (error) => {
          await cleanupTemp();
          handleStudioApiError(res, error);
        });
    });
  });

  req.resume();
});

app.delete('/api/studio/admin/releases/:releaseId', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ detail: 'Relizni o‘chirish faqat loyiha egasi uchun ochiq.' });
      return;
    }
    const releaseId = String(req.params['releaseId'] || '').trim();
    const deleted = await ownerDeleteRelease(account.id, account.email, releaseId);
    if (deleted.deletedDownloadUrl.startsWith('/downloads/') && !deleted.stillReferenced) {
      const resolved = resolveConfinedReleasePath(
        deleted.deletedDownloadUrl.slice('/downloads/'.length),
      );
      if (resolved) {
        try {
          const realDir = await fs.realpath(RELEASES_DIR);
          const realFile = await fs.realpath(resolved.filePath);
          if (realFile.startsWith(realDir + path.sep)) {
            await fs.unlink(realFile);
          }
        } catch {
          // File already absent on disk.
        }
      }
    }
    res.json({ ok: true, id: deleted.id });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.get('/api/studio/admin/owner/source-bundle', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ detail: 'Loyiha arxivini yuklash faqat loyiha egasi uchun ochiq.' });
      return;
    }
  } catch (error) {
    handleStudioApiError(res, error);
    return;
  }

  const scope = String(req.query['scope'] || 'full').trim().toLowerCase() === 'desktop' ? 'desktop' : 'full';
  const targetDir = scope === 'desktop' ? STUDIO_AI_DIR : process.cwd();
  const rootPrefix = scope === 'desktop' ? 'studio-AI' : 'StudioAI-KarimovProduction';
  const downloadFilename =
    scope === 'desktop' ? 'studio-AI-windows-builder.zip' : 'StudioAI-Full-Project-1.0.0.zip';

  const tmpZip = path.join(
    os.tmpdir(),
    `studio-ai-bundle-${crypto.randomBytes(8).toString('hex')}.zip`,
  );
  const pyScript = [
    'import os, sys, zipfile',
    'src_root = os.path.abspath(sys.argv[1])',
    'out_zip = sys.argv[2]',
    'prefix = sys.argv[3]',
    'skip_dirs = {".git", ".aistudio", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".next", "dist", "build", "dist_installer", ".build_venv", "data", "releases", "uploads"}',
    'with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:',
    '    for root, dirs, files in os.walk(src_root):',
    '        rel_dir = os.path.relpath(root, src_root).replace("\\\\", "/")',
    '        dirs[:] = [d for d in dirs if d not in skip_dirs and not (rel_dir == "public/assets" and d == "aistudio")]',
    '        for name in files:',
    '            if name.endswith((".pyc", ".pyo", ".db", ".sqlite", ".sqlite3")):',
    '                continue',
    '            if name.startswith(".env") and name != ".env.example":',
    '                continue',
    '            full = os.path.join(root, name)',
    '            rel = os.path.relpath(full, src_root)',
    '            zf.write(full, os.path.join(prefix, rel))',
  ].join('\n');

  let cleaned = false;
  const cleanup = () => {
    if (cleaned) return;
    cleaned = true;
    void fs.unlink(tmpZip).catch(() => {});
  };

  try {
    await execFileAsync('python3', ['-c', pyScript, targetDir, tmpZip, rootPrefix], {
      cwd: process.cwd(),
      timeout: 45_000,
      maxBuffer: 2 * 1024 * 1024,
      shell: false,
    });
    const stat = await fs.stat(tmpZip);
    res.setHeader('Content-Type', 'application/zip');
    res.setHeader('Content-Disposition', `attachment; filename="${downloadFilename}"`);
    res.setHeader('Content-Length', String(stat.size));
    res.setHeader('Cache-Control', 'no-store');
    const stream = createReadStream(tmpZip);
    stream.on('close', cleanup);
    stream.on('error', () => {
      cleanup();
      if (!res.headersSent) {
        res.status(500).json({ detail: 'Arxivni uzatishda xatolik yuz berdi.' });
      } else {
        res.destroy();
      }
    });
    res.on('close', cleanup);
    stream.pipe(res);
  } catch (error) {
    cleanup();
    handleStudioApiError(res, error);
  }
});

app.get('/api/studio/admin/telegram/status', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ detail: 'Telegram bot boshqaruvi faqat loyiha egasi uchun ochiq.' });
      return;
    }
    const status = await getTelegramBotDiagnostics();
    res.json(status);
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/admin/telegram/webhook', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ detail: 'Telegram bot boshqaruvi faqat loyiha egasi uchun ochiq.' });
      return;
    }
    const info = await registerTelegramWebhook(resolveTrustedAppBaseUrl(req));
    res.json({ ok: true, ...info });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/admin/telegram/polling', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ detail: 'Telegram bot boshqaruvi faqat loyiha egasi uchun ochiq.' });
      return;
    }
    const info = await enableTelegramPolling();
    res.json({ ok: true, ...info });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

app.post('/api/studio/admin/telegram/sync-commands', requireAuth, async (req: AuthRequest, res) => {
  try {
    const account = await resolveCurrentAccount(req);
    if (account.role !== 'owner') {
      res.status(403).json({ detail: 'Telegram bot boshqaruvi faqat loyiha egasi uchun ochiq.' });
      return;
    }
    await syncTelegramBotCommands();
    res.json({ ok: true });
  } catch (error) {
    handleStudioApiError(res, error);
  }
});

function getConfiguredCloudBaseUrl(): string | null {
  const raw = (process.env['STUDIO_AI_CLOUD_URL'] || '').trim().replace(/\/+$/, '');
  if (!raw) return null;
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return null;
    return parsed.origin + parsed.pathname.replace(/\/+$/, '');
  } catch {
    return null;
  }
}

app.get('/api/studio-cloud/status', (_req, res) => {
  res.json({ configured: true, externalProxy: Boolean(getConfiguredCloudBaseUrl()) });
});

app.all(/^\/api\/studio-cloud\/(api\/v1\/[a-zA-Z0-9/_-]+|health)$/, async (req, res) => {
  if (req.method !== 'GET' && !validateCookieOriginIfAuthenticated(req)) {
    res.status(403).json({ detail: 'Ruxsat etilmagan manba (Origin).' });
    return;
  }
  const baseUrl = getConfiguredCloudBaseUrl();
  if (!baseUrl) {
    res.status(404).json({ detail: 'Tashqi API proxy yoqilmagan.' });
    return;
  }
  const subPath = String((req.params as Record<string, string>)[0] || '').replace(/^\/+/, '');
  if (subPath.includes('..')) {
    res.status(400).json({ detail: 'Noto‘g‘ri API manzili.' });
    return;
  }
  const target = new URL(`${baseUrl}/${subPath}`);
  const queryStart = req.originalUrl.indexOf('?');
  if (queryStart !== -1) {
    target.search = req.originalUrl.slice(queryStart);
  }
  const headers: Record<string, string> = { Accept: 'application/json' };
  const auth = req.headers.authorization;
  if (typeof auth === 'string' && auth.startsWith('Bearer ')) {
    headers['Authorization'] = auth;
  }
  const hasBody = req.method !== 'GET' && req.method !== 'HEAD';
  if (hasBody) {
    headers['Content-Type'] = 'application/json';
  }
  try {
    const upstream = await fetch(target.toString(), {
      method: req.method,
      headers,
      body: hasBody ? JSON.stringify(req.body ?? {}) : undefined,
      signal: AbortSignal.timeout(10_000),
    });
    const text = await upstream.text();
    res.status(upstream.status).type('application/json').send(text);
  } catch {
    res.status(502).json({ detail: 'Tashqi server bilan aloqa o‘rnatilmadi.' });
  }
});

const DESIGN_PREVIEW_JPEGS: Record<string, string> = {
  'web-1.jpg': 'web_creative_noir_1797063611846.jpg',
  'web-2.jpg': 'web_creative_nordic_1797063611821.jpg',
  'web-3.jpg': 'web_creative_spatial_1797063615200.jpg',
  'desktop-1.jpg': 'desktop_creative_noir_1797063613709.jpg',
  'desktop-2.jpg': 'desktop_creative_nordic_1797063613874.jpg',
  'desktop-3.jpg': 'desktop_creative_spatial_1797063615607.jpg',
};

app.get('/design-previews/:name', (req, res) => {
  const key = String(req.params['name'] || '').trim();
  const assetFile = Object.prototype.hasOwnProperty.call(DESIGN_PREVIEW_JPEGS, key)
    ? DESIGN_PREVIEW_JPEGS[key]
    : undefined;
  if (!assetFile) {
    res.status(404).json({ detail: 'Dizayn namunasi topilmadi.' });
    return;
  }
  const fullPath = path.resolve(process.cwd(), 'src', 'assets', 'images', assetFile);
  res.type('image/jpeg');
  res.setHeader('Cache-Control', 'public, max-age=3600');
  res.sendFile(fullPath);
});

async function startServer() {
  const port = Number(process.env['PORT'] || 3000);
  if (process.env['NODE_ENV'] !== 'production') {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.resolve('dist');
    app.use(express.static(distPath));
    app.get(/.*/, (_req, res) => {
      res.sendFile(path.join(distPath, 'index.html'));
    });
  }

  app.listen(port, '0.0.0.0', () => {
    console.log(`Server listening on http://0.0.0.0:${port}`);
    void initTelegramBotRuntime(process.env['APP_URL'] || '');
  });
}

startServer();
