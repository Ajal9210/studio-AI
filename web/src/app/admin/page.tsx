"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import "./admin.css";

type Owner = { id: string; email: string; display_name: string | null; role: string; email_verified: boolean };
type Overview = {
  generated_at: string;
  users: { total: number; active: number; verified: number; staff: number };
  devices: { total: number; online: number; ready: number; busy: number };
  tasks: { total: number; queued: number; running: number; failed: number; completed: number; cancelled: number };
  subscriptions: { total: number; active: number; pending: number; free: number };
};

const nav = [
  { id: "overview", label: "Dashboard", icon: "▦", group: "WORKSPACE" },
  { id: "users", label: "Users", icon: "♙", group: "WORKSPACE" },
  { id: "support", label: "Support Inbox", icon: "✉", group: "WORKSPACE" },
  { id: "devices", label: "Devices & Bridge", icon: "▣", group: "WORKSPACE" },
  { id: "tasks", label: "Tasks", icon: "⌁", group: "WORKSPACE" },
  { id: "licenses", label: "Licenses & Plans", icon: "◇", group: "PLATFORM" },
  { id: "ai-costs", label: "AI & Costs", icon: "✳", group: "PLATFORM" },
  { id: "health", label: "System Health", icon: "⌘", group: "SYSTEM" },
  { id: "audit", label: "Audit & Settings", icon: "≡", group: "SYSTEM" },
] as const;se client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import "./admin.css";

type Owner = { id: string; email: string; display_name: string | null; role: string; email_verified: boolean };
type Overview = {
  generated_at: string;
  users: { total: number; active: number; verified: number; staff: number };
  devices: { total: number; online: number; ready: number; busy: number };
  tasks: { total: number; queued: number; running: number; failed: number; completed: number; cancelled: number };
  subscriptions: { total: number; active: number; pending: number; free: number };
};

const nav = [
  { id: "overview", label: "Dashboard", icon: "▦", group: "CONTROL" },
  { id: "users", label: "Users", icon: "♙", group: "CONTROL" },
  { id: "devices", label: "Devices", icon: "▣", group: "CONTROL" },
  { id: "tasks", label: "Tasks", icon: "⌁", group: "CONTROL" },
  { id: "licenses", label: "Licenses & Plans", icon: "◇", group: "CONTROL" },
  { id: "providers", label: "AI Providers", icon: "✳", group: "AI MANAGEMENT" },
  { id: "usage", label: "Usage & Costs", icon: "◷", group: "AI MANAGEMENT" },
  { id: "protection", label: "Cost Protection", icon: "⬡", group: "AI MANAGEMENT" },
  { id: "health", label: "System Health", icon: "⌘", group: "SYSTEM" },
  { id: "audit", label: "Audit Logs", icon: "≡", group: "SYSTEM" },
  { id: "settings", label: "Settings", icon: "⚙", group: "SYSTEM" },
] as const;

async function api<T>(path: string): Promise<T> {
  const response = await fetch("/api/v1" + path, { credentials: "include", cache: "no-store" });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : "So‘rov bajarilmadi."), { status: response.status });
  return data as T;
}

export default function AdminPage() {
  const [owner, setOwner] = useState<Owner | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [active, setActive] = useState<string>("overview");
  const [state, setState] = useState<"checking" | "ready" | "unauthorized" | "error">("checking");
  const [error, setError] = useState("");
  const [theme, setTheme] = useState<"dark" | "light">("dark");

  const load = useCallback(async () => {
    setState("checking"); setError("");
    try {
      const me = await api<Owner>("/auth/me");
      if (me.role !== "admin" || !me.email_verified) { setState("unauthorized"); return; }
      setOwner(me);
      const data = await api<Overview>("/admin/overview");
      setOverview(data);
      setState("ready");
    } catch (err) {
      const status = (err as {status?: number}).status;
      if (status === 401 || status === 403) setState("unauthorized");
      else { setError(err instanceof Error ? err.message : "Server bilan aloqa yo‘q."); setState("error"); }
    }
  }, []);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const saved = window.localStorage.getItem("studio-admin-theme");
    if (saved === "light" || saved === "dark") setTheme(saved);
  }, []);
  useEffect(() => { window.localStorage.setItem("studio-admin-theme", theme); }, [theme]);

  async function logout() {
    try {
      await fetch("/api/v1/auth/logout", { method: "POST", credentials: "include" });
    } finally {
      window.location.assign("/account");
    }
  }

  const activeLabel = nav.find(item => item.id === active)?.label ?? "Dashboard";
  const groups = ["WORKSPACE", "PLATFORM", "SYSTEM"];

  if (state === "checking") return <main className="admin-gate"><div className="admin-loader"/><p>Owner sessiyasi tekshirilmoqda...</p></main>;
  if (state === "unauthorized") return <main className="admin-gate"><div className="gate-mark">S</div><span className="admin-eyebrow">STUDIO AI · PRIVATE AREA</span><h1>Kirishga ruxsat yo‘q</h1><p>Bu boshqaruv markazi faqat tasdiqlangan Owner hisobiga ochiq.</p><div className="gate-actions"><Link href="/account">Owner hisobiga kirish</Link><Link href="/studio">Studio AI bosh sahifasi</Link></div></main>;
  if (state === "error") return <main className="admin-gate"><div className="gate-mark">!</div><span className="admin-eyebrow">CONNECTION ERROR</span><h1>Admin ma’lumotlari yuklanmadi</h1><p>{error}</p><button className="admin-primary" onClick={()=>void load()}>Qayta urinish</button></main>;

  return <main className={"admin-shell "+(theme === "light" ? "theme-light" : "theme-dark")}>
    <aside className="admin-sidebar">
      <Link href="/studio" className="admin-brand"><span className="admin-brand-mark">S</span><span>STUDIO <b>AI</b><small>OWNER CONTROL CENTER</small></span></Link>
      <div className="admin-owner-chip"><span className="owner-avatar">{(owner?.display_name || owner?.email || "O").slice(0,1).toUpperCase()}</span><span><b>{owner?.display_name || "Project Owner"}</b><small>SUPER ADMIN</small></span><i>●</i></div>
      {groups.map(group=><section className="admin-nav-group" key={group}><div className="admin-nav-caption">{group}</div>{nav.filter(item=>item.group===group).map(item=><button key={item.id} className={"admin-nav-item "+(active===item.id?"active":"")} onClick={()=>setActive(item.id)}><span>{item.icon}</span>{item.label}{item.id!=="overview"&&<small>SOON</small>}</button>)}</section>)}
      <div className="admin-sidebar-bottom"><div className="admin-security-note"><span>⬡</span><div><b>Owner protected</b><small>Server-side access control</small></div></div><button className="admin-logout" onClick={logout}>↗ &nbsp; Sign out</button><Link className="admin-back" href="/studio">← Back to Studio AI</Link></div>
    </aside>
    <section className="admin-main">
      <header className="admin-topbar"><div className="admin-breadcrumb">Studio AI <span>/</span> Admin <span>/</span> <b>{activeLabel}</b></div><div className="admin-top-actions"><span className="admin-live"><i/> API CONNECTED</span><span className="admin-date">{new Date(overview?.generated_at || Date.now()).toLocaleString("uz-UZ")}</span><button className="admin-theme-toggle" onClick={()=>setTheme(theme === "dark" ? "light" : "dark")} aria-label={theme === "dark" ? "Yorug‘ rejimga o‘tish" : "Qorong‘u rejimga o‘tish"} title={theme === "dark" ? "Yorug‘ rejim" : "Qorong‘u rejim"}>{theme === "dark" ? "☼" : "☾"}</button><button onClick={()=>void load()} aria-label="Refresh dashboard">↻</button></div></header>
      <div className="admin-content">
        <div className="admin-heading"><div><span className="admin-eyebrow">OWNER CONTROL CENTER / OVERVIEW</span><h1>{activeLabel}</h1><p>Studio AI platformasining boshqaruv va nazorat markazi.</p></div><span className="admin-readonly">LIVE OVERVIEW</span></div>
        {active === "overview" && overview ? <>
          <div className="admin-stat-grid">
            <article className="admin-stat"><span>USERS</span><b>{overview.users.total.toLocaleString()}</b><small>{overview.users.active} active · {overview.users.verified} verified</small><i>♙</i></article>
            <article className="admin-stat"><span>CONNECTED DEVICES</span><b>{overview.devices.online.toLocaleString()} <em>/ {overview.devices.total}</em></b><small>{overview.devices.ready} ready · {overview.devices.busy} busy</small><i>▣</i></article>
            <article className="admin-stat"><span>ACTIVE TASKS</span><b>{(overview.tasks.queued + overview.tasks.running).toLocaleString()}</b><small>{overview.tasks.queued} queued · {overview.tasks.running} running</small><i>⌁</i></article>
            <article className="admin-stat"><span>SUBSCRIPTIONS</span><b>{overview.subscriptions.total.toLocaleString()}</b><small>{overview.subscriptions.active} active · {overview.subscriptions.pending} pending</small><i>◇</i></article>
          </div>
          <div className="admin-dashboard-grid">
            <section className="admin-panel"><div className="admin-panel-head"><div><span className="admin-eyebrow">TASK MONITOR</span><h2>Task overview</h2></div><span className="admin-panel-tag">LIVE API DATA</span></div><div className="task-bars">{[["Queued",overview.tasks.queued],["Running",overview.tasks.running],["Completed",overview.tasks.completed],["Failed",overview.tasks.failed],["Cancelled",overview.tasks.cancelled]].map(([label,value])=><div className="task-bar-row" key={label}><span>{label}</span><div><i style={{width:Math.min(100,Number(value)/Math.max(1,overview.tasks.total)*100)+"%"}}/></div><b>{value}</b></div>)}</div></section>
            <section className="admin-panel"><div className="admin-panel-head"><div><span className="admin-eyebrow">PLATFORM STATUS</span><h2>System snapshot</h2></div><span className="admin-panel-tag">API VERIFIED</span></div><div className="system-row"><span>Cloud API</span><b className="status-good">● Connected</b></div><div className="system-row"><span>Owner session</span><b className="status-good">● Verified</b></div><div className="system-row"><span>Desktop worker</span><b className="status-unknown">● Not verified</b></div><div className="system-row"><span>AI providers</span><b className="status-unknown">● Not configured</b></div><div className="system-row"><span>Payment provider</span><b className="status-unknown">● Not connected</b></div></section>
          </div>
          <div className="admin-bottom-note"><span>ⓘ</span><p>Ko‘rsatkichlar Cloud API’dan olingan. Worker, AI provider va to‘lov holatlari alohida tekshirilmaguncha faol deb ko‘rsatilmaydi. Ushbu prototip ma’lumotlarni faqat o‘qiydi.</p></div>
        </> : <section className="admin-panel admin-coming"><span className="admin-eyebrow">PLANNED MODULE</span><h2>{activeLabel}</h2><p>Bu bo‘lim keyingi bosqichda tegishli Cloud API bilan ulanadi. Foydalanuvchilarga yordam berish, platforma vazifalari va xizmat doirasidagi boshqaruv shu yerda amalga oshiriladi. Hozircha bu ekran maket, amallar faol emas.</p><button className="admin-secondary" onClick={()=>setActive("overview")}>Dashboardga qaytish</button></section>}
        <footer className="admin-footer"><span>STUDIO AI · OWNER CONTROL CENTER</span><span>{theme.toUpperCase()} MODE · ORIGINAL MEDIA STAYS LOCAL</span></footer>
      </div>
    </section>
  </main>;
}
