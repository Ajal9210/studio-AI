"use client";
import { FormEvent, Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { useLanguage } from "../language-provider";
import "./account.css";
import CustomerSupport from "./CustomerSupport";

const API = "/api/v1";
type User = { id: string; email: string; display_name: string | null; email_verified: boolean };
type License = { plan_code: string; subscription_status: string; addon_count: number; slot_limit: number; selected_features: string[]; remaining_slots: number };
const FEATURES = [
  ["media_analyzer","AI Media Analyzer","Video, foto va audio fayllarni tahlil qiladi.","working"],
  ["scene_intelligence","AI Scene Intelligence","Sahnalar va muhim kadrlarni aniqlaydi.","partial"],
  ["synchronization","AI Synchronization","Kamera, audio va vaqt chiziqlarini sinxronlaydi.","in_progress"],
  ["quality_control","AI Quality Control","Texnik xatolar va sifat muammolarini topadi.","partial"],
  ["creative_director","AI Creative Director","Montaj g‘oyasi va vizual yo‘nalishni taklif qiladi.","in_progress"],
  ["editing_engine","AI Editing Engine","Montaj ketma-ketligini tayyorlashga yordam beradi.","partial"],
  ["motion_engine","AI Motion Engine","Motion design va animatsiya jarayonlarini boshqaradi.","in_progress"],
  ["audio_engine","AI Audio Engine","Musiqa, ovoz va audio balansni tahlil qiladi.","partial"],
  ["text_engine","AI Text Engine","Subtitr, sarlavha va matnlarni tayyorlaydi.","in_progress"],
  ["quality_inspector","AI Quality Inspector","Yakuniy eksportdan oldin tekshiruv o‘tkazadi.","partial"],
] as const;

const LICENSE_TIERS = {
  "automatic-montage": {
    name: ["Avtomatik montaj", "Автоматический монтаж", "Automatic montage"],
    description: ["Loyiha va original media papkasini tanlang. Avtomatik tahlil va montaj tayyorlash.", "Выберите проект и папку с оригиналами. Автоматический анализ и подготовка монтажа.", "Choose a project and original media folder. Automatic analysis and montage preparation."],
  },
  "advertising-montage": {
    name: ["Reklama montaji", "Рекламный монтаж", "Advertising montage"],
    description: ["Reklama, mahsulot va brend roliklari uchun ijodiy modullar.", "Творческие модули для рекламы, продуктов и брендов.", "Creative modules for advertising, product and brand videos."],
  },
  "studio-full": {
    name: ["Studio Full", "Studio Full", "Studio Full"],
    description: ["Barcha Studio AI ijodiy modullari, ular ishga tushirilgan sari.", "Все творческие модули Studio AI по мере их запуска.", "All Studio AI creative modules as they become available."],
  },
  "custom-selection": {
    name: ["Moslashtirilgan tanlov", "Индивидуальный набор", "Custom selection"],
    description: ["Kerakli modullarni tanlang. Narx tanlov asosida alohida hisoblanadi.", "Выберите нужные модули. Стоимость рассчитывается индивидуально.", "Choose the modules you need. Pricing is calculated from your selection."],
  },
} as const;

function getRequestedPlan(planParam: string | null): keyof typeof LICENSE_TIERS | null {
  return planParam && Object.prototype.hasOwnProperty.call(LICENSE_TIERS, planParam)
    ? planParam as keyof typeof LICENSE_TIERS
    : null;
}

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(API + path, { ...init, credentials: "include", headers: { "Content-Type": "application/json", ...init.headers } });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "So‘rov bajarilmadi. Qayta urinib ko‘ring.");
  return data as T;
}

function AccountPageContent() {
  const searchParams = useSearchParams();
  const requestedPlan = getRequestedPlan(searchParams.get("plan"));
  const {language}=useLanguage(); const tr=(uz:string,ru:string,en:string)=>language==="uz"?uz:language==="ru"?ru:en;
  const [mode,setMode] = useState<"login"|"register">(requestedPlan ? "register" : "login");
  const [email,setEmail] = useState("");
  const [password,setPassword] = useState("");
  const [displayName,setDisplayName] = useState("");
  const [inviteCode,setInviteCode] = useState("");
  const [user,setUser] = useState<User|null>(null);
  const [license,setLicense] = useState<License|null>(null);
  const [selected,setSelected] = useState<string[]>([]);
  const [verificationToken,setVerificationToken] = useState("");
  const [pendingVerification,setPendingVerification] = useState(false);
  const [busy,setBusy] = useState(false);
  const [message,setMessage] = useState("");
  const [error,setError] = useState("");
  const [googleEnabled,setGoogleEnabled] = useState(false);

  const loadAccount = useCallback(async () => {
    const current = await api<User>("/auth/me");
    const currentLicense = await api<License>("/licenses/me");
    setUser(current); setLicense(currentLicense); setSelected(currentLicense.selected_features);
  }, []);

  useEffect(() => {
    let active = true;
    api<{enabled:boolean}>("/auth/google/status").then(result => {
      if (!active) return;
      setGoogleEnabled(result.enabled);
      if (window.location.search.includes("google=success")) {
        setMessage("Google hisobingiz orqali muvaffaqiyatli kirdingiz.");
        window.history.replaceState({}, "", window.location.pathname);
      }
    }).catch(() => { if (active) setGoogleEnabled(false); });
    api<User>("/auth/me").then(async current => {
      const currentLicense = await api<License>("/licenses/me");
      if (!active) return;
      setUser(current); setLicense(currentLicense); setSelected(currentLicense.selected_features);
    }).catch(() => { if (active) setUser(null); });
    return () => { active = false; };
  }, []);

  async function startGoogleLogin() {
    setBusy(true); setError("");
    try {
      const response = await fetch(API + "/auth/google/login", {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ invite_code: inviteCode || null }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Google orqali kirish boshlanmadi.");
      if (typeof data.authorization_url !== "string") throw new Error("Google avtorizatsiya manzili olinmadi.");
      window.location.assign(data.authorization_url);
    } catch (err) { setError(err instanceof Error ? err.message : "Google orqali kirish amalga oshmadi."); setBusy(false); }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setMessage("");
    try {
      if (mode === "register") {
        const result = await api<{email_verification:{required:boolean;message:string};development_verification_token?:string}>("/auth/register", {
          method:"POST", body:JSON.stringify({email,password,display_name:displayName,invite_code:inviteCode})
        });
        if (result.email_verification.required) {
          setVerificationToken(result.development_verification_token || "");
          setPendingVerification(true); setMessage(result.email_verification.message);
        } else {
          await api("/auth/login",{method:"POST",body:JSON.stringify({email,password})});
          await loadAccount(); setPassword(""); setMessage(result.email_verification.message);
        }
      } else {
        await api("/auth/login",{method:"POST",body:JSON.stringify({email,password})});
        await loadAccount(); setPassword(""); setMessage("Hisobingizga muvaffaqiyatli kirdingiz.");
      }
    } catch (err) { setError(err instanceof Error ? err.message : "Noma’lum xatolik."); }
    finally { setBusy(false); }
  }

  async function verifyEmail() {
    setBusy(true); setError("");
    try {
      await api("/auth/verify-email",{method:"POST",body:JSON.stringify({token:verificationToken})});
      await api("/auth/login",{method:"POST",body:JSON.stringify({email,password})});
      await loadAccount(); setPassword(""); setPendingVerification(false); setVerificationToken("");
      setMessage("Email tasdiqlandi. Hisobingiz ochildi.");
    } catch (err) { setError(err instanceof Error ? err.message : "Tasdiqlash amalga oshmadi."); }
    finally { setBusy(false); }
  }

  function toggleFeature(code:string) {
    setSelected(current => current.includes(code) ? current.filter(item=>item!==code) : [...current,code]);
  }

  async function saveFeatures() {
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await api<License>("/licenses/me",{method:"PUT",body:JSON.stringify({selected_features:selected})});
      setLicense(result); setSelected(result.selected_features); setMessage("AI modullar tanlovi saqlandi.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tanlovni saqlab bo‘lmadi.");
      await loadAccount().catch(()=>undefined);
    } finally { setBusy(false); }
  }

  async function logout() {
    setBusy(true);
    try { await api("/auth/logout",{method:"POST"}); setUser(null); setLicense(null); setSelected([]); setMessage("Hisobdan chiqildi."); }
    catch (err) { setError(err instanceof Error ? err.message : "Chiqish amalga oshmadi."); }
    finally { setBusy(false); }
  }

  return <main className="account-page">
    <header className="account-nav">
      <Link href="/studio" className="account-brand"><span>S</span><b>STUDIO <i>AI</i></b></Link>
      <div className="account-nav-right"><Link href="/">{tr("Bosh sahifa","Главная","Home")}</Link><Link href="/studio">Studio</Link><Link href="/workspace">{tr("Ish maydoni","Рабочее пространство","Workspace")}</Link><Link href="/devices">{tr("Qurilmalar","Устройства","Devices")}</Link>{user && <button onClick={logout} disabled={busy}>{tr("Chiqish","Выйти","Sign out")} ↗</button>}</div>
    </header>
    <section className="account-shell">
      <div className="account-intro">
        <div className="account-kicker"><span/> CREATIVE INTELLIGENCE STUDIO</div>
        <h1>{user ? <>{tr("Sizning","Ваш","Your")} <em>{tr("AI kabinetingiz.","AI-кабинет.","AI workspace.")}</em></> : <>{tr("Ijodiy ishlaringiz uchun","Для ваших творческих задач","For your creative work")} <em>{tr("bitta markaz.","единый центр.","one central hub.")}</em></>}</h1>
        <p>{tr("Hisobingizni boshqaring, AI modullarini tanlang va ish maydoningizni o‘zingizga moslang.","Управляйте аккаунтом, выбирайте AI-модули и настраивайте рабочее пространство.","Manage your account, choose AI modules and customize your workspace.")}</p>
        <div className="account-assurance"><span>◇</span> {tr("Asl media fayllar bu sahifaga yuklanmaydi va o‘zgartirilmaydi.","Оригинальные медиафайлы не загружаются и не изменяются.","Original media files are not uploaded or modified here.")}</div>
      </div>
      {requestedPlan && <section className="account-panel requested-plan">
        <div className="panel-eyebrow">{tr("TANLANGAN LITSENZIYA / SO‘ROV","ВЫБРАННАЯ ЛИЦЕНЗИЯ / ЗАПРОС","SELECTED LICENSE / REQUEST")}</div>
        <h2>{LICENSE_TIERS[requestedPlan].name[language==="uz"?0:language==="ru"?1:2]}</h2>
        <p>{LICENSE_TIERS[requestedPlan].description[language==="uz"?0:language==="ru"?1:2]}</p>
        <small>{tr("Bu hozircha litsenziya so‘rovi. Narx va faollashtirish ma’muriy tasdiqdan keyin belgilanadi.","Пока это запрос лицензии. Цена и активация определяются после подтверждения администратором.","This is a license request only. Pricing and activation require administrator approval.")}</small>
      </section>}
      {error && <div className="account-alert error">{error}</div>}
      {message && <div className="account-alert">{message}</div>}
      {!user ? <section className="account-panel auth-panel">
        <div className="panel-eyebrow">STUDIO AI ACCOUNT / 01</div>
        <button type="button" className="google-quick" onClick={startGoogleLogin} disabled={!googleEnabled||busy}>
          <span className="google-g">G</span><span className="google-quick-copy"><b>{tr("Google orqali davom etish","Продолжить через Google","Continue with Google")}</b><small>{googleEnabled?"Mavjud hisobga kiring yoki taklif kodi bilan yangi hisob oching":"Google OAuth sozlamalari kutilmoqda"}</small></span><i>↗</i>
        </button>
        {googleEnabled && mode === "login" && <div className="google-invite-field"><label>{tr("Yangi Google hisobi uchun taklif kodi (ixtiyoriy)","Код приглашения для нового Google-аккаунта (необязательно)","Invite code for a new Google account (optional)")}</label><input value={inviteCode} onChange={e=>setInviteCode(e.target.value)} placeholder={tr("Taklif kodi","Код приглашения","Invite code")} autoComplete="off"/></div>}
        <div className="auth-divider"><span>{tr("YOKI EMAIL ORQALI","ИЛИ ЧЕРЕЗ EMAIL","OR CONTINUE WITH EMAIL")}</span></div>
        <div className="auth-tabs">
          <button className={mode==="login"?"active":""} onClick={()=>{setMode("login");setPendingVerification(false);}}>{tr("Kirish","Войти","Sign in")}</button>
          <button className={mode==="register"?"active":""} onClick={()=>{setMode("register");setPendingVerification(false);}}>{tr("Ro‘yxatdan o‘tish","Регистрация","Sign up")}</button>
        </div>
        {pendingVerification ? <div className="verify-panel">
          <h2>{tr("Emailni tasdiqlash","Подтверждение email","Verify your email")}</h2>
          <p>Email yuborish xizmati hali ulanmagan. Mahalliy sinov uchun server bergan tasdiqlash kodini kiriting.</p>
          <label>{tr("Tasdiqlash kodi","Код подтверждения","Verification code")}</label>
          <input value={verificationToken} onChange={e=>setVerificationToken(e.target.value)} placeholder={tr("Tasdiqlash tokeni","Код подтверждения","Verification token")}/>
          <button className="account-primary" onClick={verifyEmail} disabled={busy||!verificationToken}>{tr("Tasdiqlash va davom etish","Подтвердить и продолжить","Verify and continue")} <span>↗</span></button>
        </div> : <form onSubmit={handleSubmit}>
          {mode==="register" && <><label>{tr("Ismingiz","Ваше имя","Your name")}</label><input value={displayName} onChange={e=>setDisplayName(e.target.value)} placeholder={tr("Ism","Имя","Name")} maxLength={120}/><label>{tr("Yopiq test taklif kodi","Код приглашения на закрытый тест","Private beta invite code")}</label><input value={inviteCode} onChange={e=>setInviteCode(e.target.value)} placeholder={tr("Taklif kodini kiriting","Введите код приглашения","Enter your invite code")} autoComplete="off"/></>}
          <label>Email</label><input type="email" value={email} onChange={e=>setEmail(e.target.value)} placeholder="name@example.com" autoComplete="email" required/>
          <label>{tr("Parol","Пароль","Password")}</label><input type="password" value={password} onChange={e=>setPassword(e.target.value)} placeholder={tr("Kamida 12 ta belgi","Не менее 12 символов","At least 12 characters")} minLength={mode==="register"?12:1} maxLength={256} autoComplete={mode==="register"?"new-password":"current-password"} required/>
          <button className="account-primary" type="submit" disabled={busy}>{busy?"Kutilmoqda...":mode==="login"?"Hisobga kirish":"Hisob yaratish"} <span>↗</span></button>
        </form>}
        <div className="auth-foot">Sessiya himoyasi: HttpOnly cookie · Argon2 parol xeshi</div>
      </section> : <div className="account-dashboard">
        <section className="account-panel account-profile">
          <div className="profile-monogram">{(user.display_name||user.email).slice(0,1).toUpperCase()}</div>
          <div className="profile-copy"><div className="panel-eyebrow">{tr("HISOB / FAOL SESSIYA","АККАУНТ / АКТИВНАЯ СЕССИЯ","ACCOUNT / ACTIVE SESSION")}</div><h2>{user.display_name||"Studio AI foydalanuvchisi"}</h2><p>{user.email}</p></div>
          <span className={"verify-state "+(user.email_verified?"verified":"")}>{user.email_verified?"EMAIL VERIFIED":"EMAIL NOT VERIFIED"}</span>
        </section>
        <section className="account-panel license-panel">
          <div className="license-heading"><div><div className="panel-eyebrow">{tr("SIZNING AI VOSITALARINGIZ / 02","ВАШИ AI-ИНСТРУМЕНТЫ / 02","YOUR AI TOOLKIT / 02")}</div><h2>{tr("AI modullarini tanlang","Выберите AI-модули","Choose AI modules")}</h2><p>{tr("Istalgan modullarni tanlang. Boshlang‘ich hisobda 3 ta joy mavjud.","Выберите нужные модули. В стартовом аккаунте доступно 3 места.","Choose your modules. The starter account includes 3 slots.")}</p></div>
            <div className="slot-meter"><strong>{selected.length}<i> / {license?.slot_limit??3}</i></strong><span>{tr("FAOL MODUL","АКТИВНЫЕ МОДУЛИ","ACTIVE MODULES")}</span></div>
          </div>
          <div className="slot-track"><span style={{width:Math.min(100,(selected.length/(license?.slot_limit??3))*100)+"%"}}/></div>
          <div className="feature-picker">{FEATURES.map((feature,index)=>{
            const checked=selected.includes(feature[0]); const locked=!checked&&selected.length>=(license?.slot_limit??3);
            const stateLabel=feature[3]==="working"?tr("Ishlaydi","Работает","Working"):feature[3]==="partial"?tr("Qisman ishlaydi","Частично работает","Partially working"):tr("Jarayonda","В разработке","In development");
            return <button type="button" key={feature[0]} className={"feature-option "+(checked?"chosen ":"")+(locked?"locked":"")} onClick={()=>toggleFeature(feature[0])} disabled={locked||busy}>
              <span className="feature-index">{String(index+1).padStart(2,"0")}</span><span className="feature-option-copy"><b>{feature[1]}</b><small>{feature[2]}</small><span className={"feature-state "+feature[3]}>{stateLabel}</span></span><span className="feature-check">{checked?"✓":"+"}</span>
            </button>;
          })}</div>
          <div className="license-bottom"><p>{Math.max(0,(license?.slot_limit??3)-selected.length)} ta bo‘sh modul joyi qoldi. Har bir qo‘shimcha litsenziya +3 joy ochadi.</p><button className="account-primary" onClick={saveFeatures} disabled={busy}>{busy?"Saqlanmoqda...":"Tanlovni saqlash"} <span>↗</span></button></div>
          <div className="license-note">To‘lov provayderi hali ulanmagan. Qo‘shimcha joylar xaridi hozircha faollashtirilmagan.</div>
        </section>
      </div>}
      {user && <CustomerSupport />}
    </section>
    <footer className="account-footer"><span>STUDIO AI CREATIVE INTELLIGENCE</span><span>PRIVATE BY DESIGN · ORIGINAL MEDIA STAYS LOCAL</span></footer>
  </main>;
}


export default function AccountPage() {
  return (
    <Suspense fallback={<main className="account-page" aria-busy="true" />}>
      <AccountPageContent />
    </Suspense>
  );
}
