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
type AuditEvent = { id: string; action: string; target_type: string | null; created_at: string; actor_user_id: string };
type AuditResponse = { total: number; events: AuditEvent[] };
type Conversation = { id: string; user_id: string; customer_email: string | null; customer_name: string | null; subject: string; status: "open" | "in_progress" | "resolved"; last_message: string; last_message_at: string };
type SupportMessage = { id: string; sender_user_id: string; sender_role: string; body: string; created_at: string };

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
] as const;

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch("/api/v1" + path, { ...init, credentials: "include", cache: "no-store", headers: { "Content-Type": "application/json", ...init.headers } });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(typeof data.detail === "string" ? data.detail : "So‘rov bajarilmadi."), { status: response.status });
  return data as T;
}

function dateLabel(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Vaqt noma’lum" : date.toLocaleString("uz-UZ", { dateStyle: "medium", timeStyle: "short" });
}

export default function AdminPage() {
  const [owner, setOwner] = useState<Owner | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [selectedConversation, setSelectedConversation] = useState<string>("");
  const [messages, setMessages] = useState<SupportMessage[]>([]);
  const [reply, setReply] = useState("");
  const [supportError, setSupportError] = useState("");
  const [supportBusy, setSupportBusy] = useState(false);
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
      try {
        const audit = await api<AuditResponse>("/admin/audit?limit=5");
        setEvents(audit.events);
      } catch {
        setEvents([]);
      }
      setState("ready");
    } catch (err) {
      const status = (err as { status?: number }).status;
      if (status === 401 || status === 403) setState("unauthorized");
      else { setError(err instanceof Error ? err.message : "Server bilan aloqa yo‘q."); setState("error"); }
    }
  }, []);

  useEffect(() => { void load(); }, [load]);
  const loadConversations = useCallback(async () => {
    try {
      const data = await api<{conversations: Conversation[]}>("/support/conversations");
      setConversations(data.conversations);
      if (!selectedConversation && data.conversations.length) setSelectedConversation(data.conversations[0].id);
    } catch (err) { setSupportError(err instanceof Error ? err.message : "Murojaatlar yuklanmadi."); }
  }, [selectedConversation]);

  useEffect(() => { if (state === "ready" && active === "support") void loadConversations(); }, [state, active, loadConversations]);
  useEffect(() => {
    if (!selectedConversation || active !== "support") return;
    let alive = true;
    api<{messages: SupportMessage[]}>("/support/conversations/" + selectedConversation + "/messages")
      .then(data => { if (alive) setMessages(data.messages); })
      .catch(err => { if (alive) setSupportError(err instanceof Error ? err.message : "Xabarlar yuklanmadi."); });
    return () => { alive = false; };
  }, [selectedConversation, active]);

  async function sendReply(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!reply.trim() || !selectedConversation) return;
    setSupportBusy(true); setSupportError("");
    try {
      await api("/support/conversations/" + selectedConversation + "/messages", { method: "POST", body: JSON.stringify({ body: reply.trim() }) });
      setReply("");
      const data = await api<{messages: SupportMessage[]}>("/support/conversations/" + selectedConversation + "/messages");
      setMessages(data.messages);
      await loadConversations();
    } catch (err) { setSupportError(err instanceof Error ? err.message : "Xabar yuborilmadi."); }
    finally { setSupportBusy(false); }
  }

  async function changeSupportStatus(status: "open" | "in_progress" | "resolved") {
    if (!selectedConversation) return;
    setSupportBusy(true); setSupportError("");
    try {
      await api("/support/conversations/" + selectedConversation + "/status", { method: "PATCH", body: JSON.stringify({ status }) });
      await loadConversations();
    } catch (err) { setSupportError(err instanceof Error ? err.message : "Holat yangilanmadi."); }
    finally { setSupportBusy(false); }
  }

  useEffect(() => {
    const saved = window.localStorage.getItem("studio-admin-theme");
    if (saved === "light" || saved === "dark") setTheme(saved);
  }, []);
  useEffect(() => { window.localStorage.setItem("studio-admin-theme", theme); }, [theme]);

  async function logout() {
    try { await fetch("/api/v1/auth/logout", { method: "POST", credentials: "include" }); }
    finally { window.location.assign("/account"); }
  }

  const activeLabel = nav.find(item => item.id === active)?.label ?? "Dashboard";
  const groups = ["WORKSPACE", "PLATFORM", "SYSTEM"];

  if (state === "checking") return <main className="admin-gate"><div className="admin-loader" /><p>Owner sessiyasi tekshirilmoqda...</p></main>;
  if (state === "unauthorized") return <main className="admin-gate"><div className="gate-mark">S</div><span className="admin-eyebrow">STUDIO AI · PRIVATE AREA</span><h1>Kirishga ruxsat yo‘q</h1><p>Bu boshqaruv markazi faqat tasdiqlangan Owner hisobiga ochiq.</p><div className="gate-actions"><Link href="/account">Owner hisobiga kirish</Link><Link href="/studio">Studio AI bosh sahifasi</Link></div></main>;
  if (state === "error") return <main className="admin-gate"><div className="gate-mark">!</div><span className="admin-eyebrow">CONNECTION ERROR</span><h1>Admin ma’lumotlari yuklanmadi</h1><p>{error}</p><button className="admin-primary" onClick={() => void load()}>Qayta urinish</button></main>;

  return <main className={"admin-shell " + (theme === "light" ? "theme-light" : "theme-dark")}>
    <aside className="admin-sidebar">
      <Link href="/studio" className="admin-brand"><span className="admin-brand-mark">S</span><span>STUDIO <b>AI</b><small>OWNER CONTROL CENTER</small></span></Link>
      <div className="admin-owner-chip"><span className="owner-avatar">{(owner?.display_name || owner?.email || "O").slice(0, 1).toUpperCase()}</span><span><b>{owner?.display_name || "Project Owner"}</b><small>SUPER ADMIN</small></span><i>●</i></div>
      {groups.map(group => <section className="admin-nav-group" key={group}><div className="admin-nav-caption">{group}</div>{nav.filter(item => item.group === group).map(item => <button key={item.id} className={"admin-nav-item " + (active === item.id ? "active" : "")} onClick={() => setActive(item.id)}><span>{item.icon}</span>{item.label}{item.id !== "overview" && item.id !== "support" && <small>SOON</small>}</button>)}</section>)}
      <div className="admin-sidebar-bottom"><div className="admin-security-note"><span>⬡</span><div><b>Owner protected</b><small>Server-side access control</small></div></div><button className="admin-logout" onClick={logout}>↗ &nbsp; Sign out</button><Link className="admin-back" href="/studio">← Back to Studio AI</Link></div>
    </aside>
    <section className="admin-main">
      <header className="admin-topbar"><div className="admin-breadcrumb">Studio AI <span>/</span> Admin <span>/</span> <b>{activeLabel}</b></div><div className="admin-top-actions"><span className="admin-live"><i /> API CONNECTED</span><span className="admin-date">{dateLabel(overview?.generated_at ?? "")}</span><button className="admin-theme-toggle" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label={theme === "dark" ? "Yorug‘ rejimga o‘tish" : "Qorong‘u rejimga o‘tish"} title={theme === "dark" ? "Yorug‘ rejim" : "Qorong‘u rejim"}>{theme === "dark" ? "☼" : "☾"}</button><button onClick={() => void load()} aria-label="Refresh dashboard">↻</button></div></header>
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
            <section className="admin-panel"><div className="admin-panel-head"><div><span className="admin-eyebrow">TASK MONITOR</span><h2>Task overview</h2></div><span className="admin-panel-tag">LIVE API DATA</span></div><div className="task-bars">{[["Queued", overview.tasks.queued], ["Running", overview.tasks.running], ["Completed", overview.tasks.completed], ["Failed", overview.tasks.failed], ["Cancelled", overview.tasks.cancelled]].map(([label, value]) => <div className="task-bar-row" key={label}><span>{label}</span><div><i style={{ width: Math.min(100, Number(value) / Math.max(1, overview.tasks.total) * 100) + "%" }} /></div><b>{value}</b></div>)}</div></section>
            <section className="admin-panel"><div className="admin-panel-head"><div><span className="admin-eyebrow">PLATFORM STATUS</span><h2>System snapshot</h2></div><span className="admin-panel-tag">API VERIFIED</span></div><div className="system-row"><span>Cloud API</span><b className="status-good">● Connected</b></div><div className="system-row"><span>Owner session</span><b className="status-good">● Verified</b></div><div className="system-row"><span>Desktop worker</span><b className="status-unknown">● Not verified</b></div><div className="system-row"><span>AI providers</span><b className="status-unknown">● Not configured</b></div><div className="system-row"><span>Payment provider</span><b className="status-unknown">● Not connected</b></div></section>
          </div>
          <section className="admin-panel admin-activity"><div className="admin-panel-head"><div><span className="admin-eyebrow">RECENT ACTIVITY</span><h2>So‘nggi muhim hodisalar</h2></div><span className="admin-panel-tag">AUDIT LOG</span></div>{events.length ? <div className="admin-events">{events.map(event => <div className="admin-event" key={event.id}><span className="event-dot" /><div><b>{event.action.replaceAll(".", " · ")}</b><small>{event.target_type || "Platform event"} · {event.actor_user_id === owner?.id ? "Owner" : "System user"}</small></div><time>{dateLabel(event.created_at)}</time></div>)}</div> : <div className="admin-empty-events">Hozircha ko‘rsatiladigan audit hodisalari yo‘q.</div>}</section>
          <div className="admin-bottom-note"><span>ⓘ</span><p>Ko‘rsatkichlar Cloud API’dan olingan. Worker, AI provider va to‘lov holatlari alohida tekshirilmaguncha faol deb ko‘rsatilmaydi. Admin prototipi hozircha faqat o‘qish rejimida.</p></div>
        </> : <section className="admin-panel admin-coming"><span className="admin-eyebrow">PLANNED MODULE</span><h2>{activeLabel}</h2><p>Bu bo‘lim keyingi bosqichda tegishli Cloud API bilan ulanadi. Foydalanuvchilarga yordam berish, platforma vazifalari va xizmat doirasidagi boshqaruv shu yerda amalga oshiriladi. Hozircha bu ekran maket, amallar faol emas.</p><button className="admin-secondary" onClick={() => setActive("overview")}>Dashboardga qaytish</button></section>}
        <footer className="admin-footer"><span>STUDIO AI · OWNER CONTROL CENTER</span><span>{theme.toUpperCase()} MODE · ORIGINAL MEDIA STAYS LOCAL</span></footer>
      </div>
    </section>
  </main>;
}
