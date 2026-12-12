export interface GitHubUser {
  login: string;
  name: string | null;
  avatar_url: string;
  html_url: string;
  public_repos: number;
  total_private_repos?: number;
}

export interface GitHubRepo {
  id: number;
  name: string;
  full_name: string;
  owner: {
    login: string;
    avatar_url: string;
  };
  private: boolean;
  description: string | null;
  language: string | null;
  default_branch: string;
  stargazers_count: number;
  forks_count: number;
  open_issues_count: number;
  size: number;
  updated_at: string;
  html_url: string;
}

export interface GitHubBranch {
  name: string;
  protected: boolean;
}

export interface GitHubTreeItem {
  path: string;
  mode: string;
  type: 'blob' | 'tree';
  sha: string;
  size?: number;
}

export interface AuditFinding {
  id: string;
  title: string;
  category: 'Xavfsizlik' | 'Arxitektura va Kod Sifati' | 'Ishlash Tezligi' | 'UX va Barqarorlik';
  severity: 'Kritik' | 'O‘rta' | 'Past';
  filePath: string;
  lineHint: string;
  description: string;
  impact: string;
  fixSteps: string[];
  suggestedCode: string;
}

export interface RepoAuditResult {
  projectSummary: {
    title: string;
    overview: string;
    techStack: string[];
    architecturePattern: string;
    strengths: string[];
  };
  findings: AuditFinding[];
  migrationReadiness: {
    summary: string;
    blockers: string[];
    recommendedSteps: string[];
  };
  suggestedFeatures: Array<{
    title: string;
    rationale: string;
    complexity: 'Oson' | 'O‘rtacha' | 'Murakkab';
  }>;
}

export interface AuditResponseMeta {
  analyzedFilesCount: number;
  totalFilesCount: number;
  analyzedFilePaths: string[];
}

export interface FeatureExtensionPlan {
  featureTitle: string;
  summary: string;
  migrationNotes: string[];
  stepByStepPlan: string[];
  filesToCreateOrUpdate: Array<{
    path: string;
    action: 'Yaratish' | 'Yangilash';
    explanation: string;
    code: string;
  }>;
  verificationChecklist: string[];
}

export interface ChatTurn {
  role: 'user' | 'model';
  text: string;
}

export type StudioTab = 'portal' | 'code' | 'audit' | 'features' | 'chat';

export interface StudioAiProfile {
  id: string;
  name: string;
  projectType: string;
  description: string;
  aspectRatio: string;
  resolution: string;
  fps: string;
  shotMin: number;
  shotMax: number;
  cutOn: string;
  transition: string;
  musicSync: boolean;
  colorLook: string;
  analysisModules: string[];
  timelineTracks: string[];
}

export interface StudioAiCapability {
  id: string;
  label: string;
  category: 'profile' | 'engine';
}

export interface StudioAiRoute {
  method: string;
  path: string;
}

export interface StudioAiWebPage {
  route: string;
  filePath: string;
}

export interface StudioAiOverview {
  version: string;
  owner: string;
  defaultProfile: string;
  counts: {
    totalFiles: number;
    pythonFiles: number;
    testFiles: number;
    webPages: number;
    apiRoutes: number;
    dbTables: number;
    profiles: number;
  };
  billing: {
    trialDays: number;
    yearlyPriceUsd: number;
    monthlyPriceUsd?: number;
    addonPackPriceUsd: number;
    monthlyAddonPackPriceUsd?: number;
    usdToUzsRate?: number;
    baseSlots: number;
    addonIncrement: number;
    maxSlots: number;
    creditsCarryover: boolean;
    onlinePaymentsEnabled?: boolean;
    providers: Array<{
      id: 'click' | 'payme' | 'stripe';
      name: string;
      region: string;
      webhookPath: string;
      signatureMode: string;
      configured?: boolean;
      checkoutReady?: boolean;
    }>;
  };
  cep: {
    bundleId: string;
    version: string;
    menuTitle: string;
    premiereRange: string;
    manifestPath: string;
  };
  telegram?: {
    configured: boolean;
    botUsername: string | null;
    botName: string | null;
    botUrl: string | null;
  };
  profiles: StudioAiProfile[];
  capabilities: StudioAiCapability[];
  apiRoutes: StudioAiRoute[];
  dbTables: string[];
  webPages: StudioAiWebPage[];
}

export interface StudioAiVerifyCheck {
  name: string;
  ok: boolean;
  detail: string;
}

export interface StudioAiVerifyResult {
  ok: boolean;
  durationMs: number;
  checks: StudioAiVerifyCheck[];
}

