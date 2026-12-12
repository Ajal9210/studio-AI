export function isTrustedOAuthOrigin(origin: string): boolean {
  return origin === window.location.origin;
}

export function parseGitHubRepoInput(input: string): { owner: string; repo: string } | null {
  const trimmed = input.trim();
  if (!trimmed) return null;

  // Accept full URLs like https://github.com/owner/repo or https://github.com/owner/repo.git
  const urlMatch = trimmed.match(
    /^(?:https?:\/\/)?(?:www\.)?github\.com\/([a-zA-Z0-9._-]+)\/([a-zA-Z0-9._-]+?)(?:\.git|\/.*)?$/i,
  );
  if (urlMatch) {
    return { owner: urlMatch[1], repo: urlMatch[2] };
  }

  // Accept owner/repo format
  const shortMatch = trimmed.match(/^([a-zA-Z0-9._-]+)\/([a-zA-Z0-9._-]+)$/);
  if (shortMatch) {
    return { owner: shortMatch[1], repo: shortMatch[2] };
  }

  return null;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function formatUzDate(iso: string): string {
  try {
    const d = new Date(iso);
    const day = String(d.getDate()).padStart(2, '0');
    const month = String(d.getMonth() + 1).padStart(2, '0');
    const year = d.getFullYear();
    return `${day}.${month}.${year}`;
  } catch {
    return iso;
  }
}

export interface LocalFileRecord {
  path: string;
  size: number;
  content: string;
}

const LOCAL_IGNORE_PREFIXES = [
  'node_modules/',
  '.git/',
  'dist/',
  'build/',
  '.next/',
  'coverage/',
  'vendor/',
  '__pycache__/',
  '.venv/',
  'venv/',
];

const LOCAL_BINARY_EXTS = new Set([
  'png', 'jpg', 'jpeg', 'gif', 'webp', 'ico', 'bmp', 'woff', 'woff2', 'ttf', 'otf', 'eot',
  'mp3', 'wav', 'ogg', 'mp4', 'webm', 'mov', 'zip', 'tar', 'gz', 'rar', '7z', 'pdf', 'exe',
  'dll', 'so', 'dylib', 'wasm', 'lockb',
]);

export async function readLocalFolderFiles(fileList: FileList): Promise<{
  projectName: string;
  files: LocalFileRecord[];
}> {
  const rawFiles = Array.from(fileList);
  let projectName = 'Mahalliy Loyiha';

  const firstRel = (rawFiles[0] as File & { webkitRelativePath?: string })?.webkitRelativePath;
  if (firstRel && firstRel.includes('/')) {
    projectName = firstRel.split('/')[0];
  }

  const results: LocalFileRecord[] = [];
  for (const file of rawFiles) {
    const relRaw = (file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name;
    // Strip the top-level folder prefix if webkitRelativePath is present
    const relPath =
      relRaw.includes('/') && relRaw.startsWith(`${projectName}/`)
        ? relRaw.slice(projectName.length + 1)
        : relRaw;

    if (!relPath) continue;
    const lower = relPath.toLowerCase();
    if (LOCAL_IGNORE_PREFIXES.some((p) => lower.startsWith(p) || lower.includes(`/${p}`))) {
      continue;
    }
    const ext = lower.includes('.') ? lower.split('.').pop() || '' : '';
    if (ext && LOCAL_BINARY_EXTS.has(ext)) continue;
    if (file.size > 150_000) continue;

    try {
      const content = await file.text();
      if (content.includes('\u0000')) continue;
      results.push({ path: relPath, size: file.size, content });
    } catch {
      // skip unreadable files
    }
  }

  return { projectName, files: results };
}

