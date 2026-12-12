import { useState } from 'react';
import { ArrowLeft, Download, Maximize2, X } from 'lucide-react';
import webNoirImg from '../assets/images/web_creative_noir_1797063611846.jpg';
import webNordicImg from '../assets/images/web_creative_nordic_1797063611821.jpg';
import webSpatialImg from '../assets/images/web_creative_spatial_1797063615200.jpg';
import desktopNoirImg from '../assets/images/desktop_creative_noir_1797063613709.jpg';
import desktopNordicImg from '../assets/images/desktop_creative_nordic_1797063613874.jpg';
import desktopSpatialImg from '../assets/images/desktop_creative_spatial_1797063615607.jpg';

export interface DesignPreviewItem {
  id: string;
  group: 'web' | 'desktop';
  code: string;
  title: string;
  subtitle: string;
  palette: string;
  highlights: string[];
  image: string;
  downloadName: string;
  directUrl: string;
}

const DESIGN_ITEMS: DesignPreviewItem[] = [
  {
    id: 'web-1',
    group: 'web',
    code: 'Veb dizayn #1',
    title: 'Noir Atelier (Sodda va Qimmat Qora Minimal)',
    subtitle: 'Keng bo‘sh joy, bitta asosiy kadr va chiziqli toza jadval — ortiqcha kataklarsiz kino studiya ruhi',
    palette: '#0B0C0E · #13151A · #F5EFE6 (Issiq fil suyagi)',
    highlights: [
      'Ortiqcha qutilar yo‘q: matn, katta bo‘shliq va nozik chiziqlar bilan ajratilgan',
      'Bitta aniq harakat tugmasi va o‘qishga qulay jadvallar (#/admin-owner uchun)',
      'Zamonaviy kino va reklama studiyasi hissini beradi',
    ],
    image: webNoirImg,
    downloadName: 'studio-ai-web-1-noir-atelier.jpg',
    directUrl: '/design-previews/web-1.jpg',
  },
  {
    id: 'web-2',
    group: 'web',
    code: 'Veb dizayn #2',
    title: 'Nordic Paper (Yorug‘ Ijodiy Tahririyat)',
    subtitle: 'Yengil, nafas oladigan oq fon, yirik sarlavha va tartibli jadval — ko‘z uchun eng yengil dizayn',
    palette: '#F7F7F5 · #111111 · #2563EB (Kobalt ko‘k)',
    highlights: [
      'Butunlay toza tahririyat uslubi: og‘ir ramkalar o‘rniga keng masofa',
      'Foydalanuvchilar, obunalar va kalitlar jadvali juda oson skanerlanadi',
      'Zamonaviy Apple / Swiss studio darajasidagi soddalik',
    ],
    image: webNordicImg,
    downloadName: 'studio-ai-web-2-nordic-paper.jpg',
    directUrl: '/design-previews/web-2.jpg',
  },
  {
    id: 'web-3',
    group: 'web',
    code: 'Veb dizayn #3',
    title: 'Spatial Sand (Yumshoq Grafit va Qum Ohangi)',
    subtitle: 'Yumshoq burchakli shaffof bloklar va iliq qum urg‘ulari bilan yaratilgan zamonaviy ijodiy interfeys',
    palette: '#101318 · #1B1F27 · #E0C097 (Iliq qum)',
    highlights: [
      'Qattiq burchaklar o‘rniga yumshoq zamonaviy kartalar va sokin ranglar',
      'Har bir bo‘lim keng joyga ega va ko‘zni charchatmaydi',
      'Ijodiy muhit va boshqaruv paneli bir xil yumshoq ohangda',
    ],
    image: webSpatialImg,
    downloadName: 'studio-ai-web-3-spatial-sand.jpg',
    directUrl: '/design-previews/web-3.jpg',
  },
  {
    id: 'desktop-1',
    group: 'desktop',
    code: 'Desktop dizayn #1',
    title: 'Minimal Cinema Stage (Sodda Kino Pult)',
    subtitle: 'Chapda 4 ta bo‘lim, markazda katta kadr va ovoz to‘lqini, pastda esa 8 ta AI profil hamda bitta Start tugmasi',
    palette: '#101114 · #181B20 · #0EA5E9 (Osmon moviy)',
    highlights: [
      'Hech qanday murakkab tugmalar uyumiga o‘rin yo‘q — hammasi bir qarashda tushunarli',
      '8 ta AI profil pastki qatorda toza kadr sifatida tanlanadi',
      'Markaziy katta sahna va aniq audio to‘lqini orqali natijani ko‘rish oson',
    ],
    image: desktopNoirImg,
    downloadName: 'studio-ai-desktop-1-minimal-cinema.jpg',
    directUrl: '/design-previews/desktop-1.jpg',
  },
  {
    id: 'desktop-2',
    group: 'desktop',
    code: 'Desktop dizayn #2',
    title: 'Nordic Light Assistant (Yorug‘ Yengil Ilova)',
    subtitle: 'Yorqin oq karta, silliq bosqich satri va 4 ta yirik tezkor amal — eng sodda va tushunarli desktop ko‘rinishi',
    palette: '#F3F4F6 · #FFFFFF · #2563EB',
    highlights: [
      'Minimalizm: bitta loyiha kartasi, bitta progress satri, 4 ta asosiy amal',
      'Chap menyuda loyihalar va fayllar tartibli ro‘yxatda',
      'Kunduzgi foydalanishda juda tez va yengil ishlaydi',
    ],
    image: desktopNordicImg,
    downloadName: 'studio-ai-desktop-2-nordic-light.jpg',
    directUrl: '/design-previews/desktop-2.jpg',
  },
  {
    id: 'desktop-3',
    group: 'desktop',
    code: 'Desktop dizayn #3',
    title: 'Aether Dock (Pastki Dockli Ijodiy Oyna)',
    subtitle: 'Tepada 3 bosqich, markazda katta kadr va pastda suzib turuvchi shaffof dock panel — eng zamonaviy yondashuv',
    palette: '#12151C · #1A1E28 · #E0B354 (Yumshoq oltin)',
    highlights: [
      'Yon menyulardan xoli: butun e’tibor markaziy video kadrga qaratilgan',
      'Pastdagi ixcham dock orqali modullar va profillar o‘rtasida tezkor o‘tish',
      'Juda silliq, zamonaviy va ijodiy atmosfera',
    ],
    image: desktopSpatialImg,
    downloadName: 'studio-ai-desktop-3-aether-dock.jpg',
    directUrl: '/design-previews/desktop-3.jpg',
  },
];

interface DesignPreviewGalleryProps {
  onBackHome: () => void;
  onOpenAdminOwner: () => void;
}

export function DesignPreviewGallery({
  onBackHome,
  onOpenAdminOwner,
}: DesignPreviewGalleryProps) {
  const [zoomed, setZoomed] = useState<DesignPreviewItem | null>(null);

  const webItems = DESIGN_ITEMS.filter((item) => item.group === 'web');
  const desktopItems = DESIGN_ITEMS.filter((item) => item.group === 'desktop');

  const renderSection = (title: string, subtitle: string, items: DesignPreviewItem[]) => (
    <section className="space-y-6">
      <div className="border-b border-zinc-800 pb-4">
        <h2 className="text-xl font-semibold text-zinc-50 md:text-2xl">{title}</h2>
        <p className="mt-1 text-sm text-zinc-400">{subtitle}</p>
      </div>

      <div className="grid gap-8 lg:grid-cols-3">
        {items.map((item) => (
          <article
            key={item.id}
            className="flex flex-col overflow-hidden border border-zinc-800 bg-[#111318]"
          >
            <div className="group relative aspect-video w-full overflow-hidden border-b border-zinc-800 bg-black">
              <img
                src={item.image}
                alt={item.title}
                referrerPolicy="no-referrer"
                className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
              />
              <button
                type="button"
                onClick={() => setZoomed(item)}
                className="absolute right-3 top-3 inline-flex items-center gap-1.5 border border-zinc-700 bg-black/80 px-2.5 py-1.5 text-xs font-medium text-zinc-100 hover:border-amber-500 hover:text-amber-400"
              >
                <Maximize2 className="h-3.5 w-3.5" />
                Kattalashtirish
              </button>
            </div>

            <div className="flex flex-1 flex-col justify-between p-5 space-y-4">
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-mono font-semibold text-amber-400">{item.code}</span>
                  <span className="font-mono text-[11px] text-zinc-500">JPEG · 16:9</span>
                </div>
                <h3 className="text-base font-semibold text-zinc-50">{item.title}</h3>
                <p className="text-xs leading-relaxed text-zinc-400">{item.subtitle}</p>
                <p className="font-mono text-[11px] text-zinc-500">{item.palette}</p>
                <ul className="space-y-1 pt-1 text-xs text-zinc-300">
                  {item.highlights.map((point) => (
                    <li key={point} className="flex items-start gap-2">
                      <span className="mt-1.5 h-1 w-1 shrink-0 bg-amber-400" />
                      <span>{point}</span>
                    </li>
                  ))}
                </ul>
              </div>

              <div className="flex flex-wrap gap-2 pt-2 border-t border-zinc-800/80">
                <button
                  type="button"
                  onClick={() => setZoomed(item)}
                  className="flex-1 border border-zinc-700 px-3 py-2 text-xs font-medium text-zinc-100 hover:border-zinc-500"
                >
                  To‘liq ekranda ko‘rish
                </button>
                <a
                  href={item.directUrl}
                  download={item.downloadName}
                  className="inline-flex items-center justify-center gap-1.5 bg-amber-500 px-3 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-400"
                >
                  <Download className="h-3.5 w-3.5" />
                  JPEG yuklab olish
                </a>
              </div>
            </div>
          </article>
        ))}
      </div>
    </section>
  );

  return (
    <div className="mx-auto max-w-7xl px-6 py-12 space-y-14">
      <div className="flex flex-wrap items-end justify-between gap-6 border-b border-zinc-800 pb-6">
        <div className="max-w-3xl space-y-2">
          <p className="font-mono text-xs uppercase tracking-wider text-amber-400">
            Studio AI · Yangilangan kreativ va sodda dizayn namunalari (JPEG)
          </p>
          <h1 className="text-2xl font-semibold tracking-tight text-zinc-50 md:text-3xl">
            Kreativ, zamonaviy va sodda 6 ta JPEG dizayn namunasi
          </h1>
          <p className="text-sm leading-relaxed text-zinc-400">
            Ortiqcha kataklar va og‘ir jadvallarsiz, keng bo‘shliq va zamonaviy ijodiy muvozanat
            asosida tayyorlangan yangi namunalar. Qaysi Veb (#1, #2, #3) va qaysi Desktop (#1, #2,
            #3) varianti yoqqanini yozing — shuni barcha sahifalarga joriy qilamiz.
          </p>
        </div>

        <div className="flex flex-wrap gap-2.5">
          <button
            type="button"
            onClick={onBackHome}
            className="inline-flex items-center gap-1.5 border border-zinc-700 px-4 py-2 text-xs font-medium text-zinc-200 hover:border-zinc-500"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Bosh sahifa
          </button>
          <button
            type="button"
            onClick={onOpenAdminOwner}
            className="bg-zinc-100 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-white"
          >
            Hozirgi #/admin-owner
          </button>
        </div>
      </div>

      {renderSection(
        '1. Veb-sayt va #/admin-owner — Kreativ & Sodda (3 ta namuna)',
        'Keng nafas, toza tipografiya va ortiqcha yuklamasiz boshqaruv sahifalari.',
        webItems,
      )}

      {renderSection(
        '2. Desktop ilova (Studio AI) — Kreativ & Sodda (3 ta namuna)',
        'Kam sonli boshqaruv elementlari, katta kadr maydoni va qulay ishlash tartibi.',
        desktopItems,
      )}

      {zoomed && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/90 p-4 sm:p-8"
          role="dialog"
          aria-modal="true"
          aria-label={zoomed.title}
        >
          <div className="flex max-h-[92vh] w-full max-w-6xl flex-col overflow-hidden border border-zinc-700 bg-[#0d0f13]">
            <div className="flex flex-wrap items-center justify-between gap-4 border-b border-zinc-800 px-5 py-3.5">
              <div>
                <p className="font-mono text-xs text-amber-400">{zoomed.code}</p>
                <h3 className="text-sm font-semibold text-zinc-100 sm:text-base">{zoomed.title}</h3>
              </div>
              <div className="flex items-center gap-2.5">
                <a
                  href={zoomed.directUrl}
                  download={zoomed.downloadName}
                  className="inline-flex items-center gap-1.5 bg-amber-500 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-400"
                >
                  <Download className="h-3.5 w-3.5" />
                  JPEG yuklab olish
                </a>
                <button
                  type="button"
                  onClick={() => setZoomed(null)}
                  className="inline-flex items-center gap-1 border border-zinc-700 px-3 py-2 text-xs font-medium text-zinc-200 hover:border-zinc-500"
                >
                  <X className="h-4 w-4" />
                  Yopish
                </button>
              </div>
            </div>
            <div className="flex-1 overflow-auto bg-black p-2 sm:p-4">
              <img
                src={zoomed.image}
                alt={zoomed.title}
                referrerPolicy="no-referrer"
                className="mx-auto max-h-[75vh] w-auto object-contain"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
