"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useLanguage } from "../language-provider";
import "./workspace.css";

const profiles = ["AI Family & Stories","AI Commercial","AI Product","AI Social Media","AI Automotive","AI Motion Design","AI Events","AI Custom"];
const modules = ["Media Analyzer","Scene Intelligence","Synchronization","Quality Control","Creative Director","Editing Intelligence","Motion Engine","Audio Engine","Text Engine","Quality Inspector"];
type Message = { role:"assistant"|"user"; text:string };
type Project = { id:string; name:string; profile:string; created:string; note:string };
type CloudTask = { id:string; task_type:string; profile:string; prompt:string; status:string; created_at:string; updated_at:string };
const API="/api/v1";
const KEY="studio-ai-cloud-projects-v1";
const starter:Project[]=[
 {id:"p-01",name:"Brand film / Autumn campaign",profile:"AI Commercial",created:"15 NOV 2026",note:"Creative direction va vizual konsept"},
 {id:"p-02",name:"Automotive cinematic",profile:"AI Automotive",created:"14 NOV 2026",note:"Kadrlar tahlili uchun loyiha"}
];
const initialMessages:Message[]=[
 {role:"assistant",text:"Xush kelibsiz. Men Studio AI Creative Intelligence yordamchisiman. Vazifangizni ayting: materiallarni tahlil qilish, kreativ yo‘nalish topish yoki Premiere Pro uchun montaj rejasini tayyorlashda yordam beraman."}
];
export default function WorkspacePage(){
 const {language}=useLanguage();
 const tr=(uz:string,ru:string,en:string)=>language==="uz"?uz:language==="ru"?ru:en;
 const [projects,setProjects]=useState<Project[]>(starter),[selected,setSelected]=useState("p-01"),[profile,setProfile]=useState(profiles[1]),[loaded,setLoaded]=useState(false);
 const [messages,setMessages]=useState<Message[]>(initialMessages),[prompt,setPrompt]=useState(""),[notice,setNotice]=useState("");
 const [authState,setAuthState]=useState<"checking"|"signed_in"|"signed_out">("checking");
 const [tasks,setTasks]=useState<CloudTask[]>([]);
 const [sending,setSending]=useState(false);
 const [bridge,setBridge]=useState<"unknown"|"checking"|"offline">("unknown"),[showNew,setShowNew]=useState(false),[newName,setNewName]=useState("");
 const [module,setModule]=useState("Creative Director"),[compute,setCompute]=useState("Balanced"),[tab,setTab]=useState("assistant");
 const refreshTasks=useCallback(async()=>{
  const response=await fetch(`${API}/tasks?limit=30`,{credentials:"include"});
  if(!response.ok)throw new Error("Vazifalar ro‘yxatini olish uchun hisobga kiring.");
  const data=await response.json();
  setTasks(Array.isArray(data.tasks)?data.tasks:[]);
 },[]);
 useEffect(()=>{let active=true;const loadAccount=async()=>{
  try{
   const response=await fetch(`${API}/auth/me`,{credentials:"include"});
   if(!response.ok){if(active)setAuthState("signed_out");return;}
   if(active)setAuthState("signed_in");
   try{await refreshTasks()}catch(error){if(active)setNotice(error instanceof Error?error.message:"Vazifalar yuklanmadi.");}
  }catch{if(active)setAuthState("signed_out");}
 };void loadAccount();return()=>{active=false}},[refreshTasks]);
 useEffect(()=>{Promise.resolve().then(()=>{const params=new URLSearchParams(window.location.search);const incoming=params.get("prompt");if(incoming)setPrompt(incoming);if(incoming&&params.get("mediaSelected")==="1")setNotice("Matnli topshiriq ish maydoniga olib kelindi. Tanlangan media fayllar yuklanmadi va qurilmangizda qoldi.");else if(incoming)setNotice("Bosh sahifadagi matnli topshiriq ish maydoniga olib kelindi.");try{const raw=localStorage.getItem(KEY);if(raw){const parsed=JSON.parse(raw);if(Array.isArray(parsed)&&parsed.length)setProjects(parsed)}}catch{}setLoaded(true)})},[]);
 useEffect(()=>{if(loaded)localStorage.setItem(KEY,JSON.stringify(projects))},[projects,loaded]);
 const current=projects.find(p=>p.id===selected)??projects[0];
 const send=async()=>{
  const value=prompt.trim();if(!value||sending)return;
  if(authState!=="signed_in"){setNotice("Vazifa yuborish uchun Studio AI hisobingizga kiring.");return;}
  setSending(true);setMessages(m=>[...m,{role:"user",text:value}]);setPrompt("");
  const profileId=(current?.profile??profile).toLowerCase().replace(/[^a-z0-9]+/g,"_").replace(/^_+|_+$/g,"").slice(0,64);
  const taskType=module==="Media Analyzer"||module==="Scene Intelligence"||module==="Quality Inspector"?"media_analysis":module==="Audio Engine"?"audio_analysis":module==="Motion Engine"?"storyboard":module==="Text Engine"?"script":"creative_plan";
  try{
   const response=await fetch(`${API}/tasks`,{method:"POST",credentials:"include",headers:{"Content-Type":"application/json"},body:JSON.stringify({task_type:taskType,profile:profileId,prompt:value,options:{module,compute,project_id:current?.id??null}})});
   const data=await response.json().catch(()=>({}));
   if(response.status===401){setAuthState("signed_out");throw new Error("Sessiya tugagan. Hisobingizga qayta kiring.");}
   if(!response.ok)throw new Error(typeof data.detail==="string"?data.detail:"Vazifani navbatga yuborib bo‘lmadi.");
   const task=data as CloudTask;
   setTasks(old=>[task,...old.filter(item=>item.id!==task.id)]);
   setMessages(m=>[...m,{role:"assistant",text:`Vazifa ${task.id.slice(0,8)} Cloud navbatiga qabul qilindi. Hozircha Desktop worker avtomatik bajarish sikli ulanmagan, shuning uchun vazifa navbatda kutadi. Natija tayyor deb ko‘rsatilmaydi.`}]);
   setNotice("Vazifa faqat metama’lumot sifatida saqlandi. Asl media fayllar Cloud’ga yuborilmadi. Desktop worker integratsiyasi tugamaguncha vazifa navbatda qoladi.");
  }catch(error){setMessages(m=>[...m,{role:"assistant",text:`Vazifa yuborilmadi: ${error instanceof Error?error.message:"Noma’lum xatolik"}`}]);}
  finally{setSending(false);}
 };
 const checkBridge=async()=>{setBridge("checking");setNotice("Bridge holati tekshirilmoqda. Mahalliy Bridge API manzili hali konfiguratsiya qilinmagan.");await new Promise(r=>setTimeout(r,700));setBridge("offline");};
 const createProject=(e:React.FormEvent)=>{e.preventDefault();if(!newName.trim())return;const p={id:crypto.randomUUID(),name:newName.trim(),profile,created:new Date().toLocaleDateString("uz-UZ",{day:"2-digit",month:"short",year:"numeric"}).toUpperCase(),note:"Yangi Cloud AI loyihasi"};setProjects(old=>[p,...old]);setSelected(p.id);setNewName("");setShowNew(false);setNotice("Loyiha yaratildi. Faqat loyiha metama’lumotlari saqlandi, media fayllar o‘zgartirilmadi.");};
 const suggestions=["Ushbu materiallar uchun kreativ konsept ishlab chiq","Kadrlarni sahnalar bo‘yicha tahlil qilish rejasini tuz","Premiere Pro uchun montaj ketma-ketligini taklif qil"];
 return <main className="cloud-app">
  <aside className="cloud-sidebar">
   <Link href="/studio" className="brand"><span className="brand-mark">S</span><span>STUDIO <b>AI</b><small>CREATIVE INTELLIGENCE</small></span></Link>
   <div className="workspace-label">WORKSPACE <b>⌄</b></div><div className="workspace-name">Karimov Production</div>
   <div className="nav-caption">{tr("AI ISH MAYDONI","РАБОЧЕЕ ПРОСТРАНСТВО AI","AI WORKSPACE")}</div>
   <button className={tab==="assistant"?"nav-item active":"nav-item"} onClick={()=>setTab("assistant")}><span>✳</span> {tr("AI yordamchi","AI-помощник","AI Assistant")}</button>
   <button className={tab==="projects"?"nav-item active":"nav-item"} onClick={()=>setTab("projects")}><span>▤</span> {tr("Loyihalar","Проекты","Projects")}</button>
   <button className={tab==="modules"?"nav-item active":"nav-item"} onClick={()=>setTab("modules")}><span>◈</span> {tr("AI Core modullari","Модули AI Core","AI Core modules")}</button>
   <button className={tab==="activity"?"nav-item active":"nav-item"} onClick={()=>setTab("activity")}><span>◷</span> {tr("Faollik va vazifalar","Активность и задачи","Activity & tasks")}</button>
   <div className="nav-caption second">{tr("ULANISHLAR","ПОДКЛЮЧЕНИЯ","CONNECTIONS")}</div>
   <button className="nav-item" onClick={checkBridge}><span>⌁</span> Premiere Bridge <i className="dot off"/></button>
   <button className="nav-item" onClick={()=>setNotice("Cloud compute tanlovi vazifa og‘irligiga qarab boshqariladi. Hozircha real GPU sessiyasi ishga tushirilmaydi.")}><span>▦</span> {tr("Cloud hisoblash","Облачные вычисления","Cloud compute")}</button>
   <div className="sidebar-bottom"><div className="privacy-card"><span>⬡</span><div><b>{tr("Maxfiylik birinchi o‘rinda","Конфиденциальность прежде всего","Private by design")}</b><small>{tr("Asl media qurilmada qoladi","Оригиналы остаются на устройстве","Original media stays local")}</small></div><i/></div><Link href="/devices" className="account-link">⌁ &nbsp; {tr("Qurilmalar va vazifalar","Устройства и задачи","Devices & tasks")}</Link><Link href="/account" className="account-link">◎ &nbsp; {tr("Hisob va litsenziya","Аккаунт и лицензия","Account & License")}</Link><div className="byline">PRODUCT BY<br/><b>KARIMOV PRODUCTION</b></div></div>
  </aside>
  <section className="cloud-main">
   <header className="cloud-top"><div className="crumb">Studio AI <span>/</span> Workspace <span>/</span> <b>{tab==="assistant"?"AI Assistant":tab==="projects"?"Projects":tab==="modules"?"AI Core":"Activity"}</b></div><div className="top-actions"><span className="secure-tag">⬡ {tr("MAXFIY SESSIYA","ЧАСТНАЯ СЕССИЯ","PRIVATE SESSION")}</span><Link href="/account" className="user-avatar">KP</Link></div></header>
   <div className="cloud-body">
    <div className="hero-line"><div><div className="eyebrow">CREATIVE INTELLIGENCE PLATFORM <span>·</span> 01 / WORKSPACE</div><h1>Ideas into <em>direction.</em></h1><p>AI bilan fikrlang, materiallarni tahlil qiling va ijodiy ish oqimini boshqaring. Montaj Premiere Pro’da qoladi.</p></div><div className="session-state"><i/> {authState==="checking"?"ACCOUNT: CHECKING":authState==="signed_in"?"ACCOUNT: CONNECTED":"SIGN IN REQUIRED"} <small>DESKTOP WORKER: PENDING</small></div></div>
    {authState==="signed_out"&&<div className="notice"><span>!</span>{tr("Vazifa yuborish uchun avval hisobingizga kiring.","Чтобы отправлять задачи, сначала войдите в аккаунт.","Sign in to your account before submitting tasks.")}<Link href="/account">{tr("Hisobga kirish","Войти","Sign in")} ↗</Link></div>}
    {notice&&<div className="notice"><span>i</span>{notice}<button onClick={()=>setNotice("")}>×</button></div>}
    <div className="context-bar"><div className="context-project"><span className="context-icon">◈</span><div><small>{tr("FAOL LOYIHA","АКТИВНЫЙ ПРОЕКТ","ACTIVE PROJECT")}</small><b>{current?.name??"Loyiha tanlanmagan"}</b></div><select aria-label="Faol loyiha" value={selected} onChange={e=>setSelected(e.target.value)}>{projects.map(p=><option value={p.id} key={p.id}>{p.name}</option>)}</select></div><div className="context-profile"><small>{tr("IJODIY PROFIL","ТВОРЧЕСКИЙ ПРОФИЛЬ","CREATIVE PROFILE")}</small><select value={current?.profile??profile} onChange={e=>{setProfile(e.target.value);setProjects(old=>old.map(p=>p.id===selected?{...p,profile:e.target.value}:p))}}>{profiles.map(p=><option key={p}>{p}</option>)}</select></div><button className="add-project" onClick={()=>setShowNew(true)}>＋ {tr("Yangi loyiha","Новый проект","New project")}</button></div>
    {tab==="assistant"&&<div className="assistant-layout">
      <section className="chat-panel"><div className="chat-head"><div><span className="ai-orb">✳</span><div><b>{tr("Studio AI yordamchisi","Помощник Studio AI","Studio AI Assistant")}</b><small>CREATIVE DIRECTOR · GENERAL INTELLIGENCE</small></div></div><span className="model-state"><i/> {tr("NAMOYISH REJIMI","РЕЖИМ ПРЕДПРОСМОТРА","PREVIEW MODE")}</span></div>
       <div className="chat-scroll"><div className="date-divider"><span>{tr("SESSIYA BOSHLANDI · BUGUN","СЕССИЯ НАЧАЛАСЬ · СЕГОДНЯ","SESSION STARTED · TODAY")}</span></div>{messages.map((m,i)=><div className={"message "+m.role} key={i}>{m.role==="assistant"&&<span className="message-avatar">S</span>}<div className="message-content"><small>{m.role==="assistant"?"STUDIO AI":"YOU"}</small><p>{m.text}</p></div></div>)}{messages.length===1&&<div className="suggestions"><small>{tr("TEZKOR BOSHLASH","БЫСТРЫЙ СТАРТ","QUICK START")}</small>{suggestions.map(s=><button key={s} onClick={()=>setPrompt(s)}>{s}<span>↗</span></button>)}</div>}</div>
       <div className="composer"><div className="composer-tools"><button onClick={()=>setNotice("Media tanlash funksiyasi keyingi bosqichda Bridge orqali xavfsiz ulanadi. Asl fayllar hozir tanlanmaydi.")}>＋ {tr("Kontekst qo‘shish","Добавить контекст","Attach context")}</button><span>Cloud queue only · Desktop execution pending</span></div><div className="composer-input"><textarea value={prompt} onChange={e=>setPrompt(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send()}}} placeholder={tr("Studio AI’ga vazifangizni yozing...","Опишите задачу для Studio AI...","Describe your task for Studio AI...")} rows={2}/><button onClick={send} disabled={!prompt.trim()||sending} aria-label="Yuborish">{sending?"…":"↑"}</button></div></div>
      </section>
      <aside className="right-rail"><section className="rail-card bridge-card"><div className="rail-title"><span>PREMIERE CONNECTION</span><span className="bridge-symbol">⌁</span></div><div className="bridge-product"><div className="premiere-icon">Pr</div><div><b>Adobe Premiere Pro</b><small>LOCAL BRIDGE CONNECTION</small></div></div><div className="connection-status"><i className={bridge==="offline"?"":"pulse"}/><b>{bridge==="checking"?"Tekshirilmoqda…":bridge==="offline"?"Ulanmagan":"Tekshirish kerak"}</b><small>{bridge==="offline"?"Bridge endpoint sozlanmagan":"Bridge holati tasdiqlanmagan"}</small></div><button className="outline-action" onClick={checkBridge} disabled={bridge==="checking"}>{bridge==="checking"?"Tekshirilmoqda":"Bridge holatini tekshirish"} <span>↗</span></button><p className="micro-note">Montaj, timeline va eksport Premiere Pro’da bajariladi. Studio AI montaj dasturi emas.</p></section>
       <section className="rail-card"><div className="rail-title"><span>{tr("AI HISOBLASH PROFILI","ПРОФИЛЬ ВЫЧИСЛЕНИЙ AI","AI COMPUTE PROFILE")}</span><span className="rail-help">i</span></div><div className="compute-options">{["Economy","Balanced","Advanced"].map(v=><button key={v} className={compute===v?"compute-option chosen":"compute-option"} onClick={()=>setCompute(v)}><span>{v}</span><small>{v==="Economy"?"Yengil vazifalar":v==="Balanced"?"Kundalik AI tahlil":"Murakkab AI vazifalar"}</small>{compute===v&&<b>✓</b>}</button>)}</div><div className="compute-foot">TANLOV SAQLANDI · HISOBLASH HALI ISHGA TUSHMAGAN</div></section>
       <section className="rail-card module-card"><div className="rail-title"><span>{tr("FAOL AI MODULI","АКТИВНЫЙ МОДУЛЬ AI","ACTIVE AI MODULE")}</span><span className="module-count">01 / 10</span></div><div className="module-current"><span>✳</span><div><b>{module}</b><small>{tr("Ulanishga tayyorlanmoqda","Готовится к подключению","Ready for integration")}</small></div></div><select value={module} onChange={e=>setModule(e.target.value)}>{modules.map(m=><option key={m}>{m}</option>)}</select><button className="text-action" onClick={()=>setTab("modules")}>{tr("Barcha modullarni ko‘rish","Посмотреть все модули","View all modules")} ↗</button></section>
       <section className="privacy-rail"><span>⬡</span><div><b>{tr("Asl media himoyasi","Защита оригиналов","Original media protection")}</b><small>{tr("Asl fayllar o‘zgartirilmaydi. Cloud’ga ruxsatsiz yuklanmaydi.","Оригиналы не изменяются и не загружаются в облако без разрешения.","Original files are not modified or uploaded to the cloud without permission.")}</small></div></section>
      </aside>
     </div>}
    {tab==="projects"&&<section className="content-card"><div className="section-head"><div><div className="eyebrow">YOUR CREATIVE WORK</div><h2>{tr("Loyihalar","Проекты","Projects")}</h2></div><button className="primary-action" onClick={()=>setShowNew(true)}>＋ New project</button></div><div className="project-grid">{projects.map(p=><button key={p.id} className={selected===p.id?"project-card selected":"project-card"} onClick={()=>setSelected(p.id)}><span className="project-card-mark">✳</span><small>{p.profile}</small><b>{p.name}</b><em>{p.created}</em></button>)}</div></section>}
    {tab==="modules"&&<section className="content-card"><div className="eyebrow">UNIVERSAL AI CORE</div><h2>{tr("10 ta intellekt moduli","10 интеллектуальных модулей","10 intelligence modules")}</h2><p className="section-sub">Bitta umumiy AI tizimi. Har bir modul vazifaga qarab faollashadi, alohida montaj dasturi emas.</p><div className="module-grid">{modules.map((m,i)=><button key={m} onClick={()=>{setModule(m);setTab("assistant")}} className="module-tile"><span>{String(i+1).padStart(2,"0")}</span><b>{m}</b><small>MODULE · READY FOR INTEGRATION</small><em>↗</em></button>)}</div></section>}
    {tab==="activity"&&<section className="content-card"><div className="section-head"><div><div className="eyebrow">CLOUD TASK QUEUE</div><h2>{tr("Faollik va vazifalar","Активность и задачи","Activity & tasks")}</h2></div><button className="outline-action" onClick={()=>refreshTasks().catch(error=>setNotice(error instanceof Error?error.message:"Vazifalar yangilanmadi."))}>{tr("Yangilash","Обновить","Refresh")} ↻</button></div>{authState==="signed_out"?<div className="activity-empty"><span>◎</span><b>{tr("Hisobga kirish talab qilinadi","Требуется вход в аккаунт","Sign-in required")}</b><p><Link href="/account">{tr("Studio AI hisobiga kiring","Войдите в аккаунт Studio AI","Sign in to Studio AI")} ↗</Link></p></div>:tasks.length===0?<div className="activity-empty"><span>◷</span><b>{tr("Hozircha vazifalar yo‘q","Пока нет задач","No tasks yet")}</b><p>{tr("Yuborilgan vazifalar shu yerda ko‘rinadi. AI bajarilishi Desktop worker integratsiyasini kutmoqda.","Отправленные задачи появятся здесь. Выполнение AI ожидает интеграции Desktop worker.","Submitted tasks appear here. AI execution is waiting for the Desktop worker integration.")}</p></div>:<div className="task-list">{tasks.map(task=><article className="task-row" key={task.id}><div className="task-main"><b>{task.task_type.replaceAll("_"," ")}</b><small>{task.profile} · {task.id.slice(0,8)}</small><p>{task.prompt||tr("Matnli topshiriq","Текстовая задача","Text task")}</p></div><div className="task-meta"><span className={`task-status ${task.status}`}>{task.status==="queued"?tr("Navbatda","В очереди","Queued"):task.status==="running"?tr("Bajarilmoqda","Выполняется","Running"):task.status==="completed"?tr("Tugallandi","Завершено","Completed"):task.status==="failed"?tr("Xatolik","Ошибка","Failed"):task.status}</span><small>{new Date(task.created_at).toLocaleString()}</small></div></article>)}</div>}</section>}
    <footer className="cloud-footer"><span>STUDIO AI · CREATIVE INTELLIGENCE</span><span>PREMIERE PRO IS THE EDITING ENVIRONMENT</span><b>PRODUCT BY KARIMOV PRODUCTION</b></footer>
   </div>
  </section>
  {showNew&&<div className="modal-shade" onMouseDown={e=>{if(e.target===e.currentTarget)setShowNew(false)}}><form className="project-modal" onSubmit={createProject}><div className="eyebrow">NEW CREATIVE PROJECT</div><h2>{tr("Yangi loyiha","Новый проект","New project")}</h2><label>{tr("Loyiha nomi","Название проекта","Project name")}<input value={newName} onChange={e=>setNewName(e.target.value)} placeholder="Masalan: Brand film 2026" required maxLength={90}/></label><label>{tr("Ijodiy profil","Творческий профиль","Creative profile")}<select value={profile} onChange={e=>setProfile(e.target.value)}>{profiles.map(p=><option key={p}>{p}</option>)}</select></label><p>Faqat loyiha metama’lumotlari saqlanadi. Media fayllar import qilinmaydi.</p><div><button type="button" className="cancel" onClick={()=>setShowNew(false)}>{tr("Bekor qilish","Отмена","Cancel")}</button><button type="submit" className="primary-action">{tr("Loyiha yaratish","Создать проект","Create project")} ↗</button></div></form></div>}
 </main>;
}
