'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

const NAV_LINKS = [
  { href: '/', label: 'Bosh sahifa' },
  { href: '/products', label: '8 Profil' },
  { href: '/pricing', label: 'Tariflar' },
  { href: '/workspace', label: 'AI Workspace' },
  { href: '/cabinet', label: 'Kabinet' },
  { href: '/downloads', label: 'Yuklab olish' },
  { href: '/support', label: 'Yordam' },
  { href: '/admin/owner', label: 'Admin' },
];

export function Navbar() {
  const pathname = usePathname();
  return (
    <header className="sticky top-0 z-30 border-b border-slate-800 bg-slate-950/90 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3">
        <Link href="/" className="flex items-center gap-2 font-bold tracking-tight text-white">
          <span className="rounded bg-blue-600 px-2 py-0.5 text-xs">1.0</span>
          <span>STUDIO AI</span>
          <span className="hidden text-xs font-normal text-slate-400 sm:inline">
            · Karimov Production
          </span>
        </Link>
        <nav className="flex flex-wrap items-center gap-2 text-sm">
          {NAV_LINKS.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`rounded-md px-2.5 py-1.5 transition ${
                  active
                    ? 'bg-blue-600/20 text-blue-300'
                    : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                }`}
              >
                {item.label}
              </Link>
            );
          })}
          <Link
            href="/auth"
            className="ml-2 rounded-md bg-blue-600 px-3 py-1.5 font-medium text-white hover:bg-blue-500"
          >
            Kirish
          </Link>
        </nav>
      </div>
    </header>
  );
}
