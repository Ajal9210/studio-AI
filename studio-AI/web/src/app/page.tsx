import Link from 'next/link';

const WORKFLOW_STEPS = [
  'Premiere Pro loyihasini oching — Studio AI avtomatik ulanadi',
  '8 ta montaj profilidan birini tanlang va START tugmasini bosing',
  '10 modulli AI Core media tahlili, sync, ritm va rangni tuzadi',
  'Premiere ichida tahrirlanadigan yangi Sequence yaratiladi',
  'Qo‘lda qilingan tahrirlaringiz Edit Preservation orqali saqlanadi',
];

export default function HomePage() {
  return (
    <div className="space-y-12">
      <section className="rounded-2xl border border-slate-800 bg-gradient-to-br from-slate-900 via-[#0d1526] to-slate-950 p-8 md:p-12">
        <p className="text-xs font-semibold uppercase tracking-widest text-blue-400">
          Karimov Production · Studio AI 1.0
        </p>
        <h1 className="mt-3 text-3xl font-bold tracking-tight text-white md:text-5xl">
          Adobe Premiere Pro uchun intellektual montaj boshqaruv tizimi
        </h1>
        <p className="mt-4 max-w-2xl text-slate-300">
          Asl media fayllaringiz va loyihangizga zarar yetkazmasdan 8 xil yo‘nalishda
          avtomatik tahlil, ko‘p kamerali sinxronizatsiya, Creative Memory va tayyor
          Sequence generatsiyasi.
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            href="/pricing"
            className="rounded-lg bg-blue-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-blue-500"
          >
            3 kunlik bepul sinovni boshlash
          </Link>
          <Link
            href="/products"
            className="rounded-lg border border-slate-700 bg-slate-900 px-5 py-2.5 text-sm font-semibold text-slate-200 hover:border-slate-500"
          >
            8 ta AI profilni ko‘rish
          </Link>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="font-semibold text-white">Asl media 100% himoyalangan</h2>
          <p className="mt-2 text-sm text-slate-400">
            Video, foto va audio fayllar faqat o‘qish rejimida SHA-256 bilan nazorat qilinadi.
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="font-semibold text-white">Hybrid Creative Memory</h2>
          <p className="mt-2 text-sm text-slate-400">
            Tizim sizning montaj didingizni o‘rganadi va Premiere tahrirlaringizni saqlab qoladi.
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-6">
          <h2 className="font-semibold text-white">Yillik $19 · Moslashuvchan paket</h2>
          <p className="mt-2 text-sm text-slate-400">
            3 ta asosiy funksiya tanlang, qo‘shimcha +3 tadan 12 tagacha kengaytiring.
          </p>
        </div>
      </section>

      <section className="rounded-xl border border-slate-800 bg-slate-900/40 p-6">
        <h2 className="text-xl font-semibold text-white">Asosiy ishlash tartibi</h2>
        <ol className="mt-4 space-y-2 text-sm text-slate-300">
          {WORKFLOW_STEPS.map((step, i) => (
            <li key={step} className="flex gap-3">
              <span className="font-mono text-blue-400">0{i + 1}.</span>
              <span>{step}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
