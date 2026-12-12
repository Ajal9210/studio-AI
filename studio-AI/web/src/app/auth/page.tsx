'use client';

import Script from 'next/script';
import { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { apiRequest, setAuthToken } from '@/lib/api';

type AuthMode = 'login' | 'register' | 'forgot' | 'reset' | 'verify';

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize: (opts: {
            client_id: string;
            callback: (res: { credential?: string }) => void;
          }) => void;
          renderButton: (el: HTMLElement, opts: Record<string, string>) => void;
        };
      };
    };
  }
}

export default function AuthPage() {
  const router = useRouter();
  const googleBtnRef = useRef<HTMLDivElement | null>(null);
  const googleClientId = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID || '';

  const [mode, setMode] = useState<AuthMode>('login');
  const [email, setEmail] = useState('');
  const [fullName, setFullName] = useState('');
  const [password, setPassword] = useState('');
  const [tokenInput, setTokenInput] = useState('');
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [loading, setLoading] = useState(false);

  function initGoogleButton() {
    if (!googleClientId || !googleBtnRef.current || !window.google?.accounts?.id) {
      return;
    }
    window.google.accounts.id.initialize({
      client_id: googleClientId,
      callback: async (response) => {
        if (!response.credential) return;
        setError('');
        try {
          const data = await apiRequest<{ access_token: string }>('/api/v1/auth/google', {
            method: 'POST',
            body: JSON.stringify({ id_token: response.credential }),
          });
          setAuthToken(data.access_token);
          router.push('/cabinet');
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Google login xatosi');
        }
      },
    });
    googleBtnRef.current.innerHTML = '';
    window.google.accounts.id.renderButton(googleBtnRef.current, {
      theme: 'outline',
      size: 'large',
      width: '360',
    });
  }

  useEffect(() => {
    initGoogleButton();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [googleClientId]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setInfo('');
    setLoading(true);
    try {
      if (mode === 'login' || mode === 'register') {
        const endpoint = mode === 'login' ? '/api/v1/auth/login' : '/api/v1/auth/register';
        const body =
          mode === 'login' ? { email, password } : { email, full_name: fullName, password };
        const data = await apiRequest<{ access_token: string }>(endpoint, {
          method: 'POST',
          body: JSON.stringify(body),
        });
        setAuthToken(data.access_token);
        router.push('/cabinet');
        return;
      }
      if (mode === 'forgot') {
        const res = await apiRequest<{ ok: boolean; reset_token?: string | null }>(
          '/api/v1/auth/password/forgot',
          { method: 'POST', body: JSON.stringify({ email }) },
        );
        setInfo(
          res.reset_token
            ? `Mahalliy test tokeni yaratildi: ${res.reset_token}`
            : 'Agar email ro‘yxatda bo‘lsa, parolni tiklash ko‘rsatmasi pochta manzilingizga yuborildi.',
        );
        if (res.reset_token) {
          setTokenInput(res.reset_token);
        }
        setMode('reset');
        return;
      }
      if (mode === 'reset') {
        await apiRequest('/api/v1/auth/password/reset', {
          method: 'POST',
          body: JSON.stringify({ token: tokenInput, new_password: password }),
        });
        setInfo('Parol muvaffaqiyatli yangilandi. Endi tizimga kirishingiz mumkin.');
        setMode('login');
        return;
      }
      if (mode === 'verify') {
        await apiRequest('/api/v1/auth/verify-email', {
          method: 'POST',
          body: JSON.stringify({ token: tokenInput }),
        });
        setInfo('Email tasdiqlandi.');
        setMode('login');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Xatolik yuz berdi');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto max-w-md rounded-2xl border border-slate-800 bg-slate-900/80 p-6">
      {googleClientId && (
        <Script
          src="https://accounts.google.com/gsi/client"
          strategy="afterInteractive"
          onLoad={initGoogleButton}
        />
      )}
      <div className="flex gap-2">
        <button
          type="button"
          onClick={() => setMode('login')}
          className={`flex-1 rounded-lg py-2 text-sm font-medium ${mode === 'login' ? 'bg-blue-600 text-white' : 'bg-slate-800 text-slate-300'}`}
        >
          Kirish
        </button>
        <button
          type="button"
          onClick={() => setMode('register')}
          className={`flex-1 rounded-lg py-2 text-sm font-medium ${mode === 'register' ? 'bg-blue-600 text-white' : 'bg-slate-800 text-slate-300'}`}
        >
          Ro‘yxatdan o‘tish
        </button>
      </div>

      <form onSubmit={handleSubmit} className="mt-5 space-y-4">
        {mode === 'register' && (
          <input
            type="text"
            required
            placeholder="To‘liq ism"
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
        )}
        {(mode === 'login' || mode === 'register' || mode === 'forgot') && (
          <input
            type="email"
            required
            placeholder="Email manzil"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
        )}
        {(mode === 'reset' || mode === 'verify') && (
          <input
            type="text"
            required
            placeholder="Tasdiqlash / Tiklash tokeni"
            value={tokenInput}
            onChange={(e) => setTokenInput(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm font-mono text-white"
          />
        )}
        {(mode === 'login' || mode === 'register' || mode === 'reset') && (
          <input
            type="password"
            required
            minLength={8}
            placeholder={mode === 'reset' ? 'Yangi parol (kamida 8 belgi)' : 'Parol (kamida 8 belgi)'}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
        )}

        {error && <p className="text-sm text-red-400">{error}</p>}
        {info && <p className="text-sm text-emerald-300 break-all">{info}</p>}

        <button
          type="submit"
          disabled={loading}
          className="w-full rounded-lg bg-blue-600 py-2.5 text-sm font-semibold text-white hover:bg-blue-500 disabled:opacity-50"
        >
          {loading
            ? 'Yuklanmoqda...'
            : mode === 'login'
              ? 'Kirish'
              : mode === 'register'
                ? 'Hisob ochish'
                : mode === 'forgot'
                  ? 'Tiklash tokenini olish'
                  : mode === 'reset'
                    ? 'Parolni yangilash'
                    : 'Emailni tasdiqlash'}
        </button>
      </form>

      <div className="mt-4 flex justify-between text-xs text-slate-400">
        <button type="button" onClick={() => setMode('forgot')} className="hover:text-white">
          Parolni unutdingizmi?
        </button>
        <button type="button" onClick={() => setMode('verify')} className="hover:text-white">
          Email tasdiqlash
        </button>
      </div>

      <div className="mt-4 border-t border-slate-800 pt-4 text-center text-xs text-slate-400">
        {googleClientId ? (
          <div ref={googleBtnRef} className="flex justify-center" />
        ) : (
          <span>Google Login (`NEXT_PUBLIC_GOOGLE_CLIENT_ID`) sozlanganda avtomatik faollashadi.</span>
        )}
      </div>
    </div>
  );
}
