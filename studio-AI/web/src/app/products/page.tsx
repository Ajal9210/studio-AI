const PROFILES = [
  { id: 'wedding_cinematic', name: '1. AI To‘y filmi', desc: 'To‘y va oilaviy marosimlar (ko‘p kamerali sinxron + hissiy ritm).' },
  { id: 'commercial_brand', name: '2. AI Reklama', desc: 'Reklama va korporativ roliklar.' },
  { id: 'product_showcase', name: '3. AI Mahsulot', desc: 'Mahsulot videolari va detal kadrlari.' },
  { id: 'social_reels', name: '4. AI Ijtimoiy tarmoqlar', desc: 'YouTube, Instagram, TikTok, Reels (9:16 vertikal ritm).' },
  { id: 'automotive_dynamic', name: '5. AI Avtomobil', desc: 'Avtomobil videolari uchun dinamik tezlik va kesimlar.' },
  { id: 'motion_design', name: '6. AI Motion Dizayn', desc: 'Motion graphics, titrlar va ritmik animatsiya.' },
  { id: 'event_documentary', name: '7. AI Tadbirlar', desc: 'Tadbir va reportajlar uchun nutqni saqlovchi montaj.' },
  { id: 'custom_flexible', name: '8. AI Maxsus profil', desc: 'Individual ijodiy loyihalar uchun erkin sozlamalar.' },
];

export default function ProductsPage() {
  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-3xl font-bold text-white">8 ta AI montaj profili</h1>
        <p className="mt-2 text-slate-400">
          Barcha profillar yagona 10 modulli Studio AI Core va Universal START tizimida ishlaydi.
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        {PROFILES.map((p) => (
          <div key={p.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="text-xs font-mono text-blue-400">{p.id}</div>
            <h2 className="mt-1 text-lg font-semibold text-white">{p.name}</h2>
            <p className="mt-2 text-sm text-slate-300">{p.desc}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
