"use client";
import { FormEvent, useCallback, useEffect, useState } from "react";

type Conversation = { id: string; customer_email: string | null; customer_name: string | null; subject: string; status: "open" | "in_progress" | "resolved"; last_message: string; last_message_at: string };
type Message = { id: string; sender_user_id: string; sender_role: string; body: string; created_at: string };

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch("/api/v1" + path, { ...init, credentials: "include", cache: "no-store", headers: { "Content-Type": "application/json", ...init.headers } });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "So‘rov bajarilmadi.");
  return data as T;
}
function stamp(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Vaqt noma’lum" : date.toLocaleString("uz-UZ", { dateStyle: "medium", timeStyle: "short" });
}

export default function SupportInbox() {
  const [items, setItems] = useState<Conversation[]>([]);
  const [selected, setSelected] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [reply, setReply] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const result = await request<{ conversations: Conversation[] }>("/support/conversations");
      setItems(result.conversations);
      if (!selected && result.conversations.length) setSelected(result.conversations[0].id);
    } catch (err) { setError(err instanceof Error ? err.message : "Murojaatlar yuklanmadi."); }
  }, [selected]);

  useEffect(() => {
    let alive = true;
    request<{ conversations: Conversation[] }>("/support/conversations")
      .then(result => {
        if (!alive) return;
        setItems(result.conversations);
        if (!selected && result.conversations.length) setSelected(result.conversations[0].id);
      })
      .catch(err => { if (alive) setError(err instanceof Error ? err.message : "Murojaatlar yuklanmadi."); });
    return () => { alive = false; };
  }, [selected]);
  useEffect(() => {
    if (!selected) return;
    let alive = true;
    request<{ messages: Message[] }>("/support/conversations/" + selected + "/messages")
      .then(result => { if (alive) setMessages(result.messages); })
      .catch(err => { if (alive) setError(err instanceof Error ? err.message : "Xabarlar yuklanmadi."); });
    return () => { alive = false; };
  }, [selected]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!reply.trim() || !selected) return;
    setBusy(true); setError("");
    try {
      await request("/support/conversations/" + selected + "/messages", { method: "POST", body: JSON.stringify({ body: reply.trim() }) });
      setReply("");
      const result = await request<{ messages: Message[] }>("/support/conversations/" + selected + "/messages");
      setMessages(result.messages);
      await refresh();
    } catch (err) { setError(err instanceof Error ? err.message : "Javob yuborilmadi."); }
    finally { setBusy(false); }
  }

  async function setStatus(status: Conversation["status"]) {
    if (!selected) return;
    setBusy(true); setError("");
    try {
      await request("/support/conversations/" + selected + "/status", { method: "PATCH", body: JSON.stringify({ status }) });
      await refresh();
    } catch (err) { setError(err instanceof Error ? err.message : "Holat yangilanmadi."); }
    finally { setBusy(false); }
  }

  const current = items.find(item => item.id === selected);
  return <section className="admin-support-wrap">
    <div className="admin-support-heading"><div><span className="admin-eyebrow">CUSTOMER CARE</span><h2>Support Inbox</h2><p>Studio AI foydalanuvchilarining texnik murojaatlari.</p></div><button className="admin-secondary" onClick={() => void refresh()}>↻ Yangilash</button></div>
    {error && <div className="admin-support-error">{error}</div>}
    <div className="admin-support-layout">
      <div className="admin-support-list"><div className="support-list-title">Murojaatlar <span>{items.length}</span></div>
        {items.length ? items.map(item => <button key={item.id} className={"support-conversation " + (selected === item.id ? "selected" : "")} onClick={() => setSelected(item.id)}>
          <div className="support-conversation-top"><b>{item.customer_name || item.customer_email || "Foydalanuvchi"}</b><span className={"support-status " + item.status}>{item.status === "open" ? "Yangi" : item.status === "in_progress" ? "Jarayonda" : "Yopilgan"}</span></div>
          <strong>{item.subject}</strong><small>{item.last_message || "Hali xabar yo‘q"}</small><time>{stamp(item.last_message_at)}</time>
        </button>) : <div className="admin-support-empty">Hozircha murojaatlar yo‘q.</div>}
      </div>
      <div className="admin-support-chat">{current ? <>
        <div className="support-chat-head"><div><b>{current.subject}</b><small>{current.customer_email}</small></div><select aria-label="Murojaat holati" value={current.status} disabled={busy} onChange={event => void setStatus(event.target.value as Conversation["status"])}><option value="open">Yangi</option><option value="in_progress">Jarayonda</option><option value="resolved">Hal qilindi</option></select></div>
        <div className="support-message-list">{messages.map(message => <div key={message.id} className={"support-message " + ((message.sender_role === "admin" || message.sender_role === "staff") ? "owner" : "customer")}><div>{message.body}</div><time>{(message.sender_role === "admin" || message.sender_role === "staff") ? "Studio AI Support" : "Foydalanuvchi"} · {stamp(message.created_at)}</time></div>)}</div>
        <form className="support-reply-form" onSubmit={send}><textarea value={reply} onChange={event => setReply(event.target.value)} placeholder="Foydalanuvchiga javob yozing..." maxLength={4000}/><button className="admin-primary" disabled={busy || !reply.trim()}>{busy ? "Yuborilmoqda..." : "Javob yuborish ↗"}</button></form>
      </> : <div className="admin-support-empty">Suhbatni ko‘rish uchun chap tomondan murojaatni tanlang.</div>}</div>
    </div>
    <div className="admin-bottom-note"><span>ⓘ</span><p>Yordam faqat Studio AI hisoblari, Desktop ilovasi, qurilmalar, Premiere Bridge, litsenziyalar va platforma vazifalari doirasida ko‘rsatiladi. Original media chat orqali so‘ralmaydi.</p></div>
  </section>;
}
