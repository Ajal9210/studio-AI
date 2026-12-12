const GITHUB_API_BASE = 'https://api.github.com';

const VALID_SEGMENT_RE = /^[a-zA-Z0-9._-]+$/;

export interface GitHubUser {
  login: string;
  name: string | null;
  avatar_url: string;
  html_url: string;
  public_repos: number;
  total_private_repos?: number;
}

export interface GitHubRepo {
  id: number;
  name: string;
  full_name: string;
  owner: {
    login: string;
    avatar_url: string;
  };
  private: boolean;
  description: string | null;
  language: string | null;
  default_branch: string;
  stargazers_count: number;
  forks_count: number;
  open_issues_count: number;
  size: number;
  updated_at: string;
  html_url: string;
}

export interface GitHubBranch {
  name: string;
  protected: boolean;
}

export interface GitHubTreeItem {
  path: string;
  mode: string;
  type: 'blob' | 'tree';
  sha: string;
  size?: number;
}

export interface AnalyzedFileSample {
  path: string;
  size: number;
  content: string;
  truncated: boolean;
}

export interface RepoContextPayload {
  owner: string;
  repo: string;
  branch: string;
  description: string | null;
  language: string | null;
  totalFilesCount: number;
  treePaths: string[];
  files: AnalyzedFileSample[];
}

export function assertValidRepoSegment(segment: string, label: string): string {
  const trimmed = segment.trim();
  if (!trimmed || trimmed.length > 100 || !VALID_SEGMENT_RE.test(trimmed) || trimmed === '.' || trimmed === '..') {
    throw new Error(`Noto‘g‘ri ${label} nomi`);
  }
  return trimmed;
}

export function assertValidBranch(branch: string): string {
  const trimmed = branch.trim();
  if (!trimmed || trimmed.length > 200 || trimmed.includes('..') || trimmed.startsWith('/') || /[\s~^:?*\[\\]/.test(trimmed)) {
    throw new Error('Noto‘g‘ri branch nomi');
  }
  return trimmed;
}

export function assertValidFilePath(filePath: string): string {
  const trimmed = filePath.trim().replace(/^\/+/, '');
  if (!trimmed || trimmed.length > 500) {
    throw new Error('Noto‘g‘ri fayl yo‘li');
  }
  const parts = trimmed.split('/');
  if (parts.some((p) => !p || p === '.' || p === '..')) {
    throw new Error('Xavfsiz bo‘lmagan fayl yo‘li');
  }
  return parts.join('/');
}

async function githubFetch<T>(path: string, token?: string | null): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
    'User-Agent': 'KodNazorat-Studio',
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const response = await fetch(`${GITHUB_API_BASE}${path}`, { headers });
  if (!response.ok) {
    let message = `GitHub API xatosi (${response.status})`;
    try {
      const errBody = (await response.json()) as { message?: string };
      if (errBody.message) {
        if (response.status === 401) {
          message = 'GitHub sessiyasi eskirgan yoki ruxsat yaroqsiz. Qaytadan ulang.';
        } else if (response.status === 403 && errBody.message.toLowerCase().includes('rate limit')) {
          message = 'GitHub API so‘rov limiti tugadi. GitHub akkauntingizni OAuth orqali ulang.';
        } else if (response.status === 404) {
          message = 'Repozitoriy yoki fayl topilmadi (yopiq repozitoriy bo‘lsa GitHub OAuth bilan ulaning).';
        } else {
          message = errBody.message;
        }
      }
    } catch {
      // ignore json parse failure
    }
    const err = new Error(message) as Error & { status?: number };
    err.status = response.status;
    throw err;
  }

  return (await response.json()) as T;
}

export async function fetchAuthenticatedUser(token: string): Promise<GitHubUser> {
  return githubFetch<GitHubUser>('/user', token);
}

export async function fetchUserRepos(token: string): Promise<GitHubRepo[]> {
  return githubFetch<GitHubRepo[]>(
    '/user/repos?sort=updated&direction=desc&per_page=100&affiliation=owner,collaborator,organization_member',
    token,
  );
}

export async function fetchRepoDetails(
  owner: string,
  repo: string,
  token?: string | null,
): Promise<GitHubRepo> {
  const safeOwner = assertValidRepoSegment(owner, 'owner');
  const safeRepo = assertValidRepoSegment(repo, 'repo');
  return githubFetch<GitHubRepo>(`/repos/${encodeURIComponent(safeOwner)}/${encodeURIComponent(safeRepo)}`, token);
}

export async function fetchRepoBranches(
  owner: string,
  repo: string,
  token?: string | null,
): Promise<GitHubBranch[]> {
  const safeOwner = assertValidRepoSegment(owner, 'owner');
  const safeRepo = assertValidRepoSegment(repo, 'repo');
  return githubFetch<GitHubBranch[]>(
    `/repos/${encodeURIComponent(safeOwner)}/${encodeURIComponent(safeRepo)}/branches?per_page=100`,
    token,
  );
}

export async function fetchRepoTree(
  owner: string,
  repo: string,
  branch: string,
  token?: string | null,
): Promise<{ items: GitHubTreeItem[]; truncated: boolean }> {
  const safeOwner = assertValidRepoSegment(owner, 'owner');
  const safeRepo = assertValidRepoSegment(repo, 'repo');
  const safeBranch = assertValidBranch(branch);
  const data = await githubFetch<{ tree: GitHubTreeItem[]; truncated: boolean }>(
    `/repos/${encodeURIComponent(safeOwner)}/${encodeURIComponent(safeRepo)}/git/trees/${encodeURIComponent(safeBranch)}?recursive=1`,
    token,
  );
  return { items: data.tree ?? [], truncated: Boolean(data.truncated) };
}

export async function fetchFileContent(
  owner: string,
  repo: string,
  filePath: string,
  branch: string,
  token?: string | null,
): Promise<{ content: string; size: number; encoding: string; isBinary: boolean }> {
  const safeOwner = assertValidRepoSegment(owner, 'owner');
  const safeRepo = assertValidRepoSegment(repo, 'repo');
  const safePath = assertValidFilePath(filePath);
  const safeBranch = assertValidBranch(branch);

  const encodedPath = safePath.split('/').map(encodeURIComponent).join('/');
  const data = await githubFetch<{
    type: string;
    size: number;
    content?: string;
    encoding?: string;
    download_url?: string | null;
  }>(
    `/repos/${encodeURIComponent(safeOwner)}/${encodeURIComponent(safeRepo)}/contents/${encodedPath}?ref=${encodeURIComponent(safeBranch)}`,
    token,
  );

  if (data.type !== 'file') {
    throw new Error('Tanlangan obyekt fayl emas');
  }

  const ext = safePath.split('.').pop()?.toLowerCase() ?? '';
  const binaryExts = new Set([
    'png', 'jpg', 'jpeg', 'gif', 'webp', 'ico', 'bmp', 'svgz',
    'woff', 'woff2', 'ttf', 'otf', 'eot',
    'mp3', 'wav', 'ogg', 'mp4', 'webm', 'mov',
    'zip', 'tar', 'gz', 'rar', '7z', 'pdf', 'exe', 'dll', 'so', 'dylib', 'wasm',
  ]);
  if (binaryExts.has(ext)) {
    return { content: '', size: data.size, encoding: 'binary', isBinary: true };
  }

  if (data.content && data.encoding === 'base64') {
    const decoded = Buffer.from(data.content.replace(/\n/g, ''), 'base64').toString('utf8');
    return { content: decoded, size: data.size, encoding: 'utf8', isBinary: false };
  }

  if (data.download_url && data.size <= 512_000) {
    const rawHeaders: Record<string, string> = { 'User-Agent': 'KodNazorat-Studio' };
    if (token) rawHeaders['Authorization'] = `Bearer ${token}`;
    const rawResp = await fetch(data.download_url, { headers: rawHeaders });
    if (rawResp.ok) {
      const text = await rawResp.text();
      return { content: text, size: data.size, encoding: 'utf8', isBinary: false };
    }
  }

  return { content: '// Fayl hajmi juda katta yoki matn sifatida o‘qib bo‘lmadi.', size: data.size, encoding: 'utf8', isBinary: false };
}

const IGNORED_PATH_PREFIXES = [
  'node_modules/',
  '.git/',
  'dist/',
  'build/',
  '.next/',
  'out/',
  'coverage/',
  'vendor/',
  '__pycache__/',
  '.venv/',
  'venv/',
  'target/',
];

const IGNORED_FILENAMES = new Set([
  'package-lock.json',
  'yarn.lock',
  'pnpm-lock.yaml',
  'bun.lockb',
  'bun.lock',
  'Cargo.lock',
  'poetry.lock',
  'composer.lock',
]);

const SKIP_EXTENSIONS = new Set([
  'png', 'jpg', 'jpeg', 'gif', 'webp', 'ico', 'svg', 'bmp',
  'woff', 'woff2', 'ttf', 'otf', 'eot',
  'mp3', 'wav', 'ogg', 'mp4', 'webm', 'mov',
  'zip', 'tar', 'gz', 'pdf', 'lock', 'map', 'wasm', 'min.js', 'min.css',
]);

function scoreFilePriority(filePath: string): number {
  const lower = filePath.toLowerCase();
  const base = lower.split('/').pop() ?? '';

  if (base === 'package.json' || base === 'pyproject.toml' || base === 'cargo.toml' || base === 'go.mod' || base === 'requirements.txt') {
    return 100;
  }
  if (base === 'readme.md') return 95;
  if (base === 'tsconfig.json' || base.startsWith('vite.config.') || base.startsWith('next.config.') || base === 'dockerfile' || base === '.env.example' || base === 'firestore.rules') {
    return 90;
  }
  if (base === 'server.ts' || base === 'server.js' || base === 'main.py' || base === 'app.py' || base === 'index.html') {
    return 88;
  }
  if (lower === 'src/app.tsx' || lower === 'src/app.ts' || lower === 'src/main.tsx' || lower === 'app/page.tsx' || lower === 'app/layout.tsx' || lower === 'src/index.ts') {
    return 85;
  }
  if (lower.includes('/api/') || lower.includes('auth') || lower.includes('router') || lower.includes('routes') || lower.includes('schema') || lower.includes('db')) {
    return 78;
  }
  if (lower.startsWith('src/') || lower.startsWith('app/') || lower.startsWith('server/') || lower.startsWith('lib/') || lower.startsWith('backend/')) {
    return 65;
  }
  return 45;
}

function isReadableSourcePath(item: GitHubTreeItem): boolean {
  if (item.type !== 'blob') return false;
  if ((item.size ?? 0) > 120_000) return false;
  const lower = item.path.toLowerCase();
  if (IGNORED_PATH_PREFIXES.some((prefix) => lower.startsWith(prefix) || lower.includes(`/${prefix}`))) {
    return false;
  }
  const base = item.path.split('/').pop() ?? '';
  if (IGNORED_FILENAMES.has(base)) return false;
  if (lower.endsWith('.min.js') || lower.endsWith('.min.css')) return false;
  const ext = base.includes('.') ? base.split('.').pop()?.toLowerCase() ?? '' : '';
  if (ext && SKIP_EXTENSIONS.has(ext)) return false;
  return true;
}

export async function collectRepoContext(
  owner: string,
  repo: string,
  requestedBranch?: string,
  token?: string | null,
  focusPaths: string[] = [],
): Promise<RepoContextPayload> {
  const details = await fetchRepoDetails(owner, repo, token);
  const branch = requestedBranch ? assertValidBranch(requestedBranch) : details.default_branch;
  const { items } = await fetchRepoTree(owner, repo, branch, token);

  const allBlobPaths = items.filter((item) => item.type === 'blob').map((item) => item.path);
  const candidates = items
    .filter(isReadableSourcePath)
    .sort((a, b) => {
      const aFocus = focusPaths.includes(a.path) ? 200 : 0;
      const bFocus = focusPaths.includes(b.path) ? 200 : 0;
      const diff = (scoreFilePriority(b.path) + bFocus) - (scoreFilePriority(a.path) + aFocus);
      if (diff !== 0) return diff;
      return (a.size ?? 0) - (b.size ?? 0);
    });

  const selected = candidates.slice(0, 26);
  const files: AnalyzedFileSample[] = [];
  let charBudget = 85_000;
  const MAX_SINGLE_FILE_CHARS = 8_500;

  const batchSize = 6;
  for (let i = 0; i < selected.length && charBudget > 1000; i += batchSize) {
    const batch = selected.slice(i, i + batchSize);
    const results = await Promise.allSettled(
      batch.map(async (item) => {
        const res = await fetchFileContent(owner, repo, item.path, branch, token);
        return { path: item.path, size: res.size, content: res.content, isBinary: res.isBinary };
      }),
    );

    for (const r of results) {
      if (r.status !== 'fulfilled' || r.value.isBinary || !r.value.content.trim()) continue;
      let text = r.value.content;
      let truncated = false;
      const allowed = Math.min(MAX_SINGLE_FILE_CHARS, charBudget);
      if (text.length > allowed) {
        text = text.slice(0, allowed) + '\n// ... faylning davomi hajm chegarasi sababli qisqartirildi ...';
        truncated = true;
      }
      charBudget -= text.length;
      files.push({
        path: r.value.path,
        size: r.value.size,
        content: text,
        truncated,
      });
      if (charBudget <= 1000) break;
    }
  }

  return {
    owner: details.owner.login,
    repo: details.name,
    branch,
    description: details.description,
    language: details.language,
    totalFilesCount: allBlobPaths.length,
    treePaths: allBlobPaths.slice(0, 350),
    files,
  };
}

export interface LocalUploadedFile {
  path: string;
  size: number;
  content: string;
}

export function buildLocalRepoContext(
  projectName: string,
  uploadedFiles: LocalUploadedFile[],
  focusPaths: string[] = [],
): RepoContextPayload {
  const safeName = projectName.trim().slice(0, 100) || 'Mahalliy Loyiha';
  const cleaned = uploadedFiles
    .filter((f) => typeof f.path === 'string' && typeof f.content === 'string')
    .map((f) => ({
      path: f.path.replace(/^\/+/, ''),
      size: typeof f.size === 'number' ? f.size : f.content.length,
      content: f.content,
    }))
    .filter((f) => {
      if (!f.path || f.path.includes('..')) return false;
      const lower = f.path.toLowerCase();
      if (IGNORED_PATH_PREFIXES.some((prefix) => lower.startsWith(prefix) || lower.includes(`/${prefix}`))) {
        return false;
      }
      const base = f.path.split('/').pop() ?? '';
      return !IGNORED_FILENAMES.has(base);
    });

  const sorted = [...cleaned].sort((a, b) => {
    const aFocus = focusPaths.includes(a.path) ? 200 : 0;
    const bFocus = focusPaths.includes(b.path) ? 200 : 0;
    const diff = (scoreFilePriority(b.path) + bFocus) - (scoreFilePriority(a.path) + aFocus);
    if (diff !== 0) return diff;
    return a.size - b.size;
  });

  const files: AnalyzedFileSample[] = [];
  let charBudget = 85_000;
  const MAX_SINGLE_FILE_CHARS = 8_500;

  for (const item of sorted.slice(0, 26)) {
    if (!item.content.trim() || charBudget <= 1000) continue;
    let text = item.content;
    let truncated = false;
    const allowed = Math.min(MAX_SINGLE_FILE_CHARS, charBudget);
    if (text.length > allowed) {
      text = text.slice(0, allowed) + '\n// ... faylning davomi hajm chegarasi sababli qisqartirildi ...';
      truncated = true;
    }
    charBudget -= text.length;
    files.push({
      path: item.path,
      size: item.size,
      content: text,
      truncated,
    });
  }

  return {
    owner: 'local',
    repo: safeName,
    branch: 'local',
    description: 'Kompyuterdan yuklangan mahalliy loyiha',
    language: null,
    totalFilesCount: cleaned.length,
    treePaths: cleaned.map((f) => f.path).slice(0, 350),
    files,
  };
}

