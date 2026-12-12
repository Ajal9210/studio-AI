export const API_BASE =
  process.env.NEXT_PUBLIC_STUDIO_AI_API ||
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  'http://127.0.0.1:8000';

// Keep access token strictly in JS memory instead of localStorage to reduce XSS token theft risk.
let inMemoryToken: string | null = null;

export function getAuthToken(): string | null {
  return inMemoryToken;
}

export function setAuthToken(token: string | null): void {
  inMemoryToken = token ? token.trim() : null;
}

export function clearAuthToken(): void {
  inMemoryToken = null;
}

export async function logoutSession(): Promise<void> {
  const token = getAuthToken();
  clearAuthToken();
  if (!token) return;
  try {
    await fetch(`${API_BASE}/api/v1/auth/logout`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      cache: 'no-store',
    });
  } catch {
    // Session token has already been cleared locally.
  }
}

export function getSafeDownloadHref(rawUrl: string): string {
  const cleaned = (rawUrl || '').trim();
  if (cleaned.startsWith('/downloads/') && !cleaned.includes('..') && !cleaned.includes('//')) {
    return cleaned;
  }
  try {
    const parsed = new URL(cleaned);
    if (parsed.protocol === 'https:') {
      return parsed.toString();
    }
  } catch {
    // Fall through to safe local anchor.
  }
  return '#';
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getAuthToken();
  const headers = new Headers(options.headers || {});
  headers.set('Content-Type', 'application/json');
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    cache: 'no-store',
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || `API xatosi (${res.status})`);
  }
  return data as T;
}
