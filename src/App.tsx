/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from 'react';
import {
  CheckCircle2,
  Code2,
  FolderGit2,
  FolderUp,
  GitBranch,
  Layers,
  MessageSquare,
  ShieldAlert,
} from 'lucide-react';
import type {
  AuditResponseMeta,
  ChatTurn,
  FeatureExtensionPlan,
  GitHubBranch,
  GitHubRepo,
  GitHubTreeItem,
  GitHubUser,
  RepoAuditResult,
  StudioTab,
} from './types/studio';
import { authFetch } from './lib/firebase';
import {
  formatBytes,
  formatUzDate,
  isTrustedOAuthOrigin,
  parseGitHubRepoInput,
  readLocalFolderFiles,
  type LocalFileRecord,
} from './lib/oauthOrigin';
import { StudioAiWebsite } from './components/StudioAiWebsite';

const OAuthSetupModal = lazy(() =>
  import('./components/OAuthSetupModal').then((m) => ({ default: m.OAuthSetupModal })),
);
const RepoSidebar = lazy(() =>
  import('./components/RepoSidebar').then((m) => ({ default: m.RepoSidebar })),
);
const FileTreeExplorer = lazy(() =>
  import('./components/FileTreeExplorer').then((m) => ({ default: m.FileTreeExplorer })),
);
const CodeViewer = lazy(() =>
  import('./components/CodeViewer').then((m) => ({ default: m.CodeViewer })),
);
const AuditPanel = lazy(() =>
  import('./components/AuditPanel').then((m) => ({ default: m.AuditPanel })),
);
const FeatureStudioPanel = lazy(() =>
  import('./components/FeatureStudioPanel').then((m) => ({ default: m.FeatureStudioPanel })),
);
const RepoChatPanel = lazy(() =>
  import('./components/RepoChatPanel').then((m) => ({ default: m.RepoChatPanel })),
);
const StudioAiPortal = lazy(() =>
  import('./components/StudioAiPortal').then((m) => ({ default: m.StudioAiPortal })),
);

interface LocalProjectState {
  name: string;
  files: LocalFileRecord[];
}

export default function App() {
  const [surfaceMode, setSurfaceMode] = useState<'website' | 'studio'>('website');
  const [darkMode, setDarkMode] = useState(false);

  // Auth state
  const [connected, setConnected] = useState(false);
  const [user, setUser] = useState<GitHubUser | null>(null);
  const [connectingOAuth, setConnectingOAuth] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [setupModalOpen, setSetupModalOpen] = useState(false);

  const popupRef = useRef<Window | null>(null);
  const pollTimerRef = useRef<number | null>(null);
  const folderInputRef = useRef<HTMLInputElement | null>(null);
  const studioInitializedRef = useRef(false);
  const pendingStudioFileRef = useRef<string | null>(null);

  // Repos list
  const [repos, setRepos] = useState<GitHubRepo[]>([]);
  const [reposLoading, setReposLoading] = useState(false);

  // Quick hero public URL input
  const [heroUrlInput, setHeroUrlInput] = useState('');
  const [heroUrlError, setHeroUrlError] = useState<string | null>(null);

  // Selected repo OR local project workspace
  const [activeRepo, setActiveRepo] = useState<GitHubRepo | null>(null);
  const [localProject, setLocalProject] = useState<LocalProjectState | null>(null);
  const [branches, setBranches] = useState<GitHubBranch[]>([]);
  const [selectedBranch, setSelectedBranch] = useState<string>('');
  const [repoLoading, setRepoLoading] = useState(false);
  const [repoError, setRepoError] = useState<string | null>(null);

  // File tree & viewer
  const [treeItems, setTreeItems] = useState<GitHubTreeItem[]>([]);
  const [treeLoading, setTreeLoading] = useState(false);
  const [selectedFilePath, setSelectedFilePath] = useState<string | null>(null);
  const [fileContent, setFileContent] = useState('');
  const [fileSize, setFileSize] = useState(0);
  const [fileIsBinary, setFileIsBinary] = useState(false);
  const [fileLoading, setFileLoading] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);

  // Active tab
  const [activeTab, setActiveTab] = useState<StudioTab>('portal');

  // Audit state
  const [auditResult, setAuditResult] = useState<RepoAuditResult | null>(null);
  const [auditMeta, setAuditMeta] = useState<AuditResponseMeta | null>(null);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditError, setAuditError] = useState<string | null>(null);

  // Feature generator state
  const [prefilledFeaturePrompt, setPrefilledFeaturePrompt] = useState('');
  const [featurePlan, setFeaturePlan] = useState<FeatureExtensionPlan | null>(null);
  const [featureLoading, setFeatureLoading] = useState(false);
  const [featureError, setFeatureError] = useState<string | null>(null);

  // Chat state
  const [chatMessages, setChatMessages] = useState<ChatTurn[]>([]);
  const [chatLoading, setChatLoading] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);

  const activeProjectLabel = activeRepo
    ? activeRepo.full_name
    : localProject
      ? localProject.name
      : null;

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) root.classList.add('dark');
    else root.classList.remove('dark');
  }, [darkMode]);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const loadUserRepos = useCallback(async () => {
    setReposLoading(true);
    try {
      const resp = await fetch('/api/github/repos', { credentials: 'include' });
      if (!resp.ok) throw new Error('Repozitoriylarni yuklab bo‘lmadi');
      const data = (await resp.json()) as { repos: GitHubRepo[] };
      setRepos(data.repos ?? []);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Repozitoriylarni yuklashda xatolik');
    } finally {
      setReposLoading(false);
    }
  }, []);

  const refreshAuthStatus = useCallback(async () => {
    try {
      const resp = await fetch('/api/auth/status', { credentials: 'include' });
      if (!resp.ok) return;
      const data = (await resp.json()) as {
        connected: boolean;
        user: GitHubUser | null;
      };
      setConnected(data.connected);
      setUser(data.user);
      if (data.connected) {
        await loadUserRepos();
      } else {
        setRepos([]);
      }
    } catch {
      // ignore initial status check errors
    }
  }, [loadUserRepos]);

  useEffect(() => {
    if (surfaceMode !== 'studio') return;
    void refreshAuthStatus();
  }, [refreshAuthStatus, surfaceMode]);

  useEffect(() => {
    const handleMessage = (event: MessageEvent) => {
      if (!isTrustedOAuthOrigin(event.origin)) return;
      if (!popupRef.current || event.source !== popupRef.current) return;

      if (event.data?.type === 'OAUTH_AUTH_SUCCESS') {
        stopPolling();
        popupRef.current = null;
        setConnectingOAuth(false);
        setAuthError(null);
        refreshAuthStatus();
      } else if (event.data?.type === 'OAUTH_AUTH_ERROR') {
        stopPolling();
        popupRef.current = null;
        setConnectingOAuth(false);
        setAuthError(event.data.error || 'GitHub autentifikatsiyasida xatolik yuz berdi');
      }
    };

    window.addEventListener('message', handleMessage);
    return () => {
      window.removeEventListener('message', handleMessage);
      stopPolling();
    };
  }, [refreshAuthStatus, stopPolling]);

  const handleConnectOAuth = async () => {
    setAuthError(null);
    setConnectingOAuth(true);
    try {
      const resp = await fetch('/api/auth/url', { credentials: 'include' });
      const data = (await resp.json()) as {
        url?: string;
        error?: string;
        missingConfig?: boolean;
      };
      if (!resp.ok || !data.url) {
        setConnectingOAuth(false);
        if (data.missingConfig) {
          setSetupModalOpen(true);
        } else {
          setAuthError(data.error || 'GitHub OAuth havolasini olib bo‘lmadi');
        }
        return;
      }

      const popup = window.open(data.url, 'oauth_popup', 'width=600,height=700');
      if (!popup) {
        setConnectingOAuth(false);
        setAuthError('Brauzer qalqib chiquvchi oynani (popup) blokladi. Iltimos, ruxsat bering.');
        return;
      }

      popupRef.current = popup;
      stopPolling();
      pollTimerRef.current = window.setInterval(async () => {
        if (!popup.closed) return;
        stopPolling();
        popupRef.current = null;
        setConnectingOAuth(false);
        await refreshAuthStatus();
      }, 500);
    } catch (err) {
      setConnectingOAuth(false);
      setAuthError(err instanceof Error ? err.message : 'OAuth ulanish xatosi');
    }
  };

  const handleLogout = async () => {
    try {
      await fetch('/api/auth/logout', {
        method: 'POST',
        credentials: 'include',
      });
      setConnected(false);
      setUser(null);
      setRepos([]);
    } catch {
      // ignore
    }
  };

  const loadFile = useCallback(
    async (owner: string, repo: string, branch: string, filePath: string) => {
      setSelectedFilePath(filePath);
      setFileLoading(true);
      setFileError(null);
      try {
        const params = new URLSearchParams({
          owner,
          repo,
          branch,
          path: filePath,
        });
        const resp = await fetch(`/api/github/file?${params.toString()}`, {
          credentials: 'include',
        });
        const data = (await resp.json()) as {
          content?: string;
          size?: number;
          isBinary?: boolean;
          error?: string;
        };
        if (!resp.ok) throw new Error(data.error || 'Faylni yuklab bo‘lmadi');
        setFileContent(data.content ?? '');
        setFileSize(data.size ?? 0);
        setFileIsBinary(Boolean(data.isBinary));
      } catch (err) {
        setFileError(err instanceof Error ? err.message : 'Faylni o‘qishda xatolik');
      } finally {
        setFileLoading(false);
      }
    },
    [],
  );

  const selectLocalFile = useCallback((files: LocalFileRecord[], filePath: string) => {
    const found = files.find((f) => f.path === filePath);
    setSelectedFilePath(filePath);
    setFileError(null);
    setFileLoading(false);
    if (found) {
      setFileContent(found.content);
      setFileSize(found.size);
      setFileIsBinary(false);
    } else {
      setFileError('Fayl topilmadi');
    }
  }, []);

  const loadTree = useCallback(
    async (owner: string, repo: string, branch: string) => {
      setTreeLoading(true);
      setTreeItems([]);
      setSelectedFilePath(null);
      setFileContent('');
      try {
        const params = new URLSearchParams({ owner, repo, branch });
        const resp = await fetch(`/api/github/tree?${params.toString()}`, {
          credentials: 'include',
        });
        const data = (await resp.json()) as {
          items?: GitHubTreeItem[];
          error?: string;
        };
        if (!resp.ok) throw new Error(data.error || 'Fayllar daraxtini yuklab bo‘lmadi');
        const items = data.items ?? [];
        setTreeItems(items);

        const preferred =
          items.find((i) => i.type === 'blob' && i.path.toLowerCase() === 'readme.md') ||
          items.find((i) => i.type === 'blob' && i.path.toLowerCase() === 'package.json') ||
          items.find((i) => i.type === 'blob');
        if (preferred) {
          void loadFile(owner, repo, branch, preferred.path);
        }
      } catch (err) {
        setRepoError(err instanceof Error ? err.message : 'Fayllar daraxtini yuklashda xatolik');
      } finally {
        setTreeLoading(false);
      }
    },
    [loadFile],
  );

  const openRepository = useCallback(
    async (owner: string, repo: string) => {
      setRepoLoading(true);
      setRepoError(null);
      setLocalProject(null);
      setAuditResult(null);
      setAuditMeta(null);
      setAuditError(null);
      setFeaturePlan(null);
      setFeatureError(null);
      setChatMessages([]);
      setChatError(null);

      try {
        const params = new URLSearchParams({ owner, repo });
        const resp = await fetch(`/api/github/repo?${params.toString()}`, {
          credentials: 'include',
        });
        const data = (await resp.json()) as {
          repo?: GitHubRepo;
          branches?: GitHubBranch[];
          error?: string;
        };
        if (!resp.ok || !data.repo) {
          throw new Error(data.error || 'Repozitoriy topilmadi');
        }
        setActiveRepo(data.repo);
        setBranches(data.branches ?? []);
        const defaultBranch = data.repo.default_branch;
        setSelectedBranch(defaultBranch);
        await loadTree(data.repo.owner.login, data.repo.name, defaultBranch);
      } catch (err) {
        setRepoError(err instanceof Error ? err.message : 'Repozitoriyni ochib bo‘lmadi');
      } finally {
        setRepoLoading(false);
      }
    },
    [loadTree],
  );

  const handleFolderSelected = async (e: ChangeEvent<HTMLInputElement>) => {
    const fileList = e.target.files;
    if (!fileList || fileList.length === 0) return;

    setRepoError(null);
    setActiveRepo(null);
    setBranches([]);
    setSelectedBranch('mahalliy');
    setAuditResult(null);
    setAuditMeta(null);
    setAuditError(null);
    setFeaturePlan(null);
    setFeatureError(null);
    setChatMessages([]);
    setChatError(null);
    setTreeLoading(true);

    try {
      const { projectName, files } = await readLocalFolderFiles(fileList);
      if (files.length === 0) {
        setRepoError('Tanlangan papkada o‘qiladigan kod fayllari topilmadi.');
        setTreeLoading(false);
        return;
      }

      setLocalProject({ name: projectName, files });

      const items: GitHubTreeItem[] = files.map((f) => ({
        path: f.path,
        mode: '100644',
        type: 'blob',
        sha: f.path,
        size: f.size,
      }));
      setTreeItems(items);

      const preferred =
        files.find((f) => f.path.toLowerCase() === 'readme.md') ||
        files.find((f) => f.path.toLowerCase() === 'package.json') ||
        files[0];
      if (preferred) {
        selectLocalFile(files, preferred.path);
      }
    } catch {
      setRepoError('Papka fayllarini o‘qishda xatolik yuz berdi.');
    } finally {
      setTreeLoading(false);
      e.target.value = '';
    }
  };

  const openStudioWorkspace = useCallback(async () => {
    setRepoError(null);
    setActiveRepo(null);
    setBranches([]);
    setSelectedBranch('mahalliy');
    setAuditResult(null);
    setAuditMeta(null);
    setAuditError(null);
    setFeaturePlan(null);
    setFeatureError(null);
    setChatMessages([]);
    setChatError(null);
    setTreeLoading(true);
    try {
      const resp = await authFetch('/api/studio-ai/workspace');
      const data = (await resp.json()) as {
        name?: string;
        files?: LocalFileRecord[];
        error?: string;
        detail?: string;
      };
      if (!resp.ok || !Array.isArray(data.files)) {
        throw new Error(data.detail || data.error || 'studio-AI loyiha kodlarini yuklab bo‘lmadi.');
      }
      const files = data.files;
      setLocalProject({ name: data.name || 'studio-AI', files });
      const items: GitHubTreeItem[] = files.map((f) => ({
        path: f.path,
        mode: '100644',
        type: 'blob',
        sha: f.path,
        size: f.size,
      }));
      setTreeItems(items);
      const requestedFile = pendingStudioFileRef.current;
      pendingStudioFileRef.current = null;
      const preferred =
        (requestedFile ? files.find((f) => f.path === requestedFile) : undefined) ||
        files.find((f) => f.path === 'src/wedding_editor/automation.py') ||
        files.find((f) => f.path.toLowerCase() === 'readme.md') ||
        files[0];
      if (preferred) {
        selectLocalFile(files, preferred.path);
      }
      setActiveTab(requestedFile ? 'code' : 'portal');
    } catch (err) {
      setRepoError(
        err instanceof Error ? err.message : 'Loyiha fayllarini yuklashda xatolik yuz berdi.',
      );
    } finally {
      setTreeLoading(false);
    }
  }, [selectLocalFile]);

  useEffect(() => {
    if (surfaceMode !== 'studio' || studioInitializedRef.current) return;
    studioInitializedRef.current = true;
    void openStudioWorkspace();
  }, [openStudioWorkspace, surfaceMode]);

  const handleTriggerLocalFolder = () => {
    folderInputRef.current?.click();
  };

  const handleHeroPublicSubmit = (e: FormEvent) => {
    e.preventDefault();
    const parsed = parseGitHubRepoInput(heroUrlInput);
    if (!parsed) {
      setHeroUrlError('Namuna: owner/repo yoki https://github.com/owner/repo');
      return;
    }
    setHeroUrlError(null);
    void openRepository(parsed.owner, parsed.repo);
  };

  const handleBranchChange = async (newBranch: string) => {
    if (!activeRepo) return;
    setSelectedBranch(newBranch);
    await loadTree(activeRepo.owner.login, activeRepo.name, newBranch);
  };

  const buildAiTargetPayload = () => {
    if (localProject) {
      return { localProject };
    }
    if (activeRepo) {
      return {
        owner: activeRepo.owner.login,
        repo: activeRepo.name,
        branch: selectedBranch,
      };
    }
    return {};
  };

  const handleRunAudit = async () => {
    if (!activeRepo && !localProject) return;
    setActiveTab('audit');
    setAuditLoading(true);
    setAuditError(null);
    try {
      const resp = await authFetch('/api/ai/audit', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...buildAiTargetPayload(),
          focusPaths: selectedFilePath ? [selectedFilePath] : [],
        }),
      });
      const data = (await resp.json()) as {
        audit?: RepoAuditResult;
        meta?: AuditResponseMeta;
        error?: string;
      };
      if (!resp.ok || !data.audit) {
        throw new Error(data.error || 'Audit bajarilmadi');
      }
      setAuditResult(data.audit);
      setAuditMeta(data.meta ?? null);
    } catch (err) {
      setAuditError(err instanceof Error ? err.message : 'Audit jarayonida xatolik yuz berdi');
    } finally {
      setAuditLoading(false);
    }
  };

  const handleGenerateFeature = async (featurePrompt: string, targetEnvironment: string) => {
    if (!activeRepo && !localProject) return;
    setFeatureLoading(true);
    setFeatureError(null);
    try {
      const resp = await authFetch('/api/ai/feature', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...buildAiTargetPayload(),
          featurePrompt,
          targetEnvironment,
        }),
      });
      const data = (await resp.json()) as {
        plan?: FeatureExtensionPlan;
        error?: string;
      };
      if (!resp.ok || !data.plan) {
        throw new Error(data.error || 'Yangi funksiya rejasini yaratib bo‘lmadi');
      }
      setFeaturePlan(data.plan);
    } catch (err) {
      setFeatureError(err instanceof Error ? err.message : 'Xatolik yuz berdi');
    } finally {
      setFeatureLoading(false);
    }
  };

  const handleSendChat = async (question: string) => {
    if (!activeRepo && !localProject) return;
    const nextHistory: ChatTurn[] = [...chatMessages, { role: 'user', text: question }];
    setChatMessages(nextHistory);
    setChatLoading(true);
    setChatError(null);
    try {
      const resp = await authFetch('/api/ai/chat', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...buildAiTargetPayload(),
          question,
          history: chatMessages,
          focusPaths: selectedFilePath ? [selectedFilePath] : [],
        }),
      });
      const data = (await resp.json()) as { answer?: string; error?: string };
      if (!resp.ok || !data.answer) {
        throw new Error(data.error || 'Javob olib bo‘lmadi');
      }
      setChatMessages([...nextHistory, { role: 'model', text: data.answer }]);
    } catch (err) {
      setChatError(err instanceof Error ? err.message : 'Suhbatda xatolik yuz berdi');
    } finally {
      setChatLoading(false);
    }
  };

  const handleSelectTreeFile = (filePath: string) => {
    if (localProject) {
      selectLocalFile(localProject.files, filePath);
    } else if (activeRepo) {
      void loadFile(activeRepo.owner.login, activeRepo.name, selectedBranch, filePath);
    }
  };

  const handleInspectFileFromAudit = (filePath: string) => {
    setActiveTab('code');
    handleSelectTreeFile(filePath);
  };

  const handleStartFeatureFromSuggestion = (title: string, rationale: string) => {
    setPrefilledFeaturePrompt(`${title}: ${rationale}`);
    setActiveTab('features');
  };

  const handleOpenCodeStudioFromSite = (filePath?: string) => {
    setSurfaceMode('studio');
    if (filePath && localProject?.name === 'studio-AI') {
      handleInspectFileFromAudit(filePath);
    } else if (filePath) {
      pendingStudioFileRef.current = filePath;
      setActiveTab('code');
    } else {
      setActiveTab('portal');
    }
  };

  if (surfaceMode === 'website') {
    return <StudioAiWebsite onOpenCodeStudio={handleOpenCodeStudioFromSite} />;
  }

  return (
    <Suspense
      fallback={
        <div className="flex h-screen items-center justify-center bg-[#090a0d] text-sm text-zinc-400">
          Kod studiyasi yuklanmoqda...
        </div>
      }
    >
      <div className="flex h-screen flex-col overflow-hidden bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <input
        ref={folderInputRef}
        type="file"
        multiple
        webkitdirectory=""
        onChange={handleFolderSelected}
        className="hidden"
      />

      {/* 3-Zone Top Bar Contract */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-8 border-b border-slate-200 bg-white px-6 dark:border-slate-800 dark:bg-slate-950">
        <a
          href="/"
          className="text-base font-bold tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0"
        >
          KodNazorat
        </a>

        <nav className="hidden items-center gap-6 md:flex">
          {(
            [
              { id: 'portal', label: 'Studio AI' },
              { id: 'code', label: 'Kod Ko‘rish' },
              { id: 'audit', label: 'To‘liq Audit' },
              { id: 'features', label: 'Yangi Funksiya' },
              { id: 'chat', label: 'Kod Suhbatdoshi' },
            ] as const
          ).map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveTab(item.id)}
              className={`border-b-2 py-4 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                activeTab === item.id
                  ? 'border-blue-600 text-slate-900 dark:border-blue-400 dark:text-slate-100'
                  : 'border-transparent text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100'
              }`}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="flex items-center shrink-0">
          {activeProjectLabel ? (
            <button
              type="button"
              onClick={handleRunAudit}
              disabled={auditLoading}
              className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:opacity-60 whitespace-nowrap shrink-0"
            >
              {auditLoading ? 'Tekshirilmoqda...' : 'Loyihani Tekshirish'}
            </button>
          ) : (
            <button
              type="button"
              onClick={handleTriggerLocalFolder}
              className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-blue-700 whitespace-nowrap shrink-0"
            >
              Papka Yuklash
            </button>
          )}
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <RepoSidebar
          connected={connected}
          user={user}
          repos={repos}
          reposLoading={reposLoading}
          selectedRepoFullName={activeProjectLabel}
          onSelectRepo={openRepository}
          onOpenPublicRepo={openRepository}
          onOpenStudioWorkspace={openStudioWorkspace}
          onTriggerLocalFolder={handleTriggerLocalFolder}
          onConnectOAuth={handleConnectOAuth}
          onLogout={handleLogout}
          onOpenSetupGuide={() => setSetupModalOpen(true)}
          connectingOAuth={connectingOAuth}
          darkMode={darkMode}
          onToggleDarkMode={() => setDarkMode((d) => !d)}
        />

        <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {authError && (
            <div
              role="alert"
              className="border-b border-red-200 bg-red-50 px-6 py-2.5 text-xs text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300"
            >
              {authError}
            </div>
          )}

          {repoError && (
            <div
              role="alert"
              className="border-b border-red-200 bg-red-50 px-6 py-2.5 text-xs text-red-700 dark:border-red-900/50 dark:bg-red-950/30 dark:text-red-300"
            >
              {repoError}
            </div>
          )}

          {!activeProjectLabel ? (
            <div className="flex-1 overflow-y-auto p-6 md:p-10">
              <div className="mx-auto max-w-4xl space-y-8">
                <section className="rounded-xl border border-blue-200 bg-white p-6 dark:border-blue-900/60 dark:bg-slate-900">
                  <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
                    <div className="space-y-1.5">
                      <div className="flex items-center gap-2 text-xs font-semibold text-blue-600 dark:text-blue-400">
                        <CheckCircle2 className="h-4 w-4" />
                        Barcha yangilanishlar to‘g‘ridan-to‘g‘ri studio-AI kodlariga kiritilgan
                      </div>
                      <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100">
                        Loyiha fayllarini shu yerning o‘zida ko‘ring va tekshiring
                      </h2>
                      <p className="max-w-2xl text-xs leading-relaxed text-slate-600 dark:text-slate-300">
                        Barcha 8 ta ijodiy profil, FFmpeg xfade va EBU R128 loudnorm, Timeline V3 adapteri, UZ/RU/EN subtitrlar, render navbati va 10 bosqichli orkestrator to‘g‘ridan-to‘g‘ri loyiha kodlarida saqlangan.
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={openStudioWorkspace}
                      className="inline-flex shrink-0 items-center justify-center gap-2 rounded-lg bg-blue-600 px-5 py-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 whitespace-nowrap"
                    >
                      <Code2 className="h-4 w-4" />
                      studio-AI kodlarini ochish
                    </button>
                  </div>
                </section>

                <section className="rounded-xl border border-slate-200 bg-white p-8 dark:border-slate-800 dark:bg-slate-900">
                  <h1 className="max-w-2xl text-2xl font-bold tracking-tight text-slate-900 text-balance dark:text-slate-100 md:text-3xl">
                    Loyihangizni bir zumda tekshiring — sozlashlarsiz ham ishlaydi
                  </h1>
                  <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-600 dark:text-slate-300">
                    GitHub OAuth sozlashga qiynalsangiz, quyidagi ikki tezkor usuldan birini tanlang: ommaviy GitHub havolasini kiriting yoki kompyuteringizdagi loyiha papkasini to‘g‘ridan-to‘g‘ri yuklang.
                  </p>

                  <form onSubmit={handleHeroPublicSubmit} className="mt-6 max-w-xl space-y-2">
                    <label
                      htmlFor="hero-github-url"
                      className="block text-xs font-semibold text-slate-700 dark:text-slate-300"
                    >
                      1-usul: Ommaviy GitHub repozitoriy havolasi
                    </label>
                    <div className="flex flex-col gap-2 sm:flex-row">
                      <input
                        id="hero-github-url"
                        type="text"
                        value={heroUrlInput}
                        onChange={(e) => setHeroUrlInput(e.target.value)}
                        placeholder="https://github.com/foydalanuvchi/loyiha"
                        className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 font-mono text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:bg-white focus:outline-none dark:border-slate-800 dark:bg-slate-950 dark:text-slate-100"
                      />
                      <button
                        type="submit"
                        disabled={repoLoading}
                        className="shrink-0 rounded-lg bg-blue-600 px-5 py-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:opacity-60 whitespace-nowrap"
                      >
                        {repoLoading ? 'Yuklanmoqda...' : 'Loyihani Ochish'}
                      </button>
                    </div>
                    {heroUrlError && (
                      <p className="text-xs text-red-600 dark:text-red-400">{heroUrlError}</p>
                    )}
                  </form>

                  <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-slate-200 pt-5 dark:border-slate-800">
                    <button
                      type="button"
                      onClick={handleTriggerLocalFolder}
                      className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-4 py-2 text-xs font-semibold text-slate-800 transition-colors hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700 whitespace-nowrap"
                    >
                      <FolderUp className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                      2-usul: Kompyuterdan papka tanlash (Yopiq loyihalar uchun ham)
                    </button>

                    <button
                      type="button"
                      onClick={handleConnectOAuth}
                      disabled={connectingOAuth}
                      className="inline-flex items-center gap-2 rounded-lg border border-slate-200 px-4 py-2 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800 whitespace-nowrap"
                    >
                      <FolderGit2 className="h-4 w-4" />
                      {connectingOAuth ? 'Ulanmoqda...' : '3-usul: GitHub OAuth bilan ulash'}
                    </button>
                  </div>
                </section>

                <section className="grid gap-4 md:grid-cols-2">
                  <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      <ShieldAlert className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                      01. To‘liq Kod Auditi
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
                      Xavfsizlik zaifliklari, arxitektura muammolari, sekin qismlar va UX kamchiliklarini aniq fayl yo‘li hamda tuzatish kodi bilan chiqaradi.
                    </p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      <Code2 className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                      02. Fayl Daraxti va Kod Ko‘rish
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
                      Barcha shoxchalar (branch), papkalar va manba fayllarni qidirish, satr raqamlari bilan o‘qish hamda yuklab olish imkonini beradi.
                    </p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      <Layers className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                      03. Ko‘chirish va Yangi Funksiyalar
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
                      Loyihangiz stekiga mos ravishda yangi modullar yoki boshqa muhitga ko‘chirish bo‘yicha tayyor fayllar va reja yaratadi.
                    </p>
                  </div>

                  <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      <MessageSquare className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                      04. Kod Bo‘yicha Suhbatdosh
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-slate-600 dark:text-slate-400">
                      Loyihaning istalgan qismi, bog‘liqliklari yoki xatolari yuzasidan O‘zbek tilida jonli savol-javob olib boring.
                    </p>
                  </div>
                </section>
              </div>
            </div>
          ) : (
            <>
              {/* Repo Workspace Toolbar */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-3 dark:border-slate-800 dark:bg-slate-900">
                <div className="min-w-0">
                  {activeRepo ? (
                    <>
                      <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                        <span className="font-semibold text-slate-900 dark:text-slate-100">
                          {activeRepo.full_name}
                        </span>
                        <span aria-hidden="true">·</span>
                        <span>{activeRepo.private ? 'Yopiq' : 'Ommaviy'}</span>
                        <span aria-hidden="true">·</span>
                        <span>{activeRepo.language || 'Kod'}</span>
                        <span aria-hidden="true">·</span>
                        <span className="font-mono tabular-nums">
                          {formatBytes(activeRepo.size * 1024)}
                        </span>
                        <span aria-hidden="true">·</span>
                        <span className="tabular-nums">
                          Yangilangan: {formatUzDate(activeRepo.updated_at)}
                        </span>
                      </div>
                      {activeRepo.description && (
                        <p className="mt-0.5 truncate text-xs text-slate-500 dark:text-slate-400">
                          {activeRepo.description}
                        </p>
                      )}
                    </>
                  ) : localProject ? (
                    <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                      <span className="font-semibold text-slate-900 dark:text-slate-100">
                        {localProject.name}
                      </span>
                      <span aria-hidden="true">·</span>
                      <span>Mahalliy papka</span>
                      <span aria-hidden="true">·</span>
                      <span className="font-mono tabular-nums">
                        {localProject.files.length} ta fayl yuklandi
                      </span>
                    </div>
                  ) : null}
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSurfaceMode('website')}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800 whitespace-nowrap"
                  >
                    Saytga qaytish
                  </button>

                  {activeRepo && (
                    <div className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 dark:border-slate-700 dark:bg-slate-800">
                      <GitBranch className="h-3.5 w-3.5 text-slate-500" />
                      <select
                        value={selectedBranch}
                        onChange={(e) => handleBranchChange(e.target.value)}
                        disabled={repoLoading}
                        aria-label="Shoxchani tanlash"
                        className="bg-transparent font-mono text-xs text-slate-800 focus:outline-none dark:text-slate-200"
                      >
                        {branches.length === 0 ? (
                          <option value={selectedBranch}>{selectedBranch}</option>
                        ) : (
                          branches.map((b) => (
                            <option key={b.name} value={b.name}>
                              {b.name}
                            </option>
                          ))
                        )}
                      </select>
                    </div>
                  )}

                  {/* Mobile tab switcher */}
                  <div className="flex items-center gap-1 rounded-lg bg-slate-100 p-1 md:hidden dark:bg-slate-800">
                    {(
                      [
                        { id: 'portal', label: 'Portal' },
                        { id: 'code', label: 'Kod' },
                        { id: 'audit', label: 'Audit' },
                        { id: 'features', label: 'Funksiya' },
                        { id: 'chat', label: 'Suhbat' },
                      ] as const
                    ).map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => setActiveTab(t.id)}
                        className={`rounded-md px-2 py-1 text-[11px] font-medium whitespace-nowrap ${
                          activeTab === t.id
                            ? 'bg-white text-slate-900 dark:bg-slate-900 dark:text-slate-100'
                            : 'text-slate-600 dark:text-slate-400'
                        }`}
                      >
                        {t.label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Active View */}
              <div className="min-h-0 flex-1 overflow-y-auto">
                {activeTab === 'portal' && (
                  <StudioAiPortal
                    onInspectFile={(filePath) => {
                      if (localProject?.name === 'studio-AI') {
                        handleInspectFileFromAudit(filePath);
                      } else {
                        void openStudioWorkspace().then(() => setActiveTab('code'));
                      }
                    }}
                  />
                )}

                {activeTab === 'code' && (
                  <div className="grid h-full min-h-[420px] grid-cols-1 md:grid-cols-12">
                    <div className="h-72 md:col-span-4 md:h-full lg:col-span-3">
                      <FileTreeExplorer
                        items={treeItems}
                        selectedPath={selectedFilePath}
                        onSelectFile={handleSelectTreeFile}
                        loading={treeLoading}
                      />
                    </div>
                    <div className="min-h-0 md:col-span-8 md:h-full lg:col-span-9">
                      <CodeViewer
                        filePath={selectedFilePath}
                        content={fileContent}
                        size={fileSize}
                        isBinary={fileIsBinary}
                        loading={fileLoading}
                        error={fileError}
                      />
                    </div>
                  </div>
                )}

                {activeTab === 'audit' && (
                  <AuditPanel
                    repoFullName={activeProjectLabel}
                    audit={auditResult}
                    meta={auditMeta}
                    loading={auditLoading}
                    error={auditError}
                    onRunAudit={handleRunAudit}
                    onInspectFile={handleInspectFileFromAudit}
                    onStartFeatureFromSuggestion={handleStartFeatureFromSuggestion}
                  />
                )}

                {activeTab === 'features' && (
                  <FeatureStudioPanel
                    repoFullName={activeProjectLabel}
                    prefilledPrompt={prefilledFeaturePrompt}
                    plan={featurePlan}
                    loading={featureLoading}
                    error={featureError}
                    onGenerateFeature={handleGenerateFeature}
                  />
                )}

                {activeTab === 'chat' && (
                  <RepoChatPanel
                    repoFullName={activeProjectLabel}
                    messages={chatMessages}
                    loading={chatLoading}
                    error={chatError}
                    onSendMessage={handleSendChat}
                  />
                )}
              </div>
            </>
          )}
        </main>
      </div>

      <OAuthSetupModal open={setupModalOpen} onClose={() => setSetupModalOpen(false)} />
      </div>
    </Suspense>
  );
}
