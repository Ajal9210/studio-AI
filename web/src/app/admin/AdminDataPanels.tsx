"use client";

import { useEffect, useState } from "react";

type Device = { id:string; user_id:string; device_id:string; app_version:string|null; platform:string; capabilities:string[]; state:string; last_seen_at:string|null; created_at:string };
type Task = { id:string; user_id:string; device_id:string|null; task_type:string; profile:string; status:string; lease_expires_at:string|null; created_at:string; updated_at:string };
type Subscription = { id:string; user_id:string; status:string; plan_code:string; addon_count:number; current_period_end:string|null; created_at:string };
type AuditEvent = { id:string; actor_user_id:string; action:string; target_type:string|null; target_id:string|null; details:Record<string,unknown>; created_at:string };
type Inventory<T> = { total:number; devices?:T[]; tasks?:T[]; subscriptions?:T[]; events?:T[]; reports?:T[] };

async function getData<T>(path:string):Promise<T>{
  const response=await fetch("/api/v1"+path,{credentials:"include",cache:"no-store",headers:{Accept:"application/json"}});
  const data=await response.json().catch(()=>({}));
  if(!response.ok) throw new Error(typeof data.detail==="string"?data.detail:"Ma’lumotlarni yuklab bo‘lmadi.");
  return data as T;
}
function date(value:string|null|undefined){if(!value)return "Noma’lum";const d=new Date(value);return Number.isNaN(d.getTime())?"Noma’lum":d.toLocaleString("uz-UZ",{dateStyle:"medium",timeStyle:"short"});}
function label(value:string){return value.replaceAll("_"," ").replaceAll("-"," ").replace(/\b\w/g,c=>c.toUpperCase());}

function useInventory<T>(path:string,field:"devices"|"tasks"|"subscriptions"|"events"|"reports"){
 const [items,setItems]=useState<T[]>([]);const [total,setTotal]=useState(0);const [loading,setLoading]=useState(true);const [error,setError]=useState("");const [reload,setReload]=useState(0);const [offset,setOffset]=useState(0);const pageSize=25;
 useEffect(()=>{
  let active=true;
  // A stale response from a previous filter/page must not overwrite newer results.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  setLoading(true);setError("");
  const separator=path.includes("?")?"&":"?";
  void getData<Inventory<T>>(path+separator+"limit="+pageSize+"&offset="+offset)
   .then(data=>{if(active){setItems(data[field]??[]);setTotal(data.total??0);}})
   .catch(e=>{if(active)setError(e instanceof Error?e.message:"Noma’lum xatolik");})
   .finally(()=>{if(active)setLoading(false);});
  return ()=>{active=false;};
 },[path,field,offset,reload]);
 return {items,total,loading,error,offset,pageSize,setOffset,retry:()=>setReload(x=>x+1)};
}
function StatePill({value}:{value:string}){const good=["ready","online","completed","active","resolved"].includes(value);const warning=["queued","pending","busy","running","in_progress"].includes(value);return <span className={"admin-user-verified "+(good?"yes":warning?"no":"")}>{label(value)}</span>;}
function Pager({total,offset,pageSize,loading,onOffset}:{total:number;offset:number;pageSize:number;loading:boolean;onOffset:(next:number)=>void}){return <div className="admin-users-pagination"><span>{total?`${offset+1}–${Math.min(offset+pageSize,total)} / ${total} ta yozuv`:"Yozuvlar yo‘q"}</span><div><button className="admin-secondary" onClick={()=>onOffset(Math.max(0,offset-pageSize))} disabled={loading||offset===0}>← Oldingi</button><button className="admin-secondary" onClick={()=>onOffset(offset+pageSize)} disabled={loading||offset+pageSize>=total}>Keyingi →</button></div></div>;}
function TableState({loading,error,empty,colSpan=8}:{loading:boolean;error:string;empty:string;colSpan?:number}){if(loading)return <tr><td colSpan={colSpan} className="admin-users-empty">Ma’lumotlar yuklanmoqda...</td></tr>;if(error)return <tr><td colSpan={colSpan} className="admin-users-empty" role="alert">{error}</td></tr>;return <tr><td colSpan={colSpan} className="admin-users-empty">{empty}</td></tr>;}

export function DevicesPanel(){
 const q=useInventory<Device>("/admin/devices","devices");
 return <section className="admin-users-wrap"><div className="admin-users-toolbar"><div><span className="admin-eyebrow">DESKTOP CONNECTIVITY</span><h2>Devices & Premiere Bridge</h2><p>Ro‘yxatdan o‘tgan qurilmalar va e’lon qilingan imkoniyatlar.</p></div><span className="admin-panel-tag">{q.total} TA QURILMA</span></div><div className="admin-users-search"><button className="admin-secondary" onClick={q.retry} disabled={q.loading}>↻ Yangilash</button></div><div className="admin-users-table-wrap"><table className="admin-users-table"><thead><tr><th>Qurilma</th><th>Foydalanuvchi ID</th><th>Platforma</th><th>Versiya</th><th>Holat</th><th>Imkoniyatlar</th><th>Oxirgi aloqa</th></tr></thead><tbody>{q.items.length&&!q.loading&&!q.error?q.items.map(d=><tr key={d.id}><td><b>{d.device_id}</b></td><td>{d.user_id}</td><td>{label(d.platform)}</td><td>{d.app_version||"Noma’lum"}</td><td><StatePill value={d.state}/></td><td>{(d.capabilities||[]).map(label).join(", ")||"E’lon qilinmagan"}</td><td className="admin-user-date">{date(d.last_seen_at)}</td></tr>):<TableState loading={q.loading} error={q.error} empty="Hozircha qurilma ro‘yxatdan o‘tmagan." colSpan={7}/>}</tbody></table></div><Pager total={q.total} offset={q.offset} pageSize={q.pageSize} loading={q.loading} onOffset={q.setOffset}/><div className="admin-bottom-note"><span>ⓘ</span><p>Qurilma inventory faqat Cloud API metadata’sini ko‘rsatadi. Bu ekran qurilmalarga masofadan buyruq yubormaydi va mahalliy media fayllariga tegmaydi.</p></div></section>;
}
export function TasksPanel(){
 const [status,setStatus]=useState("");const q=useInventory<Task>("/admin/tasks"+(status?"?status="+encodeURIComponent(status):""),"tasks");
 return <section className="admin-users-wrap"><div className="admin-users-toolbar"><div><span className="admin-eyebrow">CLOUD TASK LIFECYCLE</span><h2>AI vazifalar</h2><p>Navbat, bajarilish va yakunlanish holatlari. Prompt va natija maxfiyligi saqlanadi.</p></div><span className="admin-panel-tag">{q.total} TA VAZIFA</span></div><div className="admin-users-search"><label className="admin-users-search-field"><span>≡</span><select aria-label="Vazifa holati" value={status} onChange={e=>{q.setOffset(0);setStatus(e.target.value);}}><option value="">Barcha holatlar</option>{["queued","running","completed","failed","cancelled"].map(s=><option key={s} value={s}>{label(s)}</option>)}</select></label><button className="admin-secondary" onClick={q.retry} disabled={q.loading}>↻ Yangilash</button></div><div className="admin-users-table-wrap"><table className="admin-users-table"><thead><tr><th>Vazifa ID</th><th>Turi</th><th>Profil</th><th>Holat</th><th>Foydalanuvchi ID</th><th>Qurilma ID</th><th>Lease muddati</th><th>Yangilangan</th></tr></thead><tbody>{q.items.length&&!q.loading&&!q.error?q.items.map(t=><tr key={t.id}><td>{t.id}</td><td>{label(t.task_type)}</td><td>{label(t.profile)}</td><td><StatePill value={t.status}/></td><td>{t.user_id}</td><td>{t.device_id||"Tayinlanmagan"}</td><td className="admin-user-date">{date(t.lease_expires_at)}</td><td className="admin-user-date">{date(t.updated_at)}</td></tr>):<TableState loading={q.loading} error={q.error} empty="Tanlangan holat bo‘yicha vazifalar yo‘q." colSpan={8}/>}</tbody></table></div><Pager total={q.total} offset={q.offset} pageSize={q.pageSize} loading={q.loading} onOffset={q.setOffset}/><div className="admin-bottom-note"><span>ⓘ</span><p>Admin vazifa mazmunini ko‘rmaydi: prompt, options va natija ataylab API javobidan chiqarilgan. Bu sahifada vazifani bekor qilish yoki qayta ishga tushirish mavjud emas.</p></div></section>;
}
export function PlansPanel(){
 const q=useInventory<Subscription>("/admin/subscriptions","subscriptions");
 return <section className="admin-users-wrap"><div className="admin-users-toolbar"><div><span className="admin-eyebrow">ACCOUNT ENTITLEMENTS</span><h2>Licenses & Plans</h2><p>Tarif va obuna metama’lumotlari. To‘lov amallari ulanmagan.</p></div><span className="admin-panel-tag">{q.total} TA OBUNA</span></div><div className="admin-users-search"><button className="admin-secondary" onClick={q.retry} disabled={q.loading}>↻ Yangilash</button></div><div className="admin-users-table-wrap"><table className="admin-users-table"><thead><tr><th>Obuna ID</th><th>Foydalanuvchi ID</th><th>Tarif</th><th>Holat</th><th>Qo‘shimcha</th><th>Davr tugashi</th><th>Yaratilgan</th></tr></thead><tbody>{q.items.length&&!q.loading&&!q.error?q.items.map(s=><tr key={s.id}><td>{s.id}</td><td>{s.user_id}</td><td>{label(s.plan_code)}</td><td><StatePill value={s.status}/></td><td>{s.addon_count}</td><td className="admin-user-date">{date(s.current_period_end)}</td><td className="admin-user-date">{date(s.created_at)}</td></tr>):<TableState loading={q.loading} error={q.error} empty="Obuna yozuvlari topilmadi." colSpan={7}/>}</tbody></table></div><Pager total={q.total} offset={q.offset} pageSize={q.pageSize} loading={q.loading} onOffset={q.setOffset}/><div className="admin-bottom-note"><span>ⓘ</span><p>Bu ko‘rinish faqat mavjud obuna metadata’sini ko‘rsatadi. Hech qanday to‘lov, tarif almashtirish yoki litsenziya berish amali bajarilmaydi.</p></div></section>;
}
export function AuditPanel(){
 const q=useInventory<AuditEvent>("/admin/audit","events");
 return <section className="admin-users-wrap"><div className="admin-users-toolbar"><div><span className="admin-eyebrow">SECURITY & TRACEABILITY</span><h2>Audit log</h2><p>Owner va tizim tomonidan qayd etilgan boshqaruv hodisalari.</p></div><span className="admin-panel-tag">{q.total} TA HODISA</span></div><div className="admin-users-search"><button className="admin-secondary" onClick={q.retry} disabled={q.loading}>↻ Yangilash</button></div><div className="admin-users-table-wrap"><table className="admin-users-table"><thead><tr><th>Hodisa</th><th>Actor ID</th><th>Maqsad turi</th><th>Maqsad ID</th><th>Vaqt</th></tr></thead><tbody>{q.items.length&&!q.loading&&!q.error?q.items.map(e=><tr key={e.id}><td><b>{e.action}</b></td><td>{e.actor_user_id}</td><td>{e.target_type||"Platform"}</td><td>{e.target_id||"—"}</td><td className="admin-user-date">{date(e.created_at)}</td></tr>):<TableState loading={q.loading} error={q.error} empty="Audit hodisalari mavjud emas." colSpan={5}/>}</tbody></table></div><Pager total={q.total} offset={q.offset} pageSize={q.pageSize} loading={q.loading} onOffset={q.setOffset}/></section>;
}


type ErrorReport = { id:string; user_id:string; app_version:string; platform:string; error_code:string; safe_message:string; action:string; fingerprint:string; created_at:string };
export function ErrorReportsPanel(){
 const q=useInventory<ErrorReport>("/admin/errors","reports");
 return <section className="admin-users-wrap"><div className="admin-users-toolbar"><div><span className="admin-eyebrow">DESKTOP DIAGNOSTICS</span><h2>Desktop xatoliklari</h2><p>Faqat filtrlangan texnik ma’lumotlar. Asl media, fayl yo‘llari va stack trace yuborilmaydi.</p></div><span className="admin-panel-tag">{q.total} TA XABAR</span></div><div className="admin-users-search"><button className="admin-secondary" onClick={q.retry} disabled={q.loading}>↻ Yangilash</button></div><div className="admin-users-table-wrap"><table className="admin-users-table"><thead><tr><th>Kod</th><th>Amal</th><th>Versiya</th><th>Platforma</th><th>Xavfsiz izoh</th><th>Foydalanuvchi</th><th>Vaqt</th></tr></thead><tbody>{q.items.length&&!q.loading&&!q.error?q.items.map(e=><tr key={e.id}><td><b>{e.error_code}</b></td><td>{e.action}</td><td>{e.app_version}</td><td>{e.platform}</td><td>{e.safe_message}</td><td>{e.user_id}</td><td className="admin-user-date">{date(e.created_at)}</td></tr>):<TableState loading={q.loading} error={q.error} empty="Hozircha diagnostika xabarlari yo‘q." colSpan={7}/>}</tbody></table></div><Pager total={q.total} offset={q.offset} pageSize={q.pageSize} loading={q.loading} onOffset={q.setOffset}/></section>;
}
