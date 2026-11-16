"use client";
import { FormEvent, useCallback, useEffect, useState } from "react";
import { useLanguage } from "../language-provider";

type Conversation = { id: string; subject: string; status: "open" | "in_progress" | "resolved"; last_message: string; last_message_at: string };
type Message = { id: string; sender_role: string; body: string; created_at: string };
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch("/api/v1" + path, { ...init, credentials: "include", cache: "no-store", headers: { "Content-Type": "application/json", ...init.headers } });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "So‘rov bajarilmadi.");
  return data as T;
}
function date(value: string) {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "" : parsed.toLocaleString();
}
export default function CustomerSupport() {
  const { language } = useLanguage();
  const uz = language === "uz", ru = language === "ru";
  const t = useCallback((u: string, r: string, e: string) => uz ? u : ru ? r : e, [uz, ru]);
  const [items,setItems] = useState<Conversation[]>([]);
  const [selected,setSelected] = useState("");
  const [messages,setMessages] = useState<Message[]>([]);
  const [subject,setSubject] = useState("");
  const [firstMessage,setFirstMessage] = useState("");
  const [reply,setReply] = useState("");
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  const refresh = useCallback(async () => {
    try { const result=await request<{conversations:Conversation[]}>("/support/conversations"); setItems(result.conversations); if (!selected && result.conversations.length) setSelected(result.conversations[0].id); }
    catch(err) { setError(err instanceof Error?err.message:t("Murojaatlar yuklanmadi.","Не удалось загрузить обращения.","Could not load support requests.")); }
  },[selected,t]);
  useEffect(()=>{
    let active=true;
    request<{conversations:Conversation[]}>("/support/conversations")
      .then(result=>{if(active){setItems(result.conversations);if(!selected&&result.conversations.length)setSelected(result.conversations[0].id);}})
      .catch(err=>{if(active)setError(err instanceof Error?err.message:t("Murojaatlar yuklanmadi.","Не удалось загрузить обращения.","Could not load support requests."));});
    return()=>{active=false;};
  },[selected,t]);
  useEffect(()=>{
    if(!selected)return;
    let active=true;
    request<{messages:Message[]}>("/support/conversations/"+selected+"/messages").then(result=>{if(active)setMessages(result.messages);}).catch(err=>{if(active)setError(err instanceof Error?err.message:"Xabarlar yuklanmadi.");});
    return()=>{active=false;};
  },[selected]);
  async function create(event:FormEvent<HTMLFormElement>){
    event.preventDefault(); if(!subject.trim()||!firstMessage.trim())return;
    setBusy(true);setError("");
    try { const result=await request<Conversation>("/support/conversations",{method:"POST",body:JSON.stringify({subject:subject.trim(),message:firstMessage.trim()})});setSubject("");setFirstMessage("");await refresh();setSelected(result.id); }
    catch(err){setError(err instanceof Error?err.message:"Murojaat yuborilmadi.");}finally{setBusy(false);}
  }
  async function send(event:FormEvent<HTMLFormElement>){
    event.preventDefault();if(!reply.trim()||!selected)return;
    setBusy(true);setError("");
    try{await request("/support/conversations/"+selected+"/messages",{method:"POST",body:JSON.stringify({body:reply.trim()})});setReply("");const result=await request<{messages:Message[]}>("/support/conversations/"+selected+"/messages");setMessages(result.messages);await refresh();}
    catch(err){setError(err instanceof Error?err.message:"Xabar yuborilmadi.");}finally{setBusy(false);}
  }
  const current=items.find(item=>item.id===selected);
  return <section className="customer-support account-panel">
    <div className="customer-support-head"><div><div className="panel-eyebrow">STUDIO AI / SUPPORT</div><h2>{t("Texnik yordam","Техническая поддержка","Technical support")}</h2><p>{t("Studio AI xizmatlari bo‘yicha savol yoki muammo bo‘lsa, shu yerda yozing.","Если у вас вопрос или проблема со Studio AI, напишите здесь.","Contact us here about Studio AI questions or issues.")}</p></div><button type="button" onClick={()=>void refresh()} disabled={busy}>↻</button></div>
    {error&&<div className="account-alert error">{error}</div>}
    <form className="customer-support-new" onSubmit={create}><input value={subject} onChange={e=>setSubject(e.target.value)} placeholder={t("Murojaat mavzusi","Тема обращения","Request subject")} maxLength={120} required/><textarea value={firstMessage} onChange={e=>setFirstMessage(e.target.value)} placeholder={t("Muammoni qisqacha tushuntiring...","Кратко опишите проблему...","Briefly describe the issue...")} maxLength={4000} required/><button className="account-primary" disabled={busy||!subject.trim()||!firstMessage.trim()}>{t("Yangi murojaat yuborish","Отправить обращение","Send request")} ↗</button></form>
    <div className="customer-support-grid"><div className="customer-support-list"><b>{t("Mening murojaatlarim","Мои обращения","My requests")} · {items.length}</b>{items.map(item=><button type="button" key={item.id} onClick={()=>setSelected(item.id)} className={selected===item.id?"selected":""}><strong>{item.subject}</strong><small>{item.last_message}</small><span>{item.status==="open"?t("Yangi","Новое","Open"):item.status==="in_progress"?t("Jarayonda","В работе","In progress"):t("Hal qilindi","Решено","Resolved")}</span></button>)}{!items.length&&<p>{t("Hozircha murojaat yo‘q.","Пока обращений нет.","No requests yet.")}</p>}</div>
      <div className="customer-support-thread">{current?<><div className="customer-thread-title"><b>{current.subject}</b><small>{current.status==="resolved"?t("Hal qilindi","Решено","Resolved"):t("Faol murojaat","Активное обращение","Active request")}</small></div><div className="customer-thread-messages">{messages.map(message=><div key={message.id} className={(message.sender_role==="admin"||message.sender_role==="staff")?"from-support":"from-user"}><p>{message.body}</p><small>{(message.sender_role==="admin"||message.sender_role==="staff")?"Studio AI Support":t("Siz","Вы","You")} · {date(message.created_at)}</small></div>)}</div>{current.status==="resolved"?<p className="customer-thread-closed">{t("Bu murojaat yopilgan. Yangi savol uchun yangi murojaat yarating.","Обращение закрыто. Для нового вопроса создайте обращение.","This request is closed. Create a new request for another question.")}</p>:<form className="customer-support-reply" onSubmit={send}><textarea value={reply} onChange={e=>setReply(e.target.value)} placeholder={t("Javob yozing...","Напишите ответ...","Write a reply...")} maxLength={4000}/><button className="account-primary" disabled={busy||!reply.trim()}>{t("Yuborish","Отправить","Send")} ↗</button></form>}</>:<p>{t("Murojaatni tanlang yoki yangisini yarating.","Выберите обращение или создайте новое.","Select a request or create a new one.")}</p>}</div>
    </div>
    <div className="customer-support-foot">◇ {t("Yordam Studio AI hisoblari, Desktop ilovasi, qurilmalar, Premiere Bridge va litsenziyalar bilan cheklangan. Asl media fayllarni yubormang.","Поддержка ограничена аккаунтом Studio AI, Desktop-приложением, устройствами, Premiere Bridge и лицензиями. Не отправляйте оригинальные медиафайлы.","Support covers Studio AI accounts, Desktop, devices, Premiere Bridge and licensing. Do not send original media files.")}</div>
  </section>;
}
