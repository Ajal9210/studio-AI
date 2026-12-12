"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useLanguage } from "../language-provider";
import "./devices.css";

const API = "/api/v1";
type Device = { device_id: string; app_version: string; platform: string; capabilities: string[]; state: string; last_seen_at: string };
type Task = { id: string; task_type: string; profile: string; prompt: string; status: string; created_at: string; result?: Record<string, unknown> | null };
type User = { email: string; display_name: string | null };

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(API + path, {
    ...init,
    credentials: "include",
    headers: { "Content-Type": "application/json", ...init.headers },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "So'rov bajarilmadi.");
  return data as T;
}

export default function DevicesPage() {
  const {language}=useLanguage(); const tr=(uz:string,ru:string,en:string)=>language==="uz"?uz:language==="ru"?ru:en;
  const [user, setUser] = useState<User | null>(null);
  const [devices, setDevices] = useState<Device[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskType, setTaskType] = useState("creative_plan");
  const [profile, setProfile] = useState("commercial");
  const [prompt, setPrompt] = useState("");
  const [deviceId, setDeviceId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const refresh = useCallback(async () => {
    const [account, deviceResult, taskResult] = await Promise.all([
      api<User>("/auth/me"),
      api<{ devices: Device[] }>("/devices"),
      api<{ tasks: Task[] }>("/tasks?limit=30"),
    ]);
    setUser(account);
    setDevices(deviceResult.devices);
    setTasks(taskResult.tasks);
    if (!deviceId && deviceResult.devices.length) setDeviceId(deviceResult.devices[0].device_id);
  }, [deviceId]);

  useEffect(() => {
    let active = true;
    async function loadInitialData() {
      try {
        const [account, deviceResult, taskResult] = await Promise.all([
          api<User>("/auth/me"),
          api<{ devices: Device[] }>("/devices"),
          api<{ tasks: Task[] }>("/tasks?limit=30"),
        ]);
        if (!active) return;
        setUser(account);
        setDevices(deviceResult.devices);
        setTasks(taskResult.tasks);
        if (deviceResult.devices.length) setDeviceId(deviceResult.devices[0].device_id);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Hisobga kirish talab qilinadi.");
      }
    }
    void loadInitialData();
    return () => { active = false; };
  }, []);

  async function createTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await api<Task>("/tasks", {
        method: "POST",
        body: JSON.stringify({
          task_type: taskType,
          profile,
          prompt,
          device_id: deviceId || null,
          options: { source_media_policy: "local_only", approval_required: true },
        }),
      });
      setPrompt("");
      setMessage("Vazifa cloud navbatiga qo'shildi. Desktop ulanishi va bajarilishi alohida tekshiriladi.");
      setTasks((current) => [result, ...current]);
      await refresh();
    } catch (err) { setError(err instanceof Error ? err.message : "Vazifa yaratilmadi."); }
    finally { setBusy(false); }
  }

  async function cancelTask(id: string) {
    setBusy(true); setError("");
    try {
      await api("/tasks/" + id + "/cancel", { method: "POST" });
      await refresh();
      setMessage("Bekor qilish so'rovi yuborildi.");
    } catch (err) { setError(err instanceof Error ? err.message : "Bekor qilib bo'lmadi."); }
    finally { setBusy(false); }
  }

  return <main className="devices-page">
    <header className="devices-nav">
      <Link href="/studio" className="devices-brand"><span>S</span><b>STUDIO <i>AI</i></b></Link>
      <nav><Link href="/">{tr("Bosh sahifa","Главная","Home")}</Link><Link href="/studio">Studio</Link><Link href="/account">{tr("Hisob","Аккаунт","Account")}</Link></nav>
    </header>
    <section className="devices-shell">
      <div className="devices-heading"><div className="devices-kicker">CLOUD CONNECTIVITY / CONTROL CENTER</div><h1>{tr("Qurilmalar va","Устройства и","Devices &")} <em>{tr("AI vazifalar.","AI-задачи.","AI tasks.")}</em></h1><p>{user ? (user.display_name || user.email) + " hisobining cloud boshqaruvi" : "Hisob ma'lumotlari tekshirilmoqda..."}</p></div>
      {error && <div className="devices-alert error">{error}</div>}
      {message && <div className="devices-alert">{message}</div>}
      <section className="devices-panel">
        <div className="devices-panel-head"><div><small>01 / CONNECTED WORKSTATIONS</small><h2>{tr("Ulangan kompyuterlar","Подключённые компьютеры","Connected computers")}</h2><p>{tr("Desktop dastur o‘zini ro‘yxatdan o‘tkazgandan keyin shu yerda ko‘rinadi.","Компьютер появится здесь после регистрации в Desktop-приложении.","A computer appears here after registering in the Desktop app.")}</p></div><span className="devices-count">{devices.length} DEVICE</span></div>
        {devices.length ? <div className="device-list">{devices.map((device) => <article className="device-row" key={device.device_id}><div className="device-orb">⌘</div><div className="device-copy"><b>{device.device_id}</b><span>{device.platform} · v{device.app_version} · {device.capabilities.join(", ") || "capabilities not reported"}</span></div><span className={"device-state " + device.state}>{device.state}</span></article>)}</div> : <div className="devices-empty"><b>{tr("Hozircha qurilma ulanmagan","Пока нет подключённых устройств","No devices connected yet")}</b><span>{tr("Desktop login va qurilma ro‘yxatga olish moduli ulangach, kompyuterlar avtomatik chiqadi.","Компьютеры появятся автоматически после подключения входа и регистрации устройств.","Computers will appear automatically once desktop sign-in and device registration are connected.")}</span></div>}
      </section>
      <section className="devices-panel task-create-panel">
        <div className="devices-panel-head"><div><small>02 / CLOUD TASK DISPATCH</small><h2>{tr("Yangi AI vazifa","Новая AI-задача","New AI task")}</h2><p>{tr("Bu yerda topshiriq va sozlamalar yuboriladi. Asl media lokal kompyuterda qoladi.","Здесь отправляются задание и настройки. Оригинальные медиа остаются на компьютере.","Send task instructions and settings here. Original media stays on your computer.")}</p></div><span className="privacy-chip">MEDIA STAYS LOCAL</span></div>
        <form className="task-form" onSubmit={createTask}>
          <label>{tr("Vazifa turi","Тип задачи","Task type")}<select value={taskType} onChange={(e) => setTaskType(e.target.value)}><option value="creative_plan">Creative plan</option><option value="media_analysis">Media analysis</option><option value="storyboard">Storyboard</option><option value="script">Script</option><option value="audio_analysis">Audio analysis</option></select></label>
          <label>{tr("Ijodiy profil","Творческий профиль","Creative profile")}<select value={profile} onChange={(e) => setProfile(e.target.value)}><option value="wedding">Wedding & Family</option><option value="commercial">Commercial</option><option value="product">Product</option><option value="social_media">Social Media</option><option value="automotive">Automotive</option><option value="motion_design">Motion Design</option><option value="events">Events</option><option value="custom">Custom Studio</option></select></label>
          <label className="task-device-label">{tr("Bajaruvchi kompyuter","Компьютер-исполнитель","Execution computer")}<select value={deviceId} onChange={(e) => setDeviceId(e.target.value)}><option value="">{tr("Hozircha biriktirilmagan","Пока не назначен","Not assigned yet")}</option>{devices.map((d) => <option key={d.device_id} value={d.device_id}>{d.device_id}</option>)}</select></label>
          <label className="task-prompt-label">{tr("Topshiriq tavsifi","Описание задачи","Task description")}<textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} maxLength={4000} rows={4} placeholder="Masalan: mahsulot videosi uchun 30 soniyalik kreativ konsepsiya va kadrlar ketma-ketligini tayyorla..." /></label>
          <div className="task-submit-row"><span>{tr("Fayl, papka yoki lokal yo‘l yuborilmaydi.","Файлы, папки и локальные пути не отправляются.","No files, folders or local paths are sent.")}</span><button disabled={busy || !prompt.trim()}>{busy ? tr("Yuborilmoqda...","Отправка...","Sending...") : tr("Cloud navbatiga yuborish","Отправить в облачную очередь","Send to cloud queue")} <b>↗</b></button></div>
        </form>
      </section>
      <section className="devices-panel">
        <div className="devices-panel-head"><div><small>03 / TASK HISTORY</small><h2>{tr("Vazifalar navbati","Очередь задач","Task queue")}</h2><p>{tr("Cloud’da saqlanadigan topshiriq holatlari.","Статусы задач, сохранённых в облаке.","Status of tasks stored in the cloud.")}</p></div><button className="refresh-button" onClick={() => refresh().catch((err) => setError(err.message))}>{tr("Yangilash","Обновить","Refresh")} ↻</button></div>
        {tasks.length ? <div className="task-list">{tasks.map((task) => <article className="task-row" key={task.id}><div className="task-status-dot"/><div className="task-row-copy"><b>{task.prompt || task.task_type}</b><span>{task.profile} · {task.task_type} · {new Date(task.created_at).toLocaleString()}</span>{typeof task.result?.summary === "string" && <span className="task-result-summary">{task.result.summary}</span>}{typeof task.result?.error === "string" && <span className="task-result-summary">{task.result.error}</span>}</div><span className={"task-status " + task.status}>{task.status}</span>{["queued", "running"].includes(task.status) && <button className="cancel-task" disabled={busy} onClick={() => cancelTask(task.id)}>{tr("Bekor qilish","Отменить","Cancel")}</button>}</article>)}</div> : <div className="devices-empty"><b>{tr("Vazifalar hozircha yo‘q","Пока нет задач","No tasks yet")}</b><span>{tr("Birinchi cloud topshirig‘ingizni yuqoridan yuboring.","Отправьте первую облачную задачу выше.","Send your first cloud task above.")}</span></div>}
      </section>
      <div className="devices-security">HIMOYA: Cloud faqat topshiriq matni, profil, qurilma identifikatori va holat metama&apos;lumotlarini oladi. Asl media, loyiha fayllari va lokal manzillar yuborilmaydi. Premiere importi inson tasdig&apos;isiz bajarilmaydi.</div>
    </section>
    <footer className="devices-footer"><span>STUDIO AI · KARIMOV PRODUCTION</span><span>LOCAL-FIRST CREATIVE WORKFLOW</span></footer>
  </main>;
}
