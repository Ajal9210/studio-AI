'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';
import { API_BASE } from '@/lib/api';

interface BillingProvider {
  id: string;
  name: string;
  region: string;
  configured: boolean;
  webhook_mode: string;
}

const DEFAULT_PROVIDERS: BillingProvider[] = [
  {
    id: 'click',
    name: 'Click (Uzcard / Humo)',
    region: 'UZ',
    configured: false,
    webhook_mode: 'prepare_complete_signed',
  },
  {
    id: 'payme',
    name: 'Payme (Uzcard / Humo)',
    region: 'UZ',
    configured: false,
    webhook_mode: 'jsonrpc_basic_auth',
  },
  {
    id: 'stripe',
    name: 'Stripe (Visa / Mastercard)',
    region: 'GLOBAL',
    configured: false,
    webhook_mode: 'hmac_sha256_timestamped',
  },
];

export default function PricingPage() {
  const [addonPacks, setAddonPacks] = useState(0);
  const [yearlyPrice, setYearlyPrice] = useState(19);
  const [addonPrice, setAddonPrice] = useState(9);
  const [providers, setProviders] = useState<BillingProvider[]>(DEFAULT_PROVIDERS);

  useEffect(() => {
    fetch(`${API_BASE}/api/v1/billing/providers`, { cache: 'no-store' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!data) return;
        if (typeof data.yearly_price_usd === 'number') setYearlyPrice(data.yearly_price_usd);
        if (typeof data.addon_pack_price_usd === 'number') setAddonPrice(data.addon_pack_price_usd);
        if (Array.isArray(data.providers) && data.providers.length > 0) {
          setProviders(data.providers);
        }
      })
      .catch(() => {});
  }, []);

  const totalSlots = 3 + addonPacks * 3;
  const totalYearlyUsd = yearlyPrice + addonPacks * addonPrice;

  return (
    <div className="space-y-10">
      <div className="border-b border-slate-800 pb-6">
        <h1 className="text-3xl font-bold text-white">Litsenziya va tariflar</h1>
        <p className="mt-2 max-w-2xl text-slate-400">
          3 kunlik sinov, ${yearlyPrice} yillik asosiy obuna va qolgan AI kreditlarni keyingi
          davrga to‘liq o‘tkazish. Barcha to‘lovlar serverda imzo bilan tasdiqlanadi.
        </p>
      </div>

      <div className="grid gap-6 md:grid-cols-3">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="text-lg font-semibold text-white">Trial · 3 kun</h2>
          <div className="mt-2 font-mono text-3xl font-bold tabular-nums text-white">$0</div>
          <ul className="mt-4 space-y-2 text-sm text-slate-300">
            <li>Har bir hisob uchun 1 marta</li>
            <li>3 ta funksiya sloti va 10 AI kredit</li>
            <li>Muddat tugagach loyihalar ochiq qoladi</li>
          </ul>
          <Link
            href="/cabinet/licenses"
            className="mt-6 block rounded-lg bg-slate-800 py-2 text-center text-sm font-medium text-white hover:bg-slate-700"
          >
            Trial olish
          </Link>
        </div>

        <div className="rounded-xl border border-blue-500/60 bg-slate-900 p-6">
          <h2 className="text-lg font-semibold text-white">Asosiy yillik obuna</h2>
          <div className="mt-2 font-mono text-3xl font-bold tabular-nums text-blue-400">
            ${totalYearlyUsd} / yil
          </div>
          <ul className="mt-4 space-y-2 text-sm text-slate-300">
            <li>Tanlangan slotlar: {totalSlots} / 12 ta funksiya</li>
            <li>AI kreditlar keyingi davrga o‘tadi</li>
            <li>3 kunlik oflayn grace davri</li>
          </ul>
          <Link
            href="/auth"
            className="mt-6 block rounded-lg bg-blue-600 py-2 text-center text-sm font-semibold text-white hover:bg-blue-500"
          >
            Obuna bo‘lish
          </Link>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="text-lg font-semibold text-white">Qo‘shimcha paketlar</h2>
          <div className="mt-2 font-mono text-3xl font-bold tabular-nums text-white">
            +${addonPrice} / +3 slot
          </div>
          <div className="mt-4 grid grid-cols-4 gap-2">
            {[0, 1, 2, 3].map((count) => (
              <button
                key={count}
                type="button"
                onClick={() => setAddonPacks(count)}
                className={`rounded-lg border py-2 font-mono text-xs tabular-nums ${
                  addonPacks === count
                    ? 'border-blue-500 bg-blue-600 text-white'
                    : 'border-slate-700 bg-slate-950 text-slate-300 hover:border-slate-500'
                }`}
              >
                {3 + count * 3} slot
              </button>
            ))}
          </div>
          <p className="mt-4 text-xs text-slate-400">
            Asosiy 3 ta funksiyadan tashqari +3 tadan 12 ta funksiyagacha kengaytirish mumkin.
          </p>
        </div>
      </div>

      <section className="border-t border-slate-800 pt-6">
        <h2 className="text-lg font-semibold text-white">To‘lov tizimlari</h2>
        <div className="mt-4 divide-y divide-slate-800 border-y border-slate-800">
          {providers.map((provider) => (
            <div
              key={provider.id}
              className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"
            >
              <div>
                <span className="font-medium text-white">{provider.name}</span>
                <span className="ml-3 text-xs text-slate-400">{provider.region}</span>
              </div>
              <div className="font-mono text-xs text-slate-300">
                {provider.configured ? 'Kalit ulangan' : 'Server muhitida sozlanadi'}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
