import type { Metadata } from 'next';
import { Navbar } from '@/components/Navbar';
import './globals.css';

export const metadata: Metadata = {
  title: 'Studio AI 1.0 · Karimov Production',
  description:
    'Adobe Premiere Pro uchun intellektual montaj boshqaruv tizimi — 8 ta AI profil, Universal START va Hybrid Creative Memory.',
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="uz">
      <body className="min-h-screen bg-[#080b12] text-slate-100 antialiased">
        <Navbar />
        <main className="mx-auto max-w-7xl px-4 py-8">{children}</main>
      </body>
    </html>
  );
}
