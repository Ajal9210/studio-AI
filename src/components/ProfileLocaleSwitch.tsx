import { LOCALE_OPTIONS, type ProfileLocale } from '../lib/profileTranslations';

export function ProfileLocaleSwitch({
  locale,
  onChange,
  variant = 'dark',
}: {
  locale: ProfileLocale;
  onChange: (next: ProfileLocale) => void;
  variant?: 'dark' | 'portal';
}) {
  const containerClass =
    variant === 'portal'
      ? 'inline-flex items-center border border-slate-300 bg-slate-100 p-0.5 dark:border-slate-700 dark:bg-[#11151f] shrink-0'
      : 'inline-flex items-center border border-zinc-800 bg-[#111318] p-0.5 shrink-0';

  return (
    <div role="group" aria-label="Tilni tanlash" className={containerClass}>
      {LOCALE_OPTIONS.map((opt) => {
        const active = locale === opt.id;
        const btnClass =
          variant === 'portal'
            ? active
              ? 'bg-blue-600 text-white'
              : 'text-slate-600 hover:text-slate-950 dark:text-slate-300 dark:hover:text-white'
            : active
              ? 'bg-amber-500 text-zinc-950'
              : 'text-zinc-400 hover:text-zinc-100';
        return (
          <button
            key={opt.id}
            type="button"
            title={opt.title}
            aria-pressed={active}
            onClick={() => onChange(opt.id)}
            className={`px-2.5 py-1 text-[11px] font-semibold tracking-wide transition-colors whitespace-nowrap shrink-0 ${btnClass}`}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
