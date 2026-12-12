export default function SupportPage() {
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold text-white">Texnik yordam</h1>
      <div className="grid gap-4 md:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
          <h2 className="font-semibold text-white">Premiere Pro CEP ulanishi</h2>
          <p className="mt-2 text-sm text-slate-400">
            Desktop ilovasidan olingan mahalliy pairing tokenni Premiere Bridge paneliga kiriting.
            Asl loyiha va media fayllar hech qachon o‘zgartirilmaydi.
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6">
          <h2 className="font-semibold text-white">Qurilma va litsenziya yordami</h2>
          <p className="mt-2 text-sm text-slate-400">
            Qurilmani almashtirish uchun Device Manager orqali eski qurilmani o‘chirib,
            yangi kompyuterda aktivatsiya kodini kiriting.
          </p>
        </div>
      </div>
    </div>
  );
}
