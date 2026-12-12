import { initializeApp, getApps, getApp } from 'firebase/app';
import { getAuth, GoogleAuthProvider, signInWithPopup, signOut } from 'firebase/auth';
import firebaseConfig from '../../firebase-applet-config.json';

const app = getApps().length ? getApp() : initializeApp(firebaseConfig);
export const auth = getAuth(app);
export const googleAuthProvider = new GoogleAuthProvider();

export const signInWithGoogle = () => signInWithPopup(auth, googleAuthProvider);
export const logOut = () => signOut(auth);

export async function authFetch(input: string, init: RequestInit = {}): Promise<Response> {
  await auth.authStateReady();
  const user = auth.currentUser;
  if (!user) {
    throw new Error('Avval hisobingizga kiring.');
  }
  const token = await user.getIdToken();
  const headers = new Headers(init.headers);
  headers.set('Authorization', `Bearer ${token}`);
  if (typeof init.body === 'string' && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  return fetch(input, { ...init, headers, cache: 'no-store' });
}

export interface UploadedReleaseResult {
  ok: boolean;
  id: string;
  channel: 'stable' | 'beta';
  version: string;
  fileName: string;
  downloadUrl: string;
  sha256: string;
  sizeBytes: number;
  fileReady: boolean;
}

export async function uploadReleaseExeWithProgress(params: {
  channel: 'stable' | 'beta';
  version: string;
  file: File;
  onProgress: (percent: number) => void;
}): Promise<UploadedReleaseResult> {
  await auth.authStateReady();
  const user = auth.currentUser;
  if (!user) {
    throw new Error('Avval hisobingizga kiring.');
  }
  const token = await user.getIdToken();

  return new Promise<UploadedReleaseResult>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/studio/admin/releases/upload', true);
    xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    xhr.setRequestHeader('Content-Type', 'application/octet-stream');
    xhr.setRequestHeader('X-Release-Channel', params.channel);
    xhr.setRequestHeader('X-Release-Version', params.version.trim());

    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && ev.total > 0) {
        params.onProgress(Math.min(99, Math.round((ev.loaded / ev.total) * 100)));
      }
    };

    xhr.onload = () => {
      let data: Record<string, unknown> = {};
      try {
        data = xhr.responseText ? (JSON.parse(xhr.responseText) as Record<string, unknown>) : {};
      } catch {
        data = {};
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        params.onProgress(100);
        resolve(data as unknown as UploadedReleaseResult);
      } else if (xhr.status === 413) {
        reject(
          new Error(
            'Fayl hajmi to‘g‘ridan-to‘g‘ri yuklash limitidan (32 MB) katta. .exe faylni GitHub Releases’ga joylab, «HTTPS havola» bo‘limi orqali e’lon qiling.',
          ),
        );
      } else {
        const detail =
          typeof data.detail === 'string' && data.detail
            ? data.detail
            : `Yuklashda xatolik (${xhr.status}).`;
        reject(new Error(detail));
      }
    };

    xhr.onerror = () => reject(new Error('Tarmoq xatoligi: faylni yuklab bo‘lmadi.'));
    xhr.onabort = () => reject(new Error('Fayl yuklash bekor qilindi.'));
    xhr.send(params.file);
  });
}
