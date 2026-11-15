"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useLanguage } from "../language-provider";
import "./workspace.css";

const profiles = ["AI Family & Stories","AI Commercial","AI Product","AI Social Media","AI Automotive","AI Motion Design","AI Events","AI Custom"];
const modules = ["Media Analyzer","Scene Intelligence","Synchronization","Quality Control","Creative Director","Editing Intelligence","Motion Engine","Audio Engine","Text Engine","Quality Inspector"];
type Message = { role:"assistant"|"user"; text:string };
type Project = { id:string; name:string; profile:string; created:string; note:string };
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
 const [bridge,setBridge]=useState<"unknown"|"checking"|"offline">("unknown"),[showNew,setShowNew]=useState(false),[newName,setNewName]=useState("");
 const [module,setModule]=useState("Creative Director"),[compute,setCompute]=useState("Balanced"),[tab,setTab]=useState("assistant");
 useEffect(()=>{Promise.resolve().then(()=>{const params=new URLSearchParams(window.location.search);const incoming=params.get("prompt");if(incoming)setPrompt(incoming);if(incoming&&params.get("mediaSelected")==="1")setNotice("Matnli topshiriq ish maydoniga olib kelindi. Tanlangan media fayllar yuklanmadi va qurilmangizda qoldi.");else if(incoming)setNotice("Bosh sahifadagi matnli topshiriq ish maydoniga olib kelindi.");try{const raw=localStorage.getItem(KEY);if(raw){const parsed=JSON.parse(raw);if(Array.isArray(parsed)&&parsed.length)setProjects(parsed)}}catch{}setLoaded(true)})},[]);
 useEffect(()=>{if(loaded)localStorage.setItem(KEY,JSON.stringify(projects))},[projects,loaded]);
 const current=projects.find(p=>p.id===selected)??projects[0];
 const send=()=>{const value=prompt.trim();if(!value)return;setMessages(m=>[...m,{role:"user",text:value}]);setPrompt("");setNotice("So‘rov qabul qilindi. AI Core serveri ulanmagani sababli hozircha real tahlil bajarilmadi. Backend integratsiyasi keyingi bosqichda ulanadi.");};
 const checkBridge=async()=>{setBridge("checking");setNotice("Bridge holati tekshirilmoqda. Mahalliy Bridge API manzili hali konfiguratsiya qilinmagan.");await new Promise(r=>setTimeout(r,700));setBridge("offline");};
 const createProject=(e:React.FormEvent)=>{e.preventDefault();if(!newName.trim())return;const p={id:crypto.randomUUID(),name:newName.trim(),profile,created:new Date().toLocaleDateString("uz-UZ",{day:"2-digit",month:"short",year:"numeric"}).toUpperCase(),note:"Yangi Cloud AI loyihasi"};setProjects(old=>[p,...old]);setSelected(p.id);setNewName("");setShowNew(false);setNotice("Loyiha yaratildi. Faqat loyiha metama’lumotlari saqlandi, media fayllar o‘zgartirilmadi.");};
 const suggestions=["Ushbu materiallar uchun kreativ konsept ishlab chiq","Kadrlarni sahnalar bo‘yicha tahlil qilish rejasini tuz","Premiere Pro uchun montaj ketma-ketligini taklif qil"];
 return <main className="cloud-app">
  <aside className="cloud-sidebar">
   <Link href="/studio" className="brand"><span className="brand-mark">S</span><span>STUDIO <b>AI</b><small>CREATIVE INTELLIGENCE</small></span></Link>
   <div className="workspace-label">WORKSPACE <b>⌄</b></div><div className="workspace-name">Karimov Production</div>
   <div className="nav-caption">{tr("AI ISH MAYDONI","РАБОЧЕЕ ПРОСТРАНСТВО AI","AI WORKSPACE")}</div>
   <button className={tab==="assistant"?"nav-item active":"nav-item"} onClick={()=>setTab("assistant")}><span>✳</span> AI Assistant</button>
   <button className={tab==="projects"?"nav-item active":"nav-item"} onClick={()=>setTab("projects")}><span>▤</span> Projects</button>
   <button className={tab==="modules"?"nav-item active":"nav-item"} onClick={()=>setTab("modules")}><span>◈</span> AI Core modules</button>
   <button className={tab==="activity"?"nav-item active":"nav-item"} onClick={()=>setTab("activity")}><span>◷</span> Activity & tasks</button>
   <div className="nav-caption second">{tr("ULANISHLAR","ПОДКЛЮЧЕНИЯ","CONNECTIONS")}</div>
   <button className="nav-item" onClick={checkBridge}><span>⌁</span> Premiere Bridge <i className="dot off"/></button>
   <button className="nav-item" onClick={()=>setNotice("Cloud compute tanlovi vazifa og‘irligiga qarab boshqariladi. Hozircha real GPU sessiyasi ishga tushirilmaydi.")}><span>▦</span> Cloud compute</button>
   <div className="sidebar-bottom"><div className="privacy-card"><span>⬡</span><div><b>Private by design</b><small>Original media stays local</small></div><i/></div><Link href="/devices" className="account-link">⌁ &nbsp; Qurilmalar va vazifalar</Link><Link href="/account" className="account-link">◎ &nbsp; Account & License</Link><div className="byline">PRODUCT BY<br/><b>KARIMOV PRODUCTION</b></div></div>
  </aside>
  <section className="cloud-main">
   <header className="cloud-top"><div className="crumb">Studio AI <span>/</span> Workspace <span>/</span> <b>{tab==="assistant"?"AI Assistant":tab==="projects"?"Projects":tab==="modules"?"AI Core":"Activity"}</b></div><div className="top-actions"><span className="secure-tag">⬡ PRIVATE SESSION</span><Link href="/account" className="user-avatar">KP</Link></div></header>
   <div className="cloud-body">
    <div className="hero-line"><div><div className="eyebrow">CREATIVE INTELLIGENCE PLATFORM <span>·</span> 01 / WORKSPACE</div><h1>Ideas into <em>direction.</em></h1><p>AI bilan fikrlang, materiallarni tahlil qiling va ijodiy ish oqimini boshqaring. Montaj Premiere Pro’da qoladi.</p></div><div className="session-state"><i/> CLOUD WORKSPACE <small>AI ENGINE: NOT CONNECTED</small></div></div>
    {notice&&<div className="notice"><span>i</span>{notice}<button onClick={()=>setNotice("")}>×</button></div>}
    <div className="context-bar"><div className="context-project"><span className="context-icon">◈</span><div><small>{tr("FAOL LOYIHA","АКТИВНЫЙ ПРОЕКТ","ACTIVE PROJECT")}</small><b>{current?.name??"Loyiha tanlanmagan"}</b></div><select aria-label="Faol loyiha" value={selected} onChange={e=>setSelected(e.target.value)}>{projects.map(p=><option value={p.id} key={p.id}>{p.name}</option>)}</select></div><div className="context-profile"><small>{tr("IJODIY PROFIL","ТВОРЧЕСКИЙ ПРОФИЛЬ","CREATIVE PROFILE")}</small><select value={current?.profile??profile} onChange={e=>{setProfile(e.target.value);setProjects(old=>old.map(p=>p.id===selected?{...p,profile:e.target.value}:p))}}>{profiles.map(p=><option key={p}>{p}</option>)}</select></div><button className="add-project" onClick={()=>setShowNew(true)}>＋ New project</button></div>
    {tab==="assistant"&&<div className="assistant-layout">
      <section className="chat-panel"><div className="chat-head"><div><span className="ai-orb">✳</span><div><b>{tr("Studio AI yordamchisi","Помощник Studio AI","Studio AI Assistant")}</b><small>CREATIVE DIRECTOR · GENERAL INTELLIGENCE</small></div></div><span className="model-state"><i/> PREVIEW MODE</span></div>
       <div className="chat-scroll"><div className="date-divider"><span>SESSION STARTED · TODAY</span></div>{messages.map((m,i)=><div className={"message "+m.role} key={i}>{m.role==="assistant"&&<span className="message-avatar">S</span>}<div className="message-content"><small>{m.role==="assistant"?"STUDIO AI":"YOU"}</small><p>{m.text}</p></div></div>)}{messages.length===1&&<div className="suggestions"><small>QUICK START</small>{suggestions.map(s=><button key={s} onClick={()=>setPrompt(s)}>{s}<span>↗</span></button>)}</div>}</div>
       <div className="composer"><div className="composer-tools"><button onClick={()=>setNotice("Media tanlash funksiyasi keyingi bosqichda Bridge orqali xavfsiz ulanadi. Asl fayllar hozir tanlanmaydi.")}>＋ Attach context</button><span>AI may make mistakes. Review before applying.</span></div><div className="composer-input"><textarea value={prompt} onChange={e=>setPrompt(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send()}}} placeholder={tr("Studio AI’ga vazifangizni yozing...","Опишите задачу для Studio AI...","Describe your task for Studio AI...")} rows={2}/><button onClick={send} disabled={!prompt.trim()} aria-label="Yuborish">↑</button></div></div>
      </section>
      <aside className="right-rail"><section className="rail-card bridge-card"><div className="rail-title"><span>PREMIERE CONNECTION</span><span className="bridge-symbol">⌁</span></div><div className="bridge-product"><div className="premiere-icon">Pr</div><div><b>Adobe Premiere Pro</b><small>LOCAL BRIDGE CONNECTION</small></div></div><div className="connection-status"><i className={bridge==="offline"?"":"pulse"}/><b>{bridge==="checking"?"Tekshirilmoqda…":bridge==="offline"?"Ulanmagan":"Tekshirish kerak"}</b><small>{bridge==="offline"?"Bridge endpoint sozlanmagan":"Bridge holati tasdiqlanmagan"}</small></div><button className="outline-action" onClick={checkBridge} disabled={bridge==="checking"}>{bridge==="checking"?"Tekshirilmoqda":"Bridge holatini tekshirish"} <span>↗</span></button><p className="micro-note">Montaj, timeline va eksport Premiere Pro’da bajariladi. Studio AI montaj dasturi emas.</p></section>
       <section className="rail-card"><div className="rail-title"><span>AI COMPUTE PROFILE</span><span className="rail-help">i</span></div><div className="compute-options">{["Economy","Balanced","Advanced"].map(v=><button key={v} className={compute===v?"compute-option chosen":"compute-option"} onClick={()=>setCompute(v)}><span>{v}</span><small>{v==="Economy"?"Yengil vazifalar":v==="Balanced"?"Kundalik AI tahlil":"Murakkab AI vazifalar"}</small>{compute===v&&<b>✓</b>}</button>)}</div><div className="compute-foot">TANLOV SAQLANDI · HISOBLASH HALI ISHGA TUSHMAGAN</div></section>
       <section className="rail-card module-card"><div className="rail-title"><span>ACTIVE AI MODULE</span><span className="module-count">01 / 10</span></div><div className="module-current"><span>✳</span><div><b>{module}</b><small>Ready for integration</small></div></div><select value={module} onChange={e=>setModule(e.target.value)}>{modules.map(m=><option key={m}>{m}</option>)}</select><button className="text-action" onClick={()=>setTab("modules")}>Barcha modullarni ko‘rish ↗</button></section>
       <section className="privacy-rail"><span>⬡</span><div><b>Original media protection</b><small>Asl fayllar o‘zgartirilmaydi. Cloud’ga ruxsatsiz yuklanmaydi.</small></div></section>
      </aside>
     </div>}
    {tab==="projects"&&<section className="content-card"><div className="section-head"><div><div className="eyebrow">YOUR CREATIVE WORK</div><h2>Projects</h2></div><button className="primary-action" onClick={()=>setShowNew(true)}>＋ New project</button></div><div className="project-grid">{projects.map(p=><button key={p.id} className={selected===p.id?"project-card selected":"project-card"} onClick={()=>setSelected(p.id)}><span className="project-card-mark">✳</span><small>{p.profile}</small><b>{p.name}</b><em>{p.created}</em></button>)}</div></section>}
    {tab==="modules"&&<section className="content-card"><div className="eyebrow">UNIVERSAL AI CORE</div><h2>10 intelligence modules</h2><p className="section-sub">Bitta umumiy AI tizimi. Har bir modul vazifaga qarab faollashadi, alohida montaj dasturi emas.</p><div className="module-grid">{modules.map((m,i)=><button key={m} onClick={()=>{setModule(m);setTab("assistant")}} className="module-tile"><span>{String(i+1).padStart(2,"0")}</span><b>{m}</b><small>MODULE · READY FOR INTEGRATION</small><em>↗</em></button>)}</div></section>}
    {tab==="activity"&&<section className="content-card"><div className="eyebrow">WORKFLOW OVERVIEW</div><h2>Activity & tasks</h2><div className="activity-empty"><span>◷</span><b>Hozircha faol AI vazifalari yo‘q</b><p>AI Core serveri ulangach, tahlil, vazifalar va natijalar shu yerda ko‘rinadi.</p></div></section>}
    <footer className="cloud-footer"><span>STUDIO AI · CREATIVE INTELLIGENCE</span><span>PREMIERE PRO IS THE EDITING ENVIRONMENT</span><b>PRODUCT BY KARIMOV PRODUCTION</b></footer>
   </div>
  </section>
  {showNew&&<div className="modal-shade" onMouseDown={e=>{if(e.target===e.currentTarget)setShowNew(false)}}><form className="project-modal" onSubmit={createProject}><div className="eyebrow">NEW CREATIVE PROJECT</div><h2>Yangi loyiha</h2><label>Loyiha nomi<input value={newName} onChange={e=>setNewName(e.target.value)} placeholder="Masalan: Brand film 2026" required maxLength={90}/></label><label>Creative profile<select value={profile} onChange={e=>setProfile(e.target.value)}>{profiles.map(p=><option key={p}>{p}</option>)}</select></label><p>Faqat loyiha metama’lumotlari saqlanadi. Media fayllar import qilinmaydi.</p><div><button type="button" className="cancel" onClick={()=>setShowNew(false)}>Bekor qilish</button><button type="submit" className="primary-action">Loyiha yaratish ↗</button></div></form></div>}
 </main>;
}
