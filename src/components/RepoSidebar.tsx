import { useMemo, useState, type FormEvent } from 'react';
import {
  Code2,
  FolderGit2,
  FolderUp,
  KeyRound,
  Lock,
  LogOut,
  Moon,
  Search,
  Sun,
} from 'lucide-react';
import type { GitHubRepo, GitHubUser } from '../types/studio';
import { formatUzDate, parseGitHubRepoInput } from '../lib/oauthOrigin';

interface RepoSidebarProps {
  connected: boolean;
  user: GitHubUser | null;
  repos: GitHubRepo[];
  reposLoading: boolean;
  selectedRepoFullName: string | null;
  onSelectRepo: (owner: string, repo: string) => void;
  onOpenPublicRepo: (owner: string, repo: string) => void;
  onOpenStudioWorkspace: () => void;
  onTriggerLocalFolder: () => void;
  onConnectOAuth: () => void;
  onLogout: () => void;
  onOpenSetupGuide: () => void;
  connectingOAuth: boolean;
  darkMode: boolean;
  onToggleDarkMode: () => void;
}

export function RepoSidebar({
  connected,
  user,
  repos,
  reposLoading,
  selectedRepoFullName,
  onSelectRepo,
  onOpenPublicRepo,
  onOpenStudioWorkspace,
  onTriggerLocalFolder,
  onConnectOAuth,
  onLogout,
  onOpenSetupGuide,
  connectingOAuth,
  darkMode,
  onToggleDarkMode,
}: RepoSidebarProps) {
  const [search, setSearch] = useState('');
  const [visibilityFilter, setVisibilityFilter] = useState<'all' | 'public' | 'private'>('all');
  const [publicUrlInput, setPublicUrlInput] = useState('');
  const [publicUrlError, setPublicUrlError] = useState<string | null>(null);

  const filteredRepos = useMemo(() => {
    const q = search.trim().toLowerCase();
    return repos.filter((r) => {
      if (visibilityFilter === 'public' && r.private) return false;
      if (visibilityFilter === 'private' && !r.private) return false;
      if (!q) return true;
      return (
        r.full_name.toLowerCase().includes(q) ||
        (r.description ?? '').toLowerCase().includes(q) ||
        (r.language ?? '').toLowerCase().includes(q)
      );
    });
  }, [repos, search, visibilityFilter]);

  const handlePublicSubmit = (e: FormEvent) => {
    e.preventDefault();
    const parsed = parseGitHubRepoInput(publicUrlInput);
    if (!parsed) {
      setPublicUrlError('Namuna: owner/repo yoki https://github.com/owner/repo');
      return;
    }
    setPublicUrlError(null);
    onOpenPublicRepo(parsed.owner, parsed.repo);
  };

  return (
    <aside className="flex h-full w-full flex-col border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-950 md:w-[280px] md:shrink-0">
      <div className="border-b border-slate-200 p-4 dark:border-slate-800">
        {connected && user ? (
          <div className="flex items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2.5">
              <img
                src={user.avatar_url}
                alt={user.login}
                referrerPolicy="no-referrer"
                className="h-8 w-8 shrink-0 rounded-full border border-slate-200 object-cover dark:border-slate-700"
              />
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100">
                  {user.name || user.login}
                </p>
                <p className="truncate font-mono text-xs text-slate-500 dark:text-slate-400">
                  @{user.login}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onLogout}
              title="Hisobdan chiqish"
              aria-label="Hisobdan chiqish"
              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-100"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        ) : (
          <div className="space-y-2.5">
            <p className="text-xs font-medium text-slate-600 dark:text-slate-400">
              Yopiq va shaxsiy repozitoriylar uchun GitHub hisobingizni ulang.
            </p>
            <button
              type="button"
              onClick={onConnectOAuth}
              disabled={connectingOAuth}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:opacity-60 whitespace-nowrap"
            >
              <FolderGit2 className="h-4 w-4 shrink-0" />
              {connectingOAuth ? 'Ulanmoqda...' : 'GitHub bilan ulash'}
            </button>
            <button
              type="button"
              onClick={onOpenSetupGuide}
              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-50 hover:text-slate-900 dark:border-slate-800 dark:text-slate-400 dark:hover:bg-slate-900 dark:hover:text-slate-200 whitespace-nowrap"
            >
              <KeyRound className="h-3.5 w-3.5 shrink-0" />
              OAuth sozlash yo‘riqnomasi
            </button>
          </div>
        )}
      </div>

      <div className="border-b border-slate-200 p-3 dark:border-slate-800">
        <form onSubmit={handlePublicSubmit} className="space-y-1.5">
          <label
            htmlFor="public-repo-input"
            className="block text-xs font-medium text-slate-600 dark:text-slate-400"
          >
            Ommaviy GitHub havolasi bilan ochish
          </label>
          <div className="flex gap-1.5">
            <input
              id="public-repo-input"
              type="text"
              value={publicUrlInput}
              onChange={(e) => setPublicUrlInput(e.target.value)}
              placeholder="owner/repo yoki URL"
              className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 font-mono text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none dark:border-slate-800 dark:bg-slate-900 dark:text-slate-100"
            />
            <button
              type="submit"
              className="shrink-0 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200 dark:hover:bg-slate-700 whitespace-nowrap"
            >
              Ochish
            </button>
          </div>
          {publicUrlError && (
            <p className="text-[11px] text-red-600 dark:text-red-400">{publicUrlError}</p>
          )}
        </form>

        <button
          type="button"
          onClick={onTriggerLocalFolder}
          className="mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800 whitespace-nowrap"
        >
          <FolderUp className="h-3.5 w-3.5 shrink-0" />
          Kompyuterdan papka yuklash
        </button>
      </div>

      {connected && (
        <div className="border-b border-slate-200 p-3 space-y-2.5 dark:border-slate-800">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Repozitoriy qidirish..."
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-2.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none dark:border-slate-800 dark:bg-slate-900 dark:text-slate-100"
            />
          </div>

          <div className="grid grid-cols-3 gap-1 rounded-lg bg-slate-100 p-1 dark:bg-slate-900">
            <button
              type="button"
              onClick={() => setVisibilityFilter('all')}
              className={`rounded-md py-1 text-xs font-medium transition-colors whitespace-nowrap ${
                visibilityFilter === 'all'
                  ? 'bg-white text-slate-900 shadow-xs dark:bg-slate-800 dark:text-slate-100'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              Barchasi
            </button>
            <button
              type="button"
              onClick={() => setVisibilityFilter('public')}
              className={`rounded-md py-1 text-xs font-medium transition-colors whitespace-nowrap ${
                visibilityFilter === 'public'
                  ? 'bg-white text-slate-900 shadow-xs dark:bg-slate-800 dark:text-slate-100'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              Ommaviy
            </button>
            <button
              type="button"
              onClick={() => setVisibilityFilter('private')}
              className={`rounded-md py-1 text-xs font-medium transition-colors whitespace-nowrap ${
                visibilityFilter === 'private'
                  ? 'bg-white text-slate-900 shadow-xs dark:bg-slate-800 dark:text-slate-100'
                  : 'text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              Yopiq
            </button>
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-2">
        {!connected ? (
          <div className="p-3 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
            GitHub OAuth ulangandan so‘ng barcha shaxsiy va jamoaviy repozitoriylaringiz shu yerda ko‘rinadi.
          </div>
        ) : reposLoading ? (
          <div className="space-y-2 p-2">
            {Array.from({ length: 6 }).map((_, idx) => (
              <div
                key={idx}
                className="h-14 animate-pulse rounded-lg bg-slate-100 dark:bg-slate-900"
              />
            ))}
          </div>
        ) : filteredRepos.length === 0 ? (
          <div className="p-4 text-center text-xs text-slate-500 dark:text-slate-400">
            Mos repozitoriy topilmadi.
          </div>
        ) : (
          <div className="space-y-1">
            {filteredRepos.map((repo) => {
              const active = selectedRepoFullName === repo.full_name;
              return (
                <button
                  key={repo.id}
                  type="button"
                  onClick={() => onSelectRepo(repo.owner.login, repo.name)}
                  className={`w-full rounded-lg border p-2.5 text-left transition-colors ${
                    active
                      ? 'border-blue-500/40 bg-blue-50/70 dark:border-blue-500/40 dark:bg-blue-950/30'
                      : 'border-transparent hover:bg-slate-50 dark:hover:bg-slate-900/70'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-semibold text-slate-900 dark:text-slate-100">
                      {repo.name}
                    </span>
                    {repo.private && (
                      <Lock className="h-3 w-3 shrink-0 text-slate-400" aria-label="Yopiq" />
                    )}
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400 tabular-nums">
                    <span>{repo.language || 'Kod'}</span>
                    <span aria-hidden="true">·</span>
                    <span>{repo.private ? 'Yopiq' : 'Ommaviy'}</span>
                    <span aria-hidden="true">·</span>
                    <span>{formatUzDate(repo.updated_at)}</span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div className="border-t border-slate-200 p-3 dark:border-slate-800">
        <button
          type="button"
          onClick={onOpenStudioWorkspace}
          className="flex w-full items-center justify-center gap-2 rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 whitespace-nowrap"
        >
          <Code2 className="h-3.5 w-3.5 shrink-0" />
          studio-AI kodlarini ochish
        </button>
      </div>

      <div className="flex items-center justify-between border-t border-slate-200 px-3 py-2.5 dark:border-slate-800">
        <span className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
          {connected ? `${repos.length} ta repozitoriy` : 'OAuth ulanmagan'}
        </span>
        <button
          type="button"
          onClick={onToggleDarkMode}
          aria-label="Mavzuni almashtirish"
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-100 dark:border-slate-800 dark:text-slate-300 dark:hover:bg-slate-900 whitespace-nowrap"
        >
          {darkMode ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
          {darkMode ? 'Yorug‘' : 'Qorong‘i'}
        </button>
      </div>
    </aside>
  );
}
